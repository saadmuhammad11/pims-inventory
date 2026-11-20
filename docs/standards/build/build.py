"""Builds the checklist from the verified extractions and spec.py:

    python3 docs/standards/build/build.py        (from the repository root)

Writes backend/app/services/area_checklist_standard.py (the items, each with
its sources) and docs/standards/CHECKLIST.md (for review). Refuses to run if
any cited entry's quote was not found in its document.
"""
import glob, json, re, sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent.parent
sys.path.insert(0, str(HERE))
import spec  # noqa: E402

DOCS = {
    "11": ("Pakistan Hospital Waste Management Rules 2005", "Government of Pakistan, Hospital Waste Management Rules, 2005 (S.R.O. 1013(I)/2005) - binding", "11_Pakistan_Hospital_Waste_Management_Rules_2005.pdf"),
    "10": ("IHRA MSDS for Hospitals", "Islamabad Healthcare Regulatory Authority, Minimum Service Delivery Standards for Hospitals - binding", "10_IHRA_MSDS_Hospitals.pdf"),
    "01": ("WHO/UNICEF WASH FIT 2022", "WHO/UNICEF, WASH FIT: a practical guide for improving quality of care through water, sanitation and hygiene in health care facilities, 2nd edition (2022)", "01_WHO-UNICEF_WASH_FIT_2nd_ed_2022.pdf"),
    "02": ("WHO Hospital Safety Index 2015", "WHO, Hospital Safety Index: Guide for Evaluators, 2nd edition (2015)", "02_WHO_Hospital_Safety_Index_Guide_for_Evaluators_2nd_ed_2015.pdf"),
    "03": ("WHO IPC core components 2016/2019", "WHO, Minimum requirements for IPC programmes (2019) and Guidelines on core components of IPC programmes (2016)", "03_WHO_IPC_Minimum_Requirements_2019.pdf / 03b_WHO_IPC_Core_Components_Guidelines_2016.pdf"),
    "04": ("WHO Hand Hygiene Guidelines 2009", "WHO Guidelines on Hand Hygiene in Health Care (2009)", "04_WHO_Guidelines_Hand_Hygiene_in_Health_Care_2009.pdf"),
    "05": ("WHO Environmental Cleaning 2022", "WHO, Environmental cleaning and IPC in health care facilities in low- and middle-income countries: modules and resources (2022)", "05_WHO_Environmental_Cleaning_IPC_Modules_and_Resources_2022.pdf"),
    "06": ("WHO Health-care Waste 2014", "WHO, Safe management of wastes from health-care activities, 2nd edition (2014)", "06_WHO_Safe_Management_of_Wastes_2nd_ed_2014.pdf"),
    "07": ("WHO Laboratory Biosafety Manual 2020", "WHO, Laboratory biosafety manual, 4th edition (2020)", "07_WHO_Laboratory_Biosafety_Manual_4th_ed_2020.pdf"),
    "08": ("WHO Medical Equipment Maintenance 2011", "WHO Medical device technical series: Medical equipment maintenance programme overview (2011)", "08_WHO_Medical_Equipment_Maintenance_Programme_Overview_2011.pdf"),
    "09": ("ILO/WHO HealthWISE 2014", "ILO/WHO, HealthWISE Action Manual: Work Improvement in Health Services (2014)", "09_ILO-WHO_HealthWISE_Action_Manual_2014.pdf"),
}
MISSING: list[tuple[str, str]] = []
PAKISTAN = ("11", "10")
TOPICS = [
    ("water", "Water"), ("sanitation", "Sanitation"), ("health_care_waste", "Health care waste"),
    ("hand_hygiene", "Hand hygiene"), ("environmental_cleaning", "Environmental cleaning, spills and linen"),
    ("energy_environment", "Energy and environment"), ("ipc_general", "Infection prevention: space and separation"),
    ("fire_safety", "Fire safety"), ("exits_evacuation", "Exits and evacuation routes"), ("electrical", "Electrical"),
    ("medical_gases", "Medical gases"), ("building_fabric", "Building fabric and safe movement"),
    ("equipment", "Equipment condition and tagging"), ("laboratory_biosafety", "Laboratory biosafety (laboratories only)"),
    ("worker_safety", "Hazards to health workers"),
]
AREAS = ["ward", "icu", "operating_theatre", "emergency", "laboratory", "pharmacy", "store", "corridor", "washroom", "office", "kitchen", "waste_storage"]

entries = {}
for f in sorted(glob.glob(str(HERE.parent / "extracted" / "*.verified.json"))):
    key = Path(f).name[:2]
    for i, r in enumerate(json.load(open(f))):
        r["_id"], r["_doc"] = f"{key}:{i}", key
        entries[r["_id"]] = r

def clean(text):
    return re.sub(r"\s+", " ", (text or "").replace("|", "/")).strip()

def cite(e):
    return f"{DOCS[e['_doc']][0]}: {clean(e['ref'])[:110]}"

