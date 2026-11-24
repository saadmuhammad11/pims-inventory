"""ANA's knowledge files: the Markdown documents in `app/assistant_knowledge/`.

Adding a file there teaches ANA something new - see the README in that folder.
Each file is `# Title`, then `> one-line summary`, then the content. The file
name is the topic id she asks for.
"""

import re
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


# --- picking the guide a question is about ----------------------------------------------
#
# Most questions to ANA are "how do I ...?", and each used to cost two calls to
# the model: one to choose read_guide, one to answer. When the question
# plainly matches one guide, that guide is handed to the model with the
# question, and the answer comes in one call. When it is not plain, nothing
# is handed over and the model chooses, as before.

HOW_TO = re.compile(
    r"\b(how (do|can|to|should|would)|where (do|can|is|are)|can i|what does|steps|"
    r"is there a way|guide|explain)\b|کیسے|کہاں|کس طرح",
    re.IGNORECASE,
)
_WORD = re.compile(r"[a-z]{3,}")
_IGNORE = {
    "how", "can", "the", "and", "for", "what", "does", "where", "who", "with", "this", "that",
    "into", "from", "are", "you", "should", "would", "there", "way", "please", "item", "items",
    "pims", "system", "app", "use", "using", "make", "get", "new", "one", "our", "out", "all",
    "steps", "guide", "explain", "about", "want", "need",
}  # fmt: skip


def _words(text: str) -> set[str]:
    words = set()
    for word in _WORD.findall(text.lower()):
        if word in _IGNORE:
            continue
        # crude stem: "stickers" ~ "sticker", "repairs" ~ "repair", "logging" ~ "log"
        for suffix in ("ing", "es", "s", "ed"):
            if word.endswith(suffix) and len(word) - len(suffix) >= 3:
                word = word[: -len(suffix)]
                break
        words.add(word)
    return words


def best_topic(question: str, folder: Path = FOLDER) -> str | None:
    """The one guide a how-to question is plainly about, or None."""
    if not HOW_TO.search(question):
        return None
    asked = _words(question)
    if not asked:
        return None
    scores = []
    for doc in documents(folder).values():
        name = _words(doc.topic.replace("-", " ")) | _words(doc.title)
        about = _words(doc.summary)
        score = 2 * len(asked & name) + len(asked & about)
        scores.append((score, doc.topic))
    scores.sort(reverse=True)
    if not scores or scores[0][0] < 3:
        return None
    if len(scores) > 1 and scores[1][0] >= scores[0][0] - 1:
        return None  # two guides about as likely: let the model choose
    return scores[0][1]
