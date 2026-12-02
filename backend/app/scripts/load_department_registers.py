"""Loads the clinical equipment registers PIMS sent on 2026-11-30
("ALL DEPARTMENT CLIENT DATA.zip") into the inventory.

    python -m app.scripts.load_department_registers --dir <folder> --as <admin> \
        --report /tmp/r.xlsx            # a dry run: nothing is kept
    ... --apply                         # keep the result

Of the fourteen files in the zip only three list equipment, one unit per row:

- "Islamabad Hospital(6-Aug-24).xlsx" - wards, ICUs, OPDs, endoscopy,
  dialysis and the EP lab, one block per area (several sheets repeat the
  blocks of others; an identical block is read once);
- "cardiac Center.xlsx" - the Cardiac Center's areas (no serial numbers);
- "New Nursery MCH.xlsx" - the new nursery.

The other files are SAP material-master templates of store consumables
(stationery, cleaning material, spare parts) - not assets - and are not read.

Nothing is guessed. Every item keeps the register's line word for word in
its notes ("As written: ..."). Obvious spelling slips in names and makers
are corrected (the original stays in the notes); a room is filled in only
when it matches one of the unit's places, otherwise the ward itself when
the block names one, otherwise it is left empty. A machine listed in two
areas (same serial number and name) is one item, with the other listing in
its notes. Items go in through the bulk import (services.imports), one
import per category, so they get asset numbers, history, audit rows and the
"imported, no photo yet" flag. Re-running skips an import that is already
done.

The hospital has six departments (app/scripts/hospital_departments.py,
2026-12-02). The blocks below still name the earlier department codes
(D-IH-03, D-CC-01, ...); `EARLIER_DEPARTMENTS` says what each was, and so
which of the six owns the items and which unit's places they are in - the
same translation as app.scripts.merge_departments. Only the six departments
are created or switched on. A database that still has those earlier
departments switched on is refused (run merge_departments first).
"""

import argparse
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import configure_logging
from app.db.session import get_sessionmaker
from app.models import Category, Department, ImportBatch, Location, User
from app.models.enums import ImportStatus
from app.schemas.imports import ColumnMapping, ImportMapping
from app.scripts import hospital_departments as six
from app.services import imports as import_service

FILES = {
    "Islamabad Hospital(6-Aug-24).xlsx": "Islamabad Hospital equipment register (6 Aug 2024)",
    "cardiac Center.xlsx": "Cardiac Center equipment list",
    "New Nursery MCH.xlsx": "New Nursery MCH equipment list",
}
SOURCE = "PIMS department registers 2026-11-30"


class BookError(Exception):
    pass


# --- reading the sheets ---------------------------------------------------------------

NAME_HEADINGS = {"equipment", "name of equipment", "name of equipments", "equipment name"}
HEADINGS = {
    **{h: "name" for h in NAME_HEADINGS},
    "r no": "room",
    "make model": "model",
    "model no": "model",
    "model": "model",
    "model number": "model",
    "serial no": "serial",
    "serial number": "serial",
    "sr no": "serial",  # Endoscopy's fourth column; the first column is always the count
    "manufaturer": "make",
    "manufacturer": "make",
    "make": "make",
    "status": "status",
    "current status": "status",
    "year": "year",
    "sole distributer supplier": "supplier",
    "remarks": "remarks",
}
NIL = {"nil", "nill", "n/a", "na", "-", "--"}


def _text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = re.sub(r"\s+", " ", str(value)).strip()
    return text or None


def _heading(text: str | None) -> str:
    return re.sub(r"[^a-z0-9#]+", " ", (text or "").lower()).strip()


@dataclass
class Section:
    file: str
    sheet: str
    title: str
    headings: list[str]  # as written
    fields: list[str]
    rows: list[tuple[int, list[str | None]]] = field(default_factory=list)

    def signature(self) -> tuple[Any, ...]:
        def trimmed(cells: list[Any]) -> tuple[Any, ...]:
            cells = list(cells)
            while cells and not cells[-1]:
                cells.pop()
            return tuple(cells)

        return (trimmed(self.fields), tuple(trimmed(cells) for _, cells in self.rows))