def source_text(ids, per_doc):
    seen, parts = defaultdict(int), []
    for i in ids:
        e = entries[i]
        if seen[e["_doc"]] >= (3 if e["_doc"] in ("10", "11") else per_doc): continue
        c = cite(e)
        if c not in parts:
            parts.append(c); seen[e["_doc"]] += 1
    return "; ".join(parts)

existing = json.load(open(HERE / "existing.json"))
mapped = defaultdict(list)
for e in entries.values():
    if e.get("visual") and e.get("maps_to_existing") in spec.EXISTING_TOPIC:
        mapped[e["maps_to_existing"]].append(e["_id"])
new_ids = {i for row in spec.NEW for i in row[7]}
items = []
for x in existing:
    ids = [i for i in mapped[x["code"]] if i not in new_ids] + spec.EXISTING_EXTRA.get(x["code"], [])
    items.append(dict(x, topic=spec.EXISTING_TOPIC[x["code"]], ids=ids, new=False))
for code, domain, topic, title, cues, areas, severity, ids in spec.NEW:
    items.append(dict(code=code, domain=domain, topic=topic, title=title, cues=cues, severity=severity, ids=ids, new=True,
                      areas=AREAS if areas == ["all"] else list(dict.fromkeys(areas))))
# Pakistani law: every entry the extraction mapped to an item backs that item,
# and is cited first.
for it in items:
    local = [e["_id"] for e in entries.values() if e["_doc"] in PAKISTAN and e.get("visual") and e.get("maps_to_existing") == it["code"]]
    rest = [i for i in it["ids"] if i not in local]
    extra = [i for i in getattr(spec, "EXTRA", {}).get(it["code"], []) if i not in local and i not in rest]
    local += [i for i in extra if i[:2] in PAKISTAN]
    rest += [i for i in extra if i[:2] not in PAKISTAN]
    it["ids"] = sorted(dict.fromkeys(local), key=lambda i: (PAKISTAN.index(i[:2]), int(i[3:]))) + rest
    it["title"] = getattr(spec, "TITLES", {}).get(it["code"], it["title"])
    it["cues"] = getattr(spec, "CUES", {}).get(it["code"], it["cues"])
problems = []
for it in items:
    if not it["ids"]: problems.append(f"{it['code']}: no source entry")
    for i in it["ids"]:
        if i not in entries: problems.append(f"{it['code']}: unknown entry {i}")
        elif not entries[i]["quote_ok"]: problems.append(f"{it['code']}: quote of {i} not found in the document")
    assert set(it["areas"]) <= set(AREAS), it["code"]
codes = [it["code"] for it in items]
assert len(codes) == len(set(codes))
if problems:
    sys.exit("\n".join(problems))
for it in items:
    it["source"] = source_text(it["ids"], per_doc=1 if not it["new"] else 2)
    it["docs"] = sorted({entries[i]["_doc"] for i in it["ids"]})

# ---- the module ------------------------------------------------------------------
order = {"ipc": 0, "safety": 1, "equipment": 2}
items.sort(key=lambda it: (order[it["domain"]], it["code"]))
lines = ["# ruff: noqa: E501", '"""The area checklist, built from the standards in docs/standards/.',
         "",
         "GENERATED by docs/standards/build/build.py from the verified extractions",
         "(docs/standards/extracted/) and the merge in docs/standards/build/spec.py -",
         "change those and rebuild; do not edit this file by hand. Every source",
         "named here was checked, quote by quote, against the document's text.",
         "docs/standards/CHECKLIST.md is the same list for reviewers, with the",
         'quotations and the requirements that were left out."""',
         "",
         "# (domain, code, title, what to look for, area types, severity, sources, topic)",
         "ITEMS: list[tuple[str, str, str, str, tuple[str, ...], str, str, str]] = ["]
for it in items:
    lines += ["    (", f"        {it['domain']!r},", f"        {it['code']!r},", f"        {it['title']!r},",
              f"        {it['cues']!r},", f"        {tuple(it['areas'])!r},", f"        {it['severity']!r},",
              f"        {it['source']!r},", f"        {it['topic']!r},", "    ),"]
lines += ["]", ""]
(ROOT / "backend/app/services/area_checklist_standard.py").write_text("\n".join(lines))

# ---- CHECKLIST.md ----------------------------------------------------------------
used = {i for it in items for i in it["ids"]}
PEOPLE = re.compile(r"wearing|worn|without (protective|gloves|ppe|an apron|boots|eye|a laboratory coat|heat)|bare-?hand|handled|handler|handling|staff |cleaner|hair|footwear|sandals|shoes|coat|pipetting|eating|respirator|earphones|phone in use|touching|being (picked|carried|cleaned)|carried (against|by)|washed for reuse|cleaned without|hands washed|no (eye|face) ", re.I)
ABSENCE = re.compile(r"^no |missing|without a |not (marked|labelled|displayed)|unmarked|unsigned|no .* (sign|poster|label|notice|record)", re.I)
def why_left(e):
    title = e.get("problem_title") or ""
    if e["_doc"] == "01" and e.get("area_types") == ["all"]: return "outdoor"
    if PEOPLE.search(title): return "people"
    if e.get("maps_to_existing"): return "covered"
    if ABSENCE.search(title): return "absence"
    return "niche"
