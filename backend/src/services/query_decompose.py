"""Rule-based query decomposition for compare/analyze (Phase 2.8)."""
from __future__ import annotations

import re


def decompose_for_compare(question: str) -> list[str]:
    """
    Split a complex compare question into sub-queries for multi-retrieval RRF merge.
    Always includes the original question plus regulatory baseline angles.
    """
    base = question.strip()
    subs = [base]

    lower = base.lower()
    if "gdpr" not in lower:
        subs.append("GDPR lawful processing personal data compliance requirements")
    if "bgb" not in lower and "contract" in lower:
        subs.append("BGB German civil code contractual obligations liability")
    if "deviation" in lower or "compare" in lower or "non-compliance" in lower:
        subs.append("material deviations non-compliance risks regulatory baseline")

    # Deduplicate while preserving order
    seen: set[str] = set()
    unique: list[str] = []
    for q in subs:
        key = q.lower()
        if key not in seen:
            seen.add(key)
            unique.append(q)
    return unique[:4]


def decompose_general(question: str, *, max_subs: int = 3) -> list[str]:
    """Light decomposition on sentence boundaries for long questions."""
    sentences = [s.strip() for s in re.split(r"[?;.]\s+", question) if len(s.strip()) > 20]
    if len(sentences) <= 1:
        return [question.strip()]
    out = [question.strip(), *sentences[: max_subs - 1]]
    seen: set[str] = set()
    unique: list[str] = []
    for q in out:
        key = q.lower()
        if key not in seen:
            seen.add(key)
            unique.append(q)
    return unique


# Where one question ends and the next begins: after a question mark, or at "and" followed by a question word.
_PART_BREAK = re.compile(
    r"(?<=\?)\s+(?:(?:and\s+)?also\b,?\s*)?"
    # "why and how data is processed" is one question, so no break straight after a question word.
    r"|(?<!\bwhy)(?<!\bhow)(?<!\bwhat)(?<!\bwhen)(?<!\bwho)(?<!\bwhere)(?<!\bwhether)"
    r",?\s+and\s+(?=(?:(?:under|in|for|to|by|on|at|from)\s+)?"
    r"(?:what|when|how|who|which|where|whether|can|could|does|do|is|are|may|must|should)\b)",
    re.IGNORECASE,
)
_MIN_PART_WORDS = 4
_MAX_PARTS = 3


def split_question(question: str) -> list[str]:
    """The separate questions inside one message, or the message itself when it is a single question.

    A message with any piece too short to search for alone, or with more pieces than expected, is left whole.
    """
    base = question.strip()
    # Statements after a question are background to it, not another question.
    if not base.endswith("?"):
        return [base]
    parts = [part.strip(" ,;") for part in _PART_BREAK.split(base) if part.strip(" ,;")]
    if not 2 <= len(parts) <= _MAX_PARTS or any(len(part.split()) < _MIN_PART_WORDS for part in parts):
        return [base]
    return parts