def read_sections(path: Path) -> list[Section]:
    book = load_workbook(path, data_only=True)
    found: list[Section] = []
    for sheet in book.worksheets:
        title: str | None = None
        current: Section | None = None
        for number, row in enumerate(sheet.iter_rows(values_only=True), start=1):
            cells = [_text(c) for c in row]
            filled = [c for c in cells if c]
            if not filled:
                continue
            normal = [_heading(c) for c in cells]
            if any(n in NAME_HEADINGS for n in normal):
                fields = ["count"] + [HEADINGS.get(n, "remarks" if n else "") for n in normal[1:]]
                current = Section(
                    path.name, sheet.title, title or sheet.title, [c or "" for c in cells], fields
                )
                found.append(current)
                continue
            if len(filled) == 1:
                title, current = filled[0], None
                continue
            if current is None:
                raise BookError(f"{path.name} / {sheet.title} row {number}: data before headings")
            current.rows.append((number, cells))
    return found


# --- where each block belongs -----------------------------------------------------------


# The earlier departments the blocks below name: code -> (name, hospital
# component), as they were in the system before 2026-12-02 (the Departments
# sheet of docs/data-request "Updated Required Data.xlsx", matched by the
# items each held). The department of the six is six.target(component), the
# unit six.unit_name(name). When the database still records the earlier
# department, the two must agree or the run stops.
EARLIER_DEPARTMENTS = {
    "D-IH-02": ("Medical Wards (MW-01 to MW-08)", "Islamabad Hospital (Main)"),
    "D-IH-03": ("Surgical Wards (SW-01 to SW-06)", "Islamabad Hospital (Main)"),
    "D-IH-04": ("Intensive Care Units (MICU, SICU, Liver ICU)", "Islamabad Hospital (Main)"),
    "D-IH-08": ("Dialysis Center & Nephrology", "Islamabad Hospital (Main)"),
    "D-IH-16": ("Physiotherapy (IH)", "Islamabad Hospital (Main)"),
    "D-IH-22": ("NCS EEG (IH)", "Islamabad Hospital (Main)"),
    "D-IH-23": ("Maxillofacial And Neuro Surgical (IH)", "Islamabad Hospital (Main)"),
    "D-IH-25": ("Ophthalmology (IH)", "Islamabad Hospital (Main)"),
    "D-IH-29": ("Endoscopy (IH)", "Islamabad Hospital (Main)"),
    "D-CC-01": ("Cardiac Surgery & Cardiology Wards", "Cardiac Center"),
    "D-CC-02": ("Angiography & Cath Labs", "Cardiac Center"),
    "D-CC-08": ("Emergency (CC)", "Cardiac Center"),
    "D-CC-09": ("Operation Theater (CC)", "Cardiac Center"),
    "D-MCH-03": ("MCH Nursery & Kangaroo Mother Care (KMC)", "Mother & Child Health (MCH)"),
}


def unit_of(code: str) -> tuple[str, str]:
    """An earlier department code -> (code of one of the six, unit name)."""
    if code not in EARLIER_DEPARTMENTS:
        raise BookError(f"department {code} is not in EARLIER_DEPARTMENTS")
    name, component = EARLIER_DEPARTMENTS[code]
    return six.target(component), six.unit_name(name)


@dataclass
class Place:
    department: str  # the earlier department's code (see EARLIER_DEPARTMENTS)
    area: str  # how the report and the notes name it
    base_room: str | None = None  # the location used when the row's room is not known


def place_for(file: str, title: str) -> Place:
    t = title.lower()
    if m := re.search(r"surgical ward # ?0?(\d)", t):
        return Place("D-IH-03", f"Surgical Ward {m[1]}", f"SW-0{m[1]}")
    if m := re.search(r"medical ward # ?0?(\d)", t):
        return Place("D-IH-02", f"Medical Ward {m[1]}", f"MW-0{m[1]}")
    rules = [
        ("surgical icu", Place("D-IH-04", "Surgical ICU")),
        ("medical icu", Place("D-IH-04", "Medical ICU", "Medical ICU")),
        ("ltvu", Place("D-IH-04", "Long Term Ventilation Unit (LTVU)")),
        ("mexillofacial", Place("D-IH-23", "Maxillofacial OPD")),
        ("eeg", Place("D-IH-22", "EEG OPD")),
        ("physiotherapy", Place("D-IH-16", "Physiotherapy OPD")),
        ("ophthalmology", Place("D-IH-25", "Ophthalmology OPD")),
        ("endoscopy", Place("D-IH-29", "Endoscopy")),
        ("dialysis", Place("D-IH-08", "Dialysis Unit")),
        ("ep lab", Place("D-CC-02", "EP Lab")),
        ("angio precath lab", Place("D-CC-02", "Angio Pre-Cath Lab")),
        ("cardiac ot", Place("D-CC-09", "Cardiac OT")),
        ("cardiac er", Place("D-CC-08", "Cardiac ER")),
        ("cardiac gen ward", Place("D-CC-01", "Cardiac General Ward / Surgery")),
        ("cardiac pff", Place("D-CC-01", "Cardiac PFF")),
        ("cardiac icu", Place("D-CC-01", "Cardiac ICU", "ICU Hall")),
        ("ccu", Place("D-CC-01", "CCU")),
        ("new nursery", Place("D-MCH-03", "New Nursery MCH / CH Extension")),
    ]
    for key, place in rules:
        if key in t:
            return place
    raise BookError(f"{file}: no department decided for the block '{title}'")


