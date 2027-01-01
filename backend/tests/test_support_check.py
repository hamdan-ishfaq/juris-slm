"""Statements the cited passage may not back are marked, and the answer still arrives when the check can't run (D-023)."""
import asyncio

import numpy as np
import pytest

from config import settings
from services import rag
from services import support_check as check

ENTAIL = [0.9, 0.05, 0.05]
NEUTRAL = [0.05, 0.9, 0.05]
CONTRADICT = [0.01, 0.04, 0.95]
SOURCES = [
    {"chunk_id": "1", "content": "Article 6. Processing is lawful only if the data subject has given consent."},
    {"chunk_id": "2", "content": "Article 33. The controller shall notify a breach within 72 hours."},
]
HITS = [{"id": 1, "metadata": {"article": "6", "source": "gdpr"}}, {"id": 2, "metadata": {"article": "33", "source": "gdpr"}}]


@pytest.fixture(autouse=True)
def _switched_on(monkeypatch):
    """The check is off by default (D-023)."""
    monkeypatch.setattr(settings, "support_check_enabled", True)


def test_the_check_is_off_by_default():
    assert type(settings).model_fields["support_check_enabled"].default is False


def _model(monkeypatch, verdict):
    """Stand in for the model: ``verdict`` maps (passage, statement) to a row of probabilities."""
    seen = []

    def probabilities(pairs):
        seen.extend(pairs)
        return np.array([verdict(passage, statement) for passage, statement in pairs])

    monkeypatch.setattr(check, "probabilities", probabilities)
    return seen


def test_statements_keep_their_place_abbreviations_and_list_lead_ins():
    answer = (
        "## Duties\nUnder GDPR Art. 33 the controller must notify the authority. It has 72 hours to do so.\n"
        "The data subject has the right to:\n- obtain a copy of the data.\nAnything else? Yes."
    )
    statements = check.split_statements(answer)
    assert [text for text, _ in statements] == [
        "Under GDPR Art. 33 the controller must notify the authority.",
        "It has 72 hours to do so.",
        "The data subject has the right to obtain a copy of the data.",
    ]
    assert answer[: statements[0][1]].endswith("notify the authority.")
    assert answer[: statements[2][1]].endswith("copy of the data.")


def test_a_statement_is_checked_against_the_provision_it_cites(monkeypatch):
    seen = _model(monkeypatch, lambda *_: ENTAIL)
    check.check_answer("Under Article 33 the controller has consent to processing of the data.", SOURCES, HITS)
    assert [passage for passage, _ in seen] == [SOURCES[1]["content"]]


def test_only_statements_with_almost_no_support_are_marked(monkeypatch):
    weak = [0.2, 0.7, 0.1]  # not entailed, but not unsupported enough to mark
    verdicts = {"24": CONTRADICT, "fines": weak}
    _model(monkeypatch, lambda _p, s: next((v for key, v in verdicts.items() if key in s), ENTAIL))
    answer = (
        "Processing is lawful only with the consent of the data subject. "
        "The controller shall notify a breach within 24 hours. "
        "The fines for this are set by the board of the company."
    )
    marked, report = check.check_answer(answer, SOURCES, HITS)
    assert marked == answer.replace("within 24 hours.", f"within 24 hours. {check.MARK}")
    assert report["status"] == "checked" and report["flagged"] == 1
    assert [(s["label"], s["marked"]) for s in report["statements"]] == [
        (check.SUPPORTED, False),
        (check.CONTRADICTED, True),
        (check.NOT_MENTIONED, False),
    ]


def test_the_label_needs_the_contradiction_threshold():
    assert check.label(np.array([[0.1, 0.75, 0.15]]), 0.2) == check.NOT_MENTIONED
    assert check.label(np.array([[0.1, 0.3, 0.6]]), 0.2) == check.CONTRADICTED
    assert check.label(np.array([NEUTRAL, ENTAIL]), 0.2) == check.SUPPORTED


def test_the_setting_switches_the_check_off(monkeypatch):
    monkeypatch.setattr(settings, "support_check_enabled", False)
    seen = _model(monkeypatch, lambda *_: CONTRADICT)
    answer = "The controller shall notify a breach within 24 hours."
    assert check.check_answer(answer, SOURCES, HITS) == (answer, check._report("off"))
    assert not seen


