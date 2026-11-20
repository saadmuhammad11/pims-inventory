# Brief: extract photo-checkable requirements from one standard document

Context: a hospital (PIMS, Islamabad) runs "area checks": staff photograph the area they
work in (ward, corridor, lab ...) and a vision model checks the photo against a checklist.
We are rebuilding that checklist STRICTLY from the text of real standards documents.
You are given ONE document as page-marked plain text (`=====PAGE n=====` lines; n is the
PDF page index, not the printed page number). Read the parts named in your task (and skim
the rest for anything relevant) and write a JSON file.

## What to extract
Every requirement / indicator / checklist line that says something about the PHYSICAL
STATE of a place or of things in it. For each one decide:

- `visual: true`  - a person could judge it from ONE ordinary photo of the area
  (e.g. "bins are colour coded", "exit route is free of obstacles", "sharps box not
  over-full", "cylinders are secured", "floor is visibly clean").
- `visual: false` - it needs documents, records, interviews, measurements, lab tests,
  observation of behaviour over time, or counting across a whole facility (e.g. "chlorine
  residual 0.5 mg/L", "staff trained", "a policy exists", "hand hygiene compliance rate").
  Still record these (briefly) - excluded items are listed for the reviewers.

Do not record pure programme-management content with no physical object at all
(budgets, committees, surveillance systems) - skip it, except give ONE summary entry per
such section with visual:false so the reviewers see it was considered.

## Hard rules
- NEVER write a requirement from memory. Every entry MUST carry `quote`: text copied
  character-for-character from the document (one contiguous passage, 20-300 characters,
  from a single line or consecutive lines; you may collapse line breaks/extra spaces into
  single spaces but change nothing else). It will be machine-checked against the text.
- `page` = the number in the `=====PAGE n=====` marker above the quote.
- `ref` = the document's own identifier for it: indicator number (e.g. "W_3", "2.15",
  "item 85"), annex / section / table / checkpoint number and name. As precise as the
  document allows. Do not invent numbering the document does not have.
- If the document gives specifics (colours, distances, fill levels, labels) keep them in
  `specifics` exactly as written.

## Output: a JSON array written to the path given in your task. Each element:
{
  "ref": "Annex 2, indicator HCWM_3",
  "section": "Health care waste",
  "page": 87,
  "quote": "verbatim text ...",
  "requirement": "one plain sentence saying what the standard requires",
  "visual": true,
  "why_not_visual": null,                 // one short reason when visual is false
  "problem_title": "Waste bin overflowing",   // when visual: the visible PROBLEM, <= 8 words
  "visual_cues": "what a model should look for in a photo to see the problem, 1-2 sentences",
  "area_types": ["ward","icu"],           // from: ward, icu, operating_theatre, emergency, laboratory, pharmacy, store, corridor, washroom, office, kitchen, waste_storage  (or ["all"])
  "topic": "water | sanitation | health_care_waste | hand_hygiene | environmental_cleaning | energy_environment | fire_safety | exits_evacuation | electrical | medical_gases | building_fabric | equipment | laboratory_biosafety | worker_safety | ipc_general",
  "severity_hint": "critical | high | medium | low",
  "specifics": "exact colours / numbers from the text, or null",
  "maps_to_existing": "IPC-03"            // code of the existing checklist item it matches (list in existing_items.txt), or null if new
}

Be thorough on the parts named in your task: aim to capture EVERY indicator there
(visual or not). Merge nothing - one entry per indicator/line of the source. Typical
output: 30-150 entries. Finish by replying with: entries written, how many visual, how
many not, and any part of the document you could not read.