ROOM_ALIASES = {
    ("SW-04", "procedure room ent"): "SW-04 - Procedure ENT",
    ("SW-04", "procedure room opthomoalogy"): "SW-04 - Procedure Room Eye",
    ("MW-01", "r 10"): "MW-01 - Room 10",
    ("MW-01", "r 12"): "MW-01 - Room 12",
    ("MW-01", "procedure hall"): "MW-01 - Procedure Room",
}


def _bed_numbers(room: str) -> set[int]:
    after = re.split(r"bed", room, flags=re.IGNORECASE, maxsplit=1)[-1]
    numbers: set[int] = set()
    for a, b in re.findall(r"(\d+)\s*(?:-\s*(\d+))?", after):
        numbers.update(range(int(a), int(b or a) + 1))
    return numbers


class Rooms:
    """The places of each unit of the six departments, by room name."""

    def __init__(self, db: Session, departments: dict[str, Department]) -> None:
        self.departments = departments
        self.by_unit: dict[tuple[int, str | None], dict[str, Location]] = defaultdict(dict)
        for location in db.scalars(select(Location).where(Location.is_active)):
            if location.room:
                known = self.by_unit[(location.department_id, location.unit)]
                known.setdefault(location.room.lower(), location)

    def where(self, place: Place) -> tuple[Department, str]:
        """The department of the six that owns the block's items, and its unit."""
        code, unit = unit_of(place.department)
        return self.departments[code], unit

    def find(self, place: Place, room: str | None) -> Location | None:
        department, unit = self.where(place)
        known = self.by_unit[(department.id, unit)]
        if room:
            r = room.lower()
            ward = (
                place.base_room
                if place.base_room and place.base_room[:3] in ("SW-", "MW-")
                else None
            )
            if ward:
                alias = ROOM_ALIASES.get((ward, r))
                if alias and alias.lower() in known:
                    return known[alias.lower()]
                if f"{ward} - {r}".lower() in known:
                    return known[f"{ward} - {r}".lower()]
                if bed := re.fullmatch(r"bed\s*-?\s*(\d+)", r):
                    for name, location in known.items():
                        if name.startswith(f"{ward} - bed".lower()) and int(bed[1]) in _bed_numbers(
                            name
                        ):
                            return location
            elif r in known:
                return known[r]
        if place.base_room:
            return known.get(place.base_room.lower())
        return None


# --- cleaning a row -----------------------------------------------------------------------

NAME_SPELLING = [
    (r"Defribillator", "Defibrillator"),
    (r"Ultrasoundic", "Ultrasound"),
    (r"Channl", "Channel"),
    (r"Daying", "Drying"),
    (r"Trtaining", "Training"),
    (r"Dithermy", "Diathermy"),
    (r"Floroscope", "Fluoroscope"),
    (r"Elastrography", "Elastography"),
    (r"Computrized", "Computerised"),
    (r"Syring Pump", "Syringe Pump"),
    (r"Lyrngoscop\b", "Laryngoscope"),
    (r"Layrengeo Scope", "Laryngoscope"),
    (r"Refrector", "Refractor"),
    (r"Autolenz meter", "Auto Lensmeter"),
    (r"Autorefkelatonmeter", "Auto Ref-Keratometer"),
    (r"Doublelitt", "Double-Lit"),
]
NAME_EXACT = {
    "vent monitor": "Ventilator Monitor",
    "head up tilt table": "Head-Up Tilt Table",
    "easy chair (1)": "Easy Chair",
    "bp and pulse monitor": "BP and Pulse Monitor",
    "abg machine": "ABG Machine",
    "ecg": "ECG",
    "ecg machine": "ECG Machine",
    "eeg": "EEG",
    "ncs emg": "NCS EMG",
    "bipap": "BiPAP",
    "automated disinfector for 2 scopes": "Automated Endoscope Disinfector (2 Scopes)",
    "washing/dual tube": "Automated Endoscope Disinfector (2 Scopes)",
    "27 inch": "27 inch",
}


