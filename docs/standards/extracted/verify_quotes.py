"""Checks every extracted entry's quote against the document text.
Prints, per file: entries, quotes found, and writes <name>.verified.json
with `quote_ok` on each entry."""
import json, re, sys, unicodedata
from pathlib import Path
S = Path(sys.argv[1])
FILES = {"01_washfit": ["01_"], "02_hsi": ["02_", "02b_"], "03_ipc": ["03_", "03b_"], "04_handhygiene": ["04_"], "05_envcleaning": ["05_"],
         "06_waste": ["06_"], "07_labbiosafety": ["07_"], "08_meddevice": ["08_"], "09_healthwise": ["09_"], "10_ihra": ["10_"], "11_hwmr": ["11_"]}
def norm(t):
    t = unicodedata.normalize("NFKC", t).lower()
    t = t.replace("­", "").replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"').replace("–", "-").replace("—", "-")
    t = re.sub(r"-\s*\n\s*", "", t)          # words hyphenated across lines
    return re.sub(r"[^a-z0-9]+", "", t)       # compare letters and digits only
for name, prefixes in FILES.items():
    f = S / "extract" / f"{name}.json"
    if not f.exists(): print(f"{name:18s} (not written yet)"); continue
    texts = [p.read_text() for pre in prefixes for d in (S / "std", S / "extract") for p in sorted(d.glob(pre + "*.txt"))]
    whole = norm("\n".join(texts))
    pages = {}
    for t in texts[:1]:
        for m in re.finditer(r"=====PAGE (\d+)=====\n(.*?)(?=\n=====PAGE |\Z)", t, re.S): pages[int(m.group(1))] = norm(m.group(2))
    rows = json.loads(f.read_text()); ok = 0
    for r in rows:
        q = norm(r.get("quote") or "")
        r["quote_ok"] = len(q) >= 15 and q in whole
        ok += r["quote_ok"]
    (S / "extract" / f"{name}.verified.json").write_text(json.dumps(rows, indent=1))
    vis = sum(1 for r in rows if r.get("visual")); visok = sum(1 for r in rows if r.get("visual") and r["quote_ok"])
    print(f"{name:18s} entries {len(rows):4d}  quote found {ok:4d}  | visual {vis:3d} (verified {visok})")
