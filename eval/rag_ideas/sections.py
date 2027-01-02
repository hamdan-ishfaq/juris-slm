"""Numbered sections of a contract and the references between them ("subject to Section 12.3"), read by rule."""
import re

_HEADING = re.compile(
    r"^[ \t]*(?:(?:SECTION|Section|ARTICLE|Article)[ \t]+)?(\d+(?:\.\d+)*)[.)]?[ \t]+[A-Z\"“][^\n]*", re.MULTILINE
)
_REFERENCE = re.compile(r"\b(?:Sections?|SECTIONS?|Articles?|ARTICLES?|Clauses?|Paragraphs?)\s+(\d+(?:\.\d+)*)")


def sections(text: str) -> dict[str, str]:
    """Each section number with its heading and body, up to the next heading that isn't one of its subsections."""
    heads = [(m.start(), m.group(1)) for m in _HEADING.finditer(text)]
    found: dict[str, str] = {}
    for i, (start, number) in enumerate(heads):
        end = next((s for s, other in heads[i + 1 :] if not other.startswith(number + ".")), len(text))
        body = text[start:end].strip()
        # A table of contents repeats every heading with almost nothing under it; the longest one is the section.
        if len(body) > len(found.get(number, "")):
            found[number] = body
    return found


def referenced(text: str) -> list[str]:
    return list(dict.fromkeys(_REFERENCE.findall(text)))


def nearest_heading(text: str, position: int) -> str | None:
    """The last numbered or capitalised heading line at or before a position."""
    best = None
    for match in _HEADING.finditer(text, 0, position + 200):
        if match.start() > position:
            break
        best = match.group().strip()[:80]
    return best