def clean_name(raw: str) -> str:
    name = raw.strip().rstrip("-").strip()
    for pattern, replacement in NAME_SPELLING:
        name = re.sub(pattern, replacement, name, flags=re.IGNORECASE)
    exact = NAME_EXACT.get(name.lower())
    if exact:
        return exact
    small = {"and", "for", "with", "of", "in", "on"}
    if name == name.upper() and len(name) > 4:
        name = name.lower()
    words = [w.capitalize() if w.islower() and w not in small else w for w in name.split()]
    name = re.sub(r"\bEcg\b", "ECG", " ".join(words))
    return name[:1].upper() + name[1:]


MAKES = {
    "midray": "Mindray",
    "mindray": "Mindray",
    "fukido denstiro": "Fukuda Denshi",
    "fukda denshico": "Fukuda Denshi",
    "eden": "EDAN",
    "edan": "EDAN",
    "mortira": "Mortara",
    "mortra": "Mortara",
    "new port": "Newport",
    "newport": "Newport",
    "seimens": "Siemens",
    "medtrinic": "Medtronic",
    "ge": "GE Healthcare",
    "ge medical": "GE Healthcare",
    "ge health care": "GE Healthcare",
    "zoll": "ZOLL",
    "zoll m2": "ZOLL",
    "zoll m series": "ZOLL",
    "infusio": "Infusia",
    "infusia": "Infusia",
    "fresenius kb": "Fresenius Kabi",
    "medivaors": "Medivators",
    "medivators": "Medivators",
    "sinnor instru.": "Sinnor",
    "takaji": "Takagi",
    "labtech hungry": "Labtech",
    "cnan electron tube": "Canon Electron Tubes",
    "geno ray": "Genoray",
    "aeonmed": "Aeonmed",
    "acomed": "Aeonmed",
    "nihon kohden": "Nihon Kohden",
    "huvitz": "Huvitz",
    "potec": "Potec",
    "pentax": "PENTAX",
    "sony": "Sony",
    "drager": "Drager",
}
# Written in the maker column but not a maker (a model, or a word from the label).
NOT_A_MAKE = {
    "biphasic",
    "canister",
    "b12s",
    "vg10",
    "oxipak 20e",
    "leon plus",
    "mobile art",
    "mobile art echo",
    "dominant 50",
    "compact one",
    "nemio",
    "vivid",
    "rapidlab",
    "merriva / merriva",
    "bm-e12 / bio-med",
    "ardo master",
}
# Rows whose cells are in the wrong columns, fixed by the serial number or name.
ROW_FIXES: dict[tuple[str, str], dict[str, str | None]] = {
    ("Defibrillator", "50524723178"): {"make": "ZOLL", "model": "M Series"},
    ("ETO Machine", ""): {"make": "3M", "model": "Steri-Vac"},
}
FURNITURE = {"Easy Chair"}


def _nil(value: str | None) -> str | None:
    if value is None or value.strip().lower() in NIL:
        return None
    return value.strip()


def clean_make(raw: str | None, model: str | None) -> tuple[str | None, str | None, str | None]:
    """(make, model, note)."""
    make = _nil(raw)
    if make is None:
        return None, model, None
    key = re.sub(r"\s+", " ", make.lower())
    if key in NOT_A_MAKE:
        joined = " ".join(filter(None, [make, model]))
        return None, joined or None, f"'{make}' in the maker column is not a maker's name."
    return MAKES.get(key, make), model, None


