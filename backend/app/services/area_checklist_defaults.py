"""The starter checklist and shifts for area checks.

The checklist itself is `area_checklist_standard.ITEMS`: generated from the
standards documents in docs/standards/ (see docs/standards/build/), each item
with the sources it rests on. docs/standards/CHECKLIST.md is the same list for
reviewers, with the quotations and what was left out. Every item is something
that can be judged from a photograph. This is a monitoring aid and does not
replace a formal assessment under any of those standards.

Administrators edit the list in the app afterwards. `ensure_defaults` only
fills empty tables; `area_checks.apply_standard` brings an existing list up to
this one (new items added, sources and wording of existing codes updated,
nothing deleted, and an administrator's severity and on/off choices kept).
"""

from datetime import time

from app.models.enums import AreaType, ChecklistDomain, Severity
from app.services.area_checklist_standard import ITEMS

# (domain, code, title, what to look for, area types, severity, source)
CHECKLIST = [
    (
        ChecklistDomain(domain),
        code,
        title,
        cues,
        tuple(AreaType(area) for area in areas),
        Severity(severity),
        source,
    )
    for domain, code, title, cues, areas, severity, source, _topic in ITEMS
]

SHIFTS = [("Morning", time(8, 0)), ("Evening", time(16, 0)), ("Night", time(0, 0))]
