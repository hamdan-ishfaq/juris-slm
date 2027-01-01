"""The public start page shows stored sample answers. These tests keep them true to the product's own rules."""
from __future__ import annotations

import json
from pathlib import Path

from services.advanced_chunking import hierarchical_chunk
from services.rag import _INSUFFICIENT_CONTEXT

SAMPLE = json.loads((Path(__file__).resolve().parents[2] / "frontend/src/sample/sample.json").read_text(encoding="utf-8"))


def test_each_quoted_passage_is_in_a_passage_the_app_would_cut():
    chunks = [c["content"] for c in hierarchical_chunk(SAMPLE["text"])]
    sources = [s for q in SAMPLE["questions"] for s in q.get("sources", [])]
    assert sources
    for source in sources:
        assert any(source["quote"] in chunk for chunk in chunks), source["quote"]


def test_unanswered_questions_are_really_not_in_the_contract():
    unanswered = [q for q in SAMPLE["questions"] if q["answer"] is None]
    assert unanswered
    for question in unanswered:
        assert not question.get("sources")
        for word in question["absent"]:
            assert word not in SAMPLE["text"].lower(), word


def test_the_refusal_is_the_apps_own_message():
    assert SAMPLE["refusal"] == _INSUFFICIENT_CONTEXT