def clean_serials(raw: str | None) -> tuple[list[str | None], str | None]:
    """One serial per unit. A list of short fragments (a Holter set) stays one
    record, with the numbers in the notes."""
    serial = _nil(raw)
    if serial is None:
        return [None], None
    serial = serial.strip(" ,-")
    if "," in serial:
        parts = [p.strip(" ,-") for p in serial.split(",") if p.strip(" ,-")]
        if all(len(p) >= 6 for p in parts):
            return list(parts), None
        return [None], f"Serial numbers in the register: {serial}"
    return [serial], None


OPERATIONAL = {"working", "woking", "functional", "operational", "working (donation)"}
OUT_OF_ORDER = {"not working", "out of order", "not functional"}


def clean_status(
    raw: str | None, *, installed_list: bool = False
) -> tuple[str | None, str, str | None]:
    """(operational status, system status, note)."""
    s = (_nil(raw) or "").lower()
    if not s and installed_list:
        return (
            "Operational",
            "in use",
            "The list (of equipment installed in the new nursery) "
            "gives no status; recorded as Operational - check when the sticker is put on.",
        )
    if not s:
        return None, "in use", "The register gives no status."
    if s in OPERATIONAL:
        return "Operational", "in use", None
    if s in OUT_OF_ORDER:
        return "Out of Order", "under repair", None
    if "not working" in s or "issue" in s or "problem" in s:
        return "Partially Operational", "in use", f"Fault noted in the register: {raw}"
    if s == "under installation":
        return None, "in store", "Under installation when the list was made."
    if s == "not available":
        return None, "in use", "The register says 'Not Available' at this place."
    raise BookError(f"status '{raw}' is not understood")


@dataclass
class Unit:
    section: Section
    place: Place
    line: int
    name: str
    raw_name: str
    make: str | None
    model: str | None
    serial: str | None
    room: str | None
    operational: str | None
    status: str
    status_raw: str | None
    install_date: str | None
    supplier: str | None
    funding: str | None
    as_written: str
    notes: list[str] = field(default_factory=list)
    location: Location | None = None
    merged_into: "Unit | None" = None

    @property
    def category(self) -> str:
        return "FUR" if self.name in FURNITURE else "MED"

    @property
    def dedupe_key(self) -> tuple[str, str] | None:
        if not self.serial:
            return None
        serial = re.sub(r"[^A-Z0-9]", "", self.serial.upper())
        return (serial, self.name.lower()) if len(serial) >= 5 else None


def _heading_for(section: Section, index: int) -> str:
    known = index < len(section.headings) and section.headings[index]
    return section.headings[index].strip() if known else "Note"


def _check_earlier(db: Session, code: str) -> None:
    """EARLIER_DEPARTMENTS must say what the database says (when it still
    records that department): otherwise the unit names would not match the
    places merge_departments made."""
    recorded = db.scalar(select(Department).where(Department.code == code))
    if recorded is None:
        return
    found = (six.target(recorded.hospital_component), six.unit_name(recorded.name))
    if found != unit_of(code):
        raise BookError(
            f"department {code} is '{recorded.name}' ({recorded.hospital_component}) in the "
            f"database, not what EARLIER_DEPARTMENTS says: correct EARLIER_DEPARTMENTS"
        )