REASON = dict(spec.NOT_ADOPTED_REASONS)
out = ["# PIMS area checklist - built from the standards", "",
       "For review by PIMS infection control and safety staff. **This is a monitoring aid, not an assessment under any of these standards.**", "",
       "Each item below is something a person could judge from one photograph of an area. Every item cites the standard(s) it comes from; every citation was checked by machine against the text of the document (the quotation shown is copied from it). Where several standards cover the same thing they are merged into one item that cites all of them.", "",
       "## Sources", "", "| # | Document | File in `docs/standards/` | Used by items |", "|---|---|---|---|"]
for key, (short, full, file) in DOCS.items():
    n = sum(1 for it in items if key in it["docs"])
    if not any(e["_doc"] == key for e in entries.values()): continue
    out.append(f"| {int(key)} | {full} - cited as **{short}** | `{file}` | {n} |")
for key, name in MISSING:
    out.append(f"| {key} | {name} | **NOT SUPPLIED** | 0 |")
out += ["", "> **Pakistani law comes first.** Where the Hospital Waste Management Rules 2005 or the IHRA standards are more specific than WHO, the item uses their specifics and cites them first. Waste colours are the Rules': **yellow bags for risk waste (rule 16(3)), white bags for non-risk waste (rule 16(8)), sharps in a yellow container marked \"DANGER! CONTAMINATED SHARPS\" (rule 16(4))**. WHO's scheme differs (black for general waste, brown for chemical and pharmaceutical) and is not used.", "",
        f"**{len(items)} items** ({sum(1 for it in items if not it['new'])} kept from the earlier list and given their sources, {sum(1 for it in items if it['new'])} new).", ""]
label = dict(TOPICS)
for topic, name in TOPICS:
    group = [it for it in items if it["topic"] == topic]
    if not group: continue
    out += [f"## {name}", ""]
    for it in group:
        areas = "all area types" if len(it["areas"]) == len(AREAS) else ", ".join(a.replace("_", " ") for a in it["areas"])
        out += [f"### {it['code']} - {it['title']}{' (new)' if it['new'] else ''}", "",
                f"- **Look for:** {it['cues']}", f"- **Severity:** {it['severity']} &nbsp; **Checked in:** {areas}", "- **Sources:**"]
        shown = defaultdict(int)
        for i in it["ids"]:
            e = entries[i]
            if shown[e["_doc"]] >= 3: continue
            shown[e["_doc"]] += 1
            out.append(f"  - {cite(e)} (PDF page {e['page']}) - \"{clean(e['quote'])[:240]}\"")
        more = len(it["ids"]) - sum(shown.values())
        if more > 0: out.append(f"  - ... and {more} more passages in the same documents (see `extracted/`).")
        out.append("")
out += ["## Left out", "", "### Photo-checkable lines of the standards that were not made items", "",
        "Sorted by rule, not one by one - tell us which you want as items.", ""]
left = [e for e in entries.values() if e.get("visual") and e["_id"] not in used]
for key, text in spec.NOT_ADOPTED_REASONS:
    group = [e for e in left if why_left(e) == key]
    if not group: continue
    out += [f"**{text}** ({len(group)})", "", "| Source | What it would flag |", "|---|---|"]
    out += [f"| {cite(e)} | {clean(e.get('problem_title'))} |" for e in group]
    out.append("")
out += ["### Requirements that cannot be judged from a photograph", "",
        "They need documents, records, interviews, measurements, tests, or observation over time.", ""]
for key, (short, full, _) in sorted(DOCS.items()):
    group = [e for e in entries.values() if e["_doc"] == key and not e.get("visual")]
    out += [f"<details><summary><strong>{full}</strong> - {len(group)} requirements</summary>", "", "| Reference | Requirement | Why not |", "|---|---|---|"]
    out += [f"| {clean(e['ref'])[:110]} | {clean(e.get('requirement'))[:200]} | {clean(e.get('why_not_visual'))[:140]} |" for e in group]
    out += ["", "</details>", ""]
(HERE.parent / "CHECKLIST.md").write_text("\n".join(out))
per_area = {a: sum(1 for it in items if a in it["areas"]) for a in AREAS}
print(len(items), "items;", sum(1 for it in items if it["new"]), "new; left out (visual):", len(left), "; not visual:", sum(1 for e in entries.values() if not e.get("visual")))
print("items per area type:", per_area)
print("no-source existing:", [it["code"] for it in items if not it["ids"]])
