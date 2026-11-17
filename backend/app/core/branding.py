"""PIMS brand colours and artwork for generated files (PDF, Excel, stickers).

The web app's colours are tokens in `frontend/src/index.css`; these are the
same two brand colours for the files the backend produces. Keep them in step.
The emblem is PIMS's own artwork, shipped with the code - never fetched.
"""

from pathlib import Path

PRIMARY = "#102F48"  # PIMS navy
SECONDARY = "#047E80"  # PIMS teal

EMBLEM_PATH = Path(__file__).resolve().parent.parent / "assets" / "pims-emblem.png"
