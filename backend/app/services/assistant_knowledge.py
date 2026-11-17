"""ANA's knowledge files: the Markdown documents in `app/assistant_knowledge/`.

Adding a file there teaches ANA something new - see the README in that folder.
Each file is `# Title`, then `> one-line summary`, then the content. The file
name is the topic id she asks for.
"""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

FOLDER = Path(__file__).resolve().parent.parent / "assistant_knowledge"
MAX_CHARS = 8000  # one document is read whole; keep them short


@dataclass(frozen=True)
class Document:
    topic: str
    title: str
    summary: str
    text: str


def _read(path: Path) -> Document:
    text = path.read_text(encoding="utf-8").strip()
    lines = text.splitlines()
    title = lines[0].lstrip("# ").strip() if lines else path.stem
    summary = next((line.lstrip("> ").strip() for line in lines[1:4] if line.startswith(">")), "")
    return Document(topic=path.stem, title=title, summary=summary, text=text[:MAX_CHARS])


@lru_cache
def documents(folder: Path = FOLDER) -> dict[str, Document]:
    """Topic id -> document, in file-name order. Read once per process."""
    paths = sorted(p for p in folder.glob("*.md") if p.stem.lower() != "readme")
    return {path.stem: _read(path) for path in paths}


def index(folder: Path = FOLDER) -> str:
    """The list of topics shown to the model."""
    return "\n".join(
        f"- {doc.topic}: {doc.title}. {doc.summary}".rstrip() for doc in documents(folder).values()
    )
