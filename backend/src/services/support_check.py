"""Does the cited passage back each statement in the answer? A small NLI model on the CPU (docs/DECISIONS.md, D-023).

The model is multilingual MiniLMv2-L6 (MIT licence), run with ONNX Runtime from data/models. It is often wrong: on
ContractNLI it can't tell a contradiction from a missing mention, so a statement is only marked when the model finds
almost no support for it, and nothing is removed. It does not stop a model from making things up.
"""
from __future__ import annotations

import logging
import re
import threading
from typing import Any

import numpy as np

from config import settings
from services.citation_verifier import _references, _supported

logger = logging.getLogger(__name__)

SUPPORTED, CONTRADICTED, NOT_MENTIONED = "supported", "contradicted", "not_mentioned"
MARK = "[Check: support not found in the cited passage]"

_MAX_STATEMENTS = 20
_PASSAGES_PER_STATEMENT = 2
_WINDOW_CHARS, _WINDOW_OVERLAP = 1400, 200
_MAX_TOKENS = 512
_BATCH = 8

_ABBREVIATIONS = re.compile(
    r"\b(art|arts|abs|no|nr|sec|para|paras|inc|ltd|co|vs|cf|e\.g|i\.e|etc|resp|incl)\.", re.IGNORECASE
)
_SENTENCE_END = re.compile(r"(?<=[.!?])[\"')\]]*\s+(?=[\"'(\[]?[A-ZÄÖÜ0-9§])")
_BULLET = re.compile(r"^\s*(?:[-*•]|\d{1,2}[.)]|\([a-z0-9]{1,3}\))\s+")
_ENGLISH_WORDS = frozenset(
    "the of to and a in is be or that for not by on with as are this it may shall must can any an if under from".split()
)

# services.rag.looks_german leaves out "die" and similar words, and misses some plain German sentences.
_GERMAN_WORDS = frozenset(
    "der die das den dem des und oder ein eine einer ist sind wird werden nicht nur wenn hat mit von zu für auf bei sich".split()
)

_lock = threading.Lock()
_model: tuple[Any, Any] | None = None


def split_statements(answer: str) -> list[tuple[str, int]]:
    """Factual statements and where each ends in the answer. A list item carries the line that introduces it."""
    out: list[tuple[str, int]] = []
    lead_in, offset = "", 0
    for line in answer.split("\n"):
        start, offset = offset, offset + len(line) + 1
        stripped = line.strip()
        if not stripped or stripped.startswith(("#", "|", ">", "[Note:")):
            continue
        bullet = _BULLET.match(line)
        if not bullet:
            lead_in = stripped.replace("*", "")[:-1] if stripped.endswith(":") else ""
        body_at = bullet.end() if bullet else 0
        body = line[body_at:]
        hidden = _ABBREVIATIONS.sub(lambda m: m.group(0)[:-1] + "\x00", body)
        cuts = [(m.start(), m.end()) for m in _SENTENCE_END.finditer(hidden)] + [(len(body.rstrip()),) * 2]
        previous = 0
        for end, following in cuts:
            text = body[previous:end].strip().replace("*", "")
            previous = following
            if len(re.findall(r"\w+", text)) < 4 or text.endswith(("?", ":")):
                continue
            if bullet and lead_in:
                text = f"{lead_in} {text}"
            out.append((text, start + body_at + end))
    return out


def language_of(text: str) -> str:
    """"en", "de" or "other". Only English has been measured; German has not, and no other language is supported."""
    from services.rag import looks_german

    words = re.findall(r"[^\W\d_]+", text.lower())
    english = sum(word in _ENGLISH_WORDS for word in words) / max(len(words), 1)
    german = sum(word in _GERMAN_WORDS for word in words) / max(len(words), 1)
    if looks_german(text) or (german >= 0.1 and german > english):
        return "de"
    return "en" if english >= 0.1 else "other"


def _words(text: str) -> set[str]:
    return set(re.findall(r"\w{4,}", text.lower()))


def passages_for(statement: str, chunks: list[dict[str, Any]]) -> list[int]:
    """The chunks to check a statement against: those holding the provision it cites, then the closest by shared words."""
    candidates = list(range(len(chunks)))
    refs = _references(statement)
    cited = [i for i in candidates if any(_supported(*ref, [chunks[i]]) for ref in refs)]
    words = _words(statement)
    ranked = sorted(cited or candidates, key=lambda i: -len(words & _words(chunks[i]["content"])))
    return ranked[:_PASSAGES_PER_STATEMENT]


def _windows(text: str) -> list[str]:
    step = _WINDOW_CHARS - _WINDOW_OVERLAP
    return [text[i : i + _WINDOW_CHARS] for i in range(0, max(len(text) - _WINDOW_OVERLAP, 1), step)]