@pytest.mark.parametrize(
    "answer",
    [
        "Der Verantwortliche muss die Verletzung innerhalb von 72 Stunden melden.",
        "Le responsable du traitement doit notifier la violation dans les 72 heures.",
    ],
)
def test_other_languages_are_skipped_with_a_note(monkeypatch, answer):
    seen = _model(monkeypatch, lambda *_: CONTRADICT)
    out, report = check.check_answer(answer, SOURCES, HITS)
    assert report["status"] == "skipped" and "did not run" in report["note"]
    assert out == f"{answer}\n\n[Note: {report['note']}]"
    assert not seen


def test_german_sources_are_skipped_with_a_note(monkeypatch):
    seen = _model(monkeypatch, lambda *_: CONTRADICT)
    german = [{"chunk_id": "1", "content": "Die Verarbeitung ist nur rechtmäßig, wenn die Person eingewilligt hat."}]
    _, report = check.check_answer("Processing is lawful only with the consent of the person.", german, [])
    assert report["status"] == "skipped" and "German sources" in report["note"]
    assert not seen


def test_a_missing_model_keeps_the_answer_and_says_so(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "support_model_path", tmp_path)
    monkeypatch.setattr(check, "_model", None)
    answer = "The controller shall notify a breach within 72 hours."
    out, report = check.check_answer(answer, SOURCES, HITS)
    assert out.startswith(answer) and "its model is not installed" in out
    assert report["status"] == "unavailable"


def test_a_broken_model_keeps_the_answer(monkeypatch):
    def broken(_pairs):
        raise RuntimeError("bad model file")

    monkeypatch.setattr(check, "probabilities", broken)
    answer = "The controller shall notify a breach within 72 hours."
    out, report = check.check_answer(answer, SOURCES, HITS)
    assert out.startswith(answer) and report["status"] == "unavailable"


def _stream(monkeypatch, draft):
    chunk = {"id": 1, "content": SOURCES[0]["content"], "metadata": {"title": "GDPR", "source": "gdpr"}, "rerank_score": 5.0}

    async def retrieve(*_a, **_k):
        return [chunk]

    async def tokens(*_a, **_k):
        yield draft

    async def no_vectors(*_a, **_k):
        return []

    async def nothing(*_a, **_k):
        return None

    async def no_links(_db, _q, ranked):
        return ranked

    monkeypatch.setattr(rag, "_retrieve_and_rank", retrieve)
    monkeypatch.setattr("services.llm_client.generate_rag_stream", tokens)
    monkeypatch.setattr(rag, "_stored_vectors", no_vectors)
    monkeypatch.setattr(rag, "get_cached_answer_async", nothing)
    monkeypatch.setattr(rag, "set_cached_answer_async", nothing)
    monkeypatch.setattr(rag, "expand_with_links", no_links)

    async def collect():
        return [e async for e in rag.answer_question_stream(None, "Under GDPR Article 6, when is processing lawful?")]

    return asyncio.run(collect())


def test_the_stream_says_it_is_checking_and_marks_are_not_a_replacement(monkeypatch):
    _model(monkeypatch, lambda *_: CONTRADICT)
    draft = "Under GDPR Article 6, processing is lawful only if the data subject has given consent to the processing."
    events = _stream(monkeypatch, draft)
    assert [e["type"] for e in events] == ["meta", "token", "checking", "final"]
    final = events[-1]
    assert final["answer"] == f"{draft} {check.MARK}"
    assert final["replaced"] is False
    assert final["support"]["flagged"] == 1


def test_a_mostly_marked_answer_keeps_every_statement(monkeypatch):
    _model(monkeypatch, lambda *_: CONTRADICT)
    draft = (
        "Under GDPR Article 6, processing is lawful without any consent of the data subject. "
        "The data subject can never withdraw consent to the processing."
    )
    final = _stream(monkeypatch, draft)[-1]
    assert final["answer_mode"] == "llm" and final["answer"].count(check.MARK) == 2
    assert "never withdraw" in final["answer"]


def test_marks_are_left_out_of_the_conversation_sent_back_to_the_model():
    history = [{"role": "assistant", "content": f"The period is ten days. {check.MARK}"}]
    assert rag._history_block(history) == "Prior conversation:\nAssistant: The period is ten days.\n\n"