def build_units(sections: list[Section], rooms: Rooms, report: "Report") -> list[Unit]:
    units: list[Unit] = []
    for section in sections:
        place = place_for(section.file, section.title)
        rooms.where(place)  # an unknown earlier department stops the run here
        prev_group: list[Unit] = []
        prev_raw, prev_name = "", ""
        for line, cells in section.rows:
            raw: dict[str, str | None] = {}
            for index, value in enumerate(cells):
                key = section.fields[index] if index < len(section.fields) else "remarks"
                if value and key and key != "count":
                    raw[key] = f"{raw[key]}; {value}" if raw.get(key) else value
            written = " | ".join(
                f"{_heading_for(section, i)}: {v}" for i, v in enumerate(cells) if v and i > 0
            )
            name_raw = raw.get("name") or ""
            model = _nil(raw.get("model"))
            serials, serial_note = clean_serials(raw.get("serial"))
            has_unit = bool(serials[0] or model)

            # Lines that continue the line above (the endoscopy list wraps names).
            numbered = bool(cells and cells[0])
            continues = (
                prev_group
                and not numbered
                and (
                    (prev_raw.endswith("-") and name_raw and name_raw != prev_raw)
                    or name_raw.lower().startswith(("&", "with ", "27 inch"))
                )
            )
            if not name_raw and prev_group:
                if not serials[0]:
                    target = prev_group[-1]
                    if model:
                        target.model = f"{(target.model or '').rstrip(' -')} {model}".strip()
                    target.as_written += f" / next line: {written}"
                    continue
                name = prev_name
            elif continues:
                name = clean_name(f"{prev_name.rstrip(' -')} {name_raw}")
                for unit in prev_group:
                    unit.name = name
                if not has_unit:
                    prev_group[-1].as_written += f" / next line: {written}"
                    prev_raw, prev_name = name_raw, name
                    continue
            elif not name_raw:
                raise BookError(f"{section.file} / {section.sheet} row {line}: no equipment name")
            else:
                name = clean_name(name_raw)

            make, model, make_note = clean_make(raw.get("make"), model)
            fix = ROW_FIXES.get((name, serials[0] or ""))
            if fix:
                make, model = fix.get("make", make), fix.get("model", model)
                make_note = "Maker and model put in their own columns."
            operational, status, status_note = clean_status(
                raw.get("status"), installed_list="status" not in section.fields
            )
            remarks = raw.get("remarks") or ""
            funding = "Donation" if "donation" in f"{remarks} {raw.get('status')}".lower() else None
            if "return to store" in remarks.lower():
                status = "in store"
            supplier = _nil(raw.get("supplier"))
            if supplier and supplier.upper() == "JICA":
                supplier, funding = None, "JICA"
            year = _nil(raw.get("year"))
            install_date = None
            if year and (d := re.fullmatch(r"(\d{1,2})-(\d{1,2})-(\d{4})", year)):
                install_date = f"{int(d[1]):02d}/{int(d[2]):02d}/{d[3]}"

            group: list[Unit] = []
            for serial in serials:
                unit = Unit(
                    section=section,
                    place=place,
                    line=line,
                    name=name,
                    raw_name=name_raw,
                    make=make,
                    model=model,
                    serial=serial,
                    room=_nil(raw.get("room")),
                    operational=operational,
                    status=status,
                    status_raw=raw.get("status"),
                    install_date=install_date,
                    supplier=supplier,
                    funding=funding,
                    as_written=written,
                )
                for note in (serial_note, make_note, status_note):
                    if note:
                        unit.notes.append(note)
                if len(serials) > 1:
                    others = ", ".join(s for s in serials if s and s != serial)
                    unit.notes.append(f"Listed on one line with serial {others}.")
                unit.location = rooms.find(place, unit.room)
                group.append(unit)
                units.append(unit)
            prev_group, prev_raw, prev_name = group, name_raw, name

    # A machine listed in two areas is one item; a repeat inside one list is
    # kept (two units, one plate probably misread) and flagged.
    seen: dict[tuple[str, str], Unit] = {}
    for unit in units:
        key = unit.dedupe_key
        if key is None:
            continue
        first = seen.get(key)
        if first is None:
            seen[key] = unit
            continue
        if first.section is unit.section:
            for u, other in ((first, unit), (unit, first)):
                u.notes.append(
                    f"Same serial number as line {other.line} of the same list - check the plate."
                )
            continue
        keep, drop = (
            (unit, first) if (first.status_raw or "").lower() == "not available" else (first, unit)
        )
        drop.merged_into = keep
        keep.notes.append(
            f"Also listed in {drop.place.area} ({drop.section.sheet}, row "
            f"{drop.line}): {drop.as_written}"
        )
        seen[key] = keep
        report.merged.append(
            {
                "kept": f"{keep.place.area} row {keep.line}",
                "dropped": f"{drop.place.area} row {drop.line}",
                "name": keep.name,
                "serial": keep.serial,
            }
        )
    kept = []
    for unit in units:
        if unit.merged_into is not None:
            continue
        if unit.category == "MED" and unit.operational is None:
            report.left_out.append(
                {
                    "area": unit.place.area,
                    "sheet": unit.section.sheet,
                    "row": unit.line,
                    "as written": unit.as_written,
                    "why": "no working status in the register (Operational "
                    "Status is compulsory) - add it by hand",
                }
            )
            continue
        kept.append(unit)
    return kept


# --- report ---------------------------------------------------------------------------------