def _load() -> tuple[Any, Any] | None:
    """(session, tokenizer), or None if the model can't be loaded. A failure is retried on the next answer."""
    global _model
    with _lock:
        if _model is None:
            root = settings.support_model_path / "onnx"
            if not (root / "model.onnx").is_file():
                return None
            try:
                import onnxruntime
                from tokenizers import Tokenizer

                tokenizer = Tokenizer.from_file(str(root / "tokenizer.json"))
                tokenizer.enable_truncation(_MAX_TOKENS, strategy="only_first")
                tokenizer.enable_padding(pad_id=tokenizer.token_to_id("<pad>"), pad_token="<pad>")
                options = onnxruntime.SessionOptions()
                options.intra_op_num_threads = settings.support_check_threads
                session = onnxruntime.InferenceSession(
                    str(root / "model.onnx"), options, providers=["CPUExecutionProvider"]
                )
                _model = (session, tokenizer)
            except Exception:
                logger.exception("Support model in %s could not be loaded", root)
        return _model


def probabilities(pairs: list[tuple[str, str]]) -> np.ndarray | None:
    """One row per (passage, statement): entailment, neutral, contradiction. None if the model can't be loaded."""
    model = _load()
    if model is None:
        return None
    session, tokenizer = model
    rows = []
    for start in range(0, len(pairs), _BATCH):
        encoded = tokenizer.encode_batch(pairs[start : start + _BATCH])
        feed = {
            "input_ids": np.array([e.ids for e in encoded], dtype=np.int64),
            "attention_mask": np.array([e.attention_mask for e in encoded], dtype=np.int64),
        }
        logits = session.run(None, feed)[0]
        exp = np.exp(logits - logits.max(axis=1, keepdims=True))
        rows.append(exp / exp.sum(axis=1, keepdims=True))
    return np.concatenate(rows)


def label(scores: np.ndarray, threshold: float) -> str:
    """The model's verdict: supported if a window entails more than any contradicts, else contradicted at the threshold."""
    entail, neutral, contradict = scores[:, 0], scores[:, 1], scores[:, 2]
    best = int(np.argmax(entail))
    if entail[best] >= max(neutral[best], contradict[best]) and entail[best] >= contradict.max():
        return SUPPORTED
    return CONTRADICTED if contradict.max() >= threshold else NOT_MENTIONED


def unsupported(scores: np.ndarray, threshold: float) -> bool:
    """Whether to mark a statement: no window of its passages entails it even slightly. The labels alone are too noisy
    for this, since they would mark most correct statements."""
    return bool(scores[:, 0].max() < threshold)


def _report(status: str, note: str | None = None, **extra: Any) -> dict[str, Any]:
    return {"status": status, "note": note, "statements": [], "flagged": 0, **extra}


def check_answer(answer: str, sources: list[dict[str, Any]], hits: list[dict[str, Any]]) -> tuple[str, dict[str, Any]]:
    """Return the answer with unsupported statements marked, and a report. Never raises: the answer matters more."""
    if not settings.support_check_enabled:
        return answer, _report("off")
    try:
        return _check(answer, sources, hits)
    except Exception:
        logger.exception("Support check failed")
        return _noted(answer, "unavailable", "The support check did not run because of an error.")


def _noted(answer: str, status: str, note: str) -> tuple[str, dict[str, Any]]:
    return f"{answer}\n\n[Note: {note}]", _report(status, note)


def _check(answer: str, sources: list[dict[str, Any]], hits: list[dict[str, Any]]) -> tuple[str, dict[str, Any]]:
    # The citation check's own note is not a statement about the sources.
    statements = split_statements(answer.split("\n\n[Note:")[0])[:_MAX_STATEMENTS]
    if not statements:
        return answer, _report("checked")
    language = language_of(answer)
    if language != "en":
        which = "German answers" if language == "de" else "answers in this language"
        return _noted(answer, "skipped", f"The support check did not run: it has not been tested on {which}.")

    metadata = {str(hit.get("id")): hit.get("metadata") or {} for hit in hits}
    chunks = [{"content": s.get("content") or "", "metadata": metadata.get(str(s.get("chunk_id")), {})} for s in sources]
    pairs: list[tuple[str, str]] = []
    plan: list[tuple[str, int, int, int]] = []  # statement, end in the answer, first and last pair
    skipped_passages = 0
    for text, end in statements:
        chosen = passages_for(text, chunks)
        english = [i for i in chosen if language_of(chunks[i]["content"]) != "de"]
        if not english:
            skipped_passages += 1
            continue
        first = len(pairs)
        pairs.extend((window, text) for i in english for window in _windows(chunks[i]["content"]))
        plan.append((text, end, first, len(pairs)))
    if not plan:
        return _noted(answer, "skipped", "The support check did not run: it has not been tested on German sources.")
    scores = probabilities(pairs)
    if scores is None:
        return _noted(answer, "unavailable", "The support check did not run: its model is not installed.")

    results = [
        {
            "text": text,
            "end": end,
            "label": label(scores[first:last], settings.support_contradiction_threshold),
            "marked": unsupported(scores[first:last], settings.support_mark_threshold),
        }
        for text, end, first, last in plan
    ]
    marked = answer
    for result in reversed(results):
        if result["marked"]:
            marked = f"{marked[: result['end']]} {MARK}{marked[result['end']:]}"
    note = None
    if skipped_passages:
        note = f"{skipped_passages} statement(s) were not checked: their source is in German."
        marked = f"{marked}\n\n[Note: {note}]"
    return marked, _report(
        "checked",
        note,
        statements=[{k: r[k] for k in ("text", "label", "marked")} for r in results],
        flagged=sum(r["marked"] for r in results),
    )
