"""A message holding two law questions is searched once for each (D-025)."""
from __future__ import annotations

import asyncio

from services import rag
from services.agents.contract_review import DEFAULT_CHECKLIST
from services.query_decompose import split_question


def test_splits_two_questions_however_they_are_joined():
    first = "How quickly must a breach be reported?"
    second = "What can a person ask to see about their data?"
    assert split_question(f"{first} {second}") == [first, second]
    assert split_question(f"{first} Also, what can a person ask to see about their data?") == [
        first,
        "what can a person ask to see about their data?",
    ]
    assert split_question("Is a person who makes an offer bound by it, and how long does a buyer have to claim?") == [
        "Is a person who makes an offer bound by it",
        "how long does a buyer have to claim?",
    ]


def test_leaves_one_question_whole():
    for question in (
        "What are the basic duties of the seller and the buyer in a sale?",
        "What happens when two companies decide together why and how data is processed?",
        "Can a tenant pay less rent and why?",
    ):
        assert split_question(question) == [question]


def test_takes_hits_in_turn_without_repeats():
    a = [{"id": 1}, {"id": 2}, {"id": 3}]
    b = [{"id": 2}, {"id": 4}]
    assert [hit["id"] for hit in rag._take_in_turn([a, b], 3)] == [1, 2, 4]
    assert rag._take_in_turn([[], []], 3) == []


def _searches(monkeypatch, question, *, include_law, enabled=True):
    searched = []

    async def fake_embed(q, *, use_hyde):
        return q, None

    async def fake_retrieve(_db, q, _vector, **_kwargs):
        searched.append(q)
        # Every search has its own two hits, so the result shows whose hits were taken.
        start = len(searched) * 10
        return [{"id": start + i, "content": f"hit {start + i}", "metadata": {}} for i in range(2)]

    def with_scores(_q, hits, **_kwargs):
        return [{**hit, "rerank_score": 1.0} for hit in hits]

    monkeypatch.setattr(rag, "_embed_query", fake_embed)
    monkeypatch.setattr(rag, "_retrieve", fake_retrieve)
    monkeypatch.setattr(rag, "rerank", with_scores)
    monkeypatch.setattr(rag, "score_hits", with_scores)
    monkeypatch.setattr(rag.settings, "split_questions_enabled", enabled)
    monkeypatch.setattr(rag.settings, "rag_rerank_k", 4)
    ranked = asyncio.run(
        rag._retrieve_and_rank(
            None, question, accessible_ids=None, include_law=include_law, user_role="member", doc_uuid=None,
            use_hyde=False,
        )
    )
    return searched, [hit["id"] for hit in ranked]


_TWO = "How quickly must a breach be reported? What can a person ask to see?"


def test_law_search_gives_each_question_places_in_the_context(monkeypatch):
    searched, ids = _searches(monkeypatch, _TWO, include_law=True)
    assert searched == ["How quickly must a breach be reported?", "What can a person ask to see?"]
    assert ids == [10, 20, 11, 21]


def test_document_search_and_the_off_switch_keep_the_message_whole(monkeypatch):
    assert _searches(monkeypatch, _TWO, include_law=False)[0] == [_TWO]
    assert _searches(monkeypatch, _TWO, include_law=True, enabled=False)[0] == [_TWO]


def test_no_gap_analysis_question_is_split():
    for item in DEFAULT_CHECKLIST:
        question = f"{item.label}: {item.definition}"
        assert split_question(question) == [question]