@dataclass
class Report:
    skipped_sections: list[dict[str, Any]] = field(default_factory=list)
    merged: list[dict[str, Any]] = field(default_factory=list)
    left_out: list[dict[str, Any]] = field(default_factory=list)
    units: list[Unit] = field(default_factory=list)
    imports: list[dict[str, Any]] = field(default_factory=list)
    outcomes: dict[tuple[str, int], dict[str, Any]] = field(default_factory=dict)

    def save(self, path: str, *, applied: bool) -> None:
        book = Workbook()
        sheet = book.active
        sheet.title = "Items"
        head = [
            "File",
            "Sheet",
            "Block",
            "Row",
            "Department",
            "Location",
            "Item name",
            "Name as written",
            "Make",
            "Model",
            "Serial",
            "Operational status",
            "Status",
            "Notes",
            "Result",
            "Asset ID",
        ]
        sheet.append(head)
        for i, u in enumerate(self.units):
            outcome = self.outcomes.get((u.category, i), {})
            sheet.append(
                [
                    u.section.file,
                    u.section.sheet,
                    u.section.title,
                    u.line,
                    "{} ({})".format(*unit_of(u.place.department)),
                    import_service._location_label(u.location) if u.location else "",
                    u.name,
                    u.raw_name,
                    u.make,
                    u.model,
                    u.serial,
                    u.operational,
                    u.status,
                    "\n".join(u.notes),
                    outcome.get("outcome", "imported" if applied else "dry run"),
                    outcome.get("asset_id"),
                ]
            )
        other = book.create_sheet("Not loaded")
        other.append(["What", "Detail"])
        for entry in self.skipped_sections:
            other.append(["Repeated block (identical copy)", str(entry)])
        for entry in self.left_out:
            other.append(["Not loaded - add by hand", str(entry)])
        for entry in self.merged:
            other.append(["Same machine in two lists - one item", str(entry)])
        runs = book.create_sheet("Imports")
        runs.append(["Import", "Category", "Result"])
        for entry in self.imports:
            runs.append([entry["id"], entry["category"], entry["result"]])
        for ws in book.worksheets:
            for cell in ws[1]:
                cell.font = Font(bold=True)
            for row in ws.iter_rows(min_row=2):
                for cell in row:
                    cell.alignment = Alignment(wrap_text=True, vertical="top")
        book.save(path)


# --- running it -----------------------------------------------------------------------------


def _cells(unit: Unit, category: str) -> list[Any]:
    location = import_service._location_label(unit.location) if unit.location else None
    notes = [
        f"From the {FILES[unit.section.file]}, {unit.place.area} "
        f"(sheet '{unit.section.sheet}', row {unit.line})."
    ]
    if (
        unit.room
        and unit.location is None
        or (
            unit.room
            and unit.location
            and unit.location.room
            and unit.room.lower() not in unit.location.room.lower()
        )
    ):
        notes.append(f"Room in the register: {unit.room}")
    notes += unit.notes
    notes.append(f"As written: {unit.as_written}")
    cells = [
        unit.name,
        unit.make,
        unit.model,
        unit.serial,
        unit_of(unit.place.department)[0],
        location,
        unit.status,
        unit.supplier,
        unit.funding,
        "\n".join(notes),
    ]
    if category == "MED":
        cells += [unit.operational, unit.install_date]
    return cells


def _mapping(category: str) -> tuple[list[str], ImportMapping]:
    targets = [
        "name",
        "manufacturer",
        "model",
        "serial_number",
        "department",
        "location",
        "status",
        "supplier",
        "funding_source",
        "notes",
    ]
    headers = [
        "Item name",
        "Make",
        "Model",
        "Serial",
        "Department",
        "Location",
        "Status",
        "Supplier",
        "Funding source",
        "Notes",
    ]
    if category == "MED":
        targets += ["custom.operational_status", "custom.installation_date"]
        headers += ["Operational Status", "Installation date"]
    mapping = ImportMapping(
        header_row=1, columns=[ColumnMapping(index=i, target=t) for i, t in enumerate(targets)]
    )
    return headers, mapping


def load(db: Session, folder: Path, username: str, *, apply: bool, report_path: str) -> Report:
    report = Report()
    user = db.scalar(select(User).where(User.username == username, User.is_active))
    if user is None or user.role != "admin":
        raise BookError(f"'{username}' is not an active administrator")
    db.info["actor_id"] = user.id

    sections: list[Section] = []
    seen: dict[tuple[Any, ...], Section] = {}
    for name in FILES:
        path = folder / name
        if not path.exists():
            raise BookError(f"{name} is not in {folder}")
        for section in read_sections(path):
            if not section.rows:
                continue
            first = seen.get(section.signature())
            if first is not None:
                report.skipped_sections.append(
                    {
                        "sheet": section.sheet,
                        "block": section.title,
                        "same as": f"{first.sheet} / {first.title}",
                    }
                )
                continue
            seen[section.signature()] = section
            sections.append(section)

    if active := six.still_active(db, set(EARLIER_DEPARTMENTS)):
        raise BookError(
            f"departments {', '.join(active)} are still switched on: merge them into the "
            "hospital's six first (python -m app.scripts.merge_departments)"
        )
    for code in EARLIER_DEPARTMENTS:
        _check_earlier(db, code)
    departments, _ = six.ensure_departments(db)
    units = build_units(sections, Rooms(db, departments), report)
    report.units = units
    by_category: dict[str, list[tuple[int, Unit]]] = defaultdict(list)
    for index, unit in enumerate(units):
        by_category[unit.category].append((index, unit))

    for code, entries in by_category.items():
        category = db.scalar(select(Category).where(Category.code == code))
        if category is None:
            raise BookError(f"category {code} does not exist")
        filename = f"{SOURCE} - {category.name}"
        done = db.scalar(
            select(ImportBatch).where(
                ImportBatch.filename == filename, ImportBatch.status == ImportStatus.IMPORTED
            )
        )
        if done is not None:
            report.imports.append(
                {"id": done.id, "category": category.name, "result": "already imported - skipped"}
            )
            continue
        headers, mapping = _mapping(code)
        batch = ImportBatch(
            category_id=category.id,
            filename=filename,
            sheet="Registers",
            sheet_names=["Registers"],
            raw_rows=[headers, *[_cells(u, code) for _, u in entries]],
            created_by_id=user.id,
        )
        db.add(batch)
        db.flush()
        checked = import_service.validate(db, batch, mapping)
        summary = import_service.summarise(checked)
        problems = Counter(m.message for row in checked for m in [*row.errors, *row.warnings])
        result = (
            f"{summary.rows} rows: {summary.valid} clean, {summary.warnings} with a "
            f"warning, {summary.errors} refused"
        )
        if problems:
            result += "; " + "; ".join(f"{n} x {m}" for m, n in problems.most_common(8))
        if apply:
            batch.mapping = mapping.model_dump(mode="json")
            db.commit()
            import_service.commit(db, batch, user, include_warnings=True, skip_duplicates=True)
            db.refresh(batch)
            result += (
                f" -> imported {batch.imported_count}, skipped {batch.skipped_count}, "
                f"failed {batch.failed_count}"
            )
            for outcome in batch.outcomes or []:
                position = outcome["row"] - 2  # sheet row n+1, after the heading row
                if 0 <= position < len(entries):
                    report.outcomes[(code, entries[position][0])] = outcome
        report.imports.append({"id": batch.id, "category": category.name, "result": result})

    if apply:
        db.commit()  # the six departments, if this run created one
    else:
        db.rollback()
    report.save(report_path, applied=apply)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dir", required=True, help="Folder with the unzipped files")
    parser.add_argument("--as", dest="username", required=True, help="An administrator")
    parser.add_argument("--report", required=True, help="Where to write the report (.xlsx)")
    parser.add_argument("--apply", action="store_true", help="Keep the result (default: dry run)")
    args = parser.parse_args()
    configure_logging()
    with get_sessionmaker()() as db:
        try:
            report = load(
                db, Path(args.dir), args.username, apply=args.apply, report_path=args.report
            )
        except BookError as problem:
            db.rollback()
            sys.exit(f"Stopped, nothing saved: {problem}")
    verb = "Loaded" if args.apply else "Dry run - would load"
    print(
        f"{verb} {len(report.units)} items; {len(report.skipped_sections)} repeated blocks "
        f"and {len(report.merged)} double listings folded in; {len(report.left_out)} rows "
        f"left out (no status). Report: {args.report}"
    )
    for entry in report.imports:
        print(f"  #{entry['id']} {entry['category']}: {entry['result']}")


if __name__ == "__main__":
    main()
