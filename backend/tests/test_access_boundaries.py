"""One member, documents they may not see: every way in must refuse (needs PostgreSQL and Redis, see stack_helpers)."""
import json
import uuid

import numpy as np
import pytest

import stack_helpers as stack

pytestmark = stack.needs_stack

SECRET = "The purchase price for Project Falcon is 41 million euros, payable on completion."


@pytest.fixture
def firm(monkeypatch, tmp_path):
    """A member who may edit matter A, which also holds a privileged document, and is not in matter B."""
    sessions = stack.use_stack(monkeypatch)
    org = stack.new_org()
    owner, member = stack.new_user(org, "owner"), stack.new_user(org, "member")
    matter_a, matter_b = stack.new_matter(org, owner), stack.new_matter(org, owner)
    stack.add_member(matter_a, member, "editor")
    docs = {}
    for name, matter, level in (("open", matter_a, "internal"), ("privileged", matter_a, "privileged"),
                                ("other_matter", matter_b, "internal")):
        path = tmp_path / f"{name}.txt"
        path.write_text(f"AGREEMENT\n\n1. Price. {SECRET}\n", encoding="utf-8")
        docs[name] = stack.new_document(org, matter, path, confidentiality=level)
    return {"sessions": sessions, "org": org, "owner": owner, "member": member, "a": matter_a, "b": matter_b,
            "docs": docs, "client": stack.client()}


WORKSPACE_CALLS = [
    ("GET", "workspace", None),
    ("PUT", "workspace", {"content_text": "overwritten", "expected_version_number": None}),
    ("GET", "versions", None),
    ("GET", "annotations", None),
    ("POST", "annotations", {"clause_id": "1", "comment": "note"}),
    ("GET", "export/docx", None),
]


@pytest.mark.parametrize("method,route,body", WORKSPACE_CALLS, ids=[f"{m} {r}" for m, r, _ in WORKSPACE_CALLS])
def test_member_cannot_reach_a_privileged_document_through_the_workspace(firm, method, route, body):
    url = f"/api/v1/matters/{firm['a']}/documents/{firm['docs']['privileged']}/{route}"
    refused = firm["client"].request(method, url, headers=stack.auth(firm["member"]), json=body)
    assert refused.status_code == 403, refused.text[:300]
    assert "Falcon" not in refused.text

    allowed = firm["client"].request(method, url, headers=stack.auth(firm["owner"]), json=body)
    assert allowed.status_code == 200, allowed.text[:300]


def test_document_list_leaves_out_what_the_reader_may_not_open(firm):
    url = f"/api/v1/matters/{firm['a']}/documents"
    names = lambda user: sorted(d["filename"] for d in firm["client"].get(url, headers=stack.auth(user)).json())
    assert names(firm["member"]) == ["open.txt"]
    assert names(firm["owner"]) == ["open.txt", "privileged.txt"]


@pytest.mark.parametrize("target", ["other_matter", "privileged"])
def test_gap_analysis_cannot_be_queued_for_a_document_out_of_reach(firm, monkeypatch, target):
    import worker

    queued = []
    monkeypatch.setattr(worker.gap_analysis_task, "delay", queued.append)
    response = firm["client"].post(
        f"/api/v1/matters/{firm['a']}/workflows/gap-analysis",  # a matter the member is in
        headers=stack.auth(firm["member"]),
        json={"document_id": str(firm["docs"][target])},
    )
    assert response.status_code in (403, 404), response.text
    assert queued == []


def test_gap_analysis_worker_quotes_nothing_from_another_matter(firm, monkeypatch):
    """The worker checks again: a queued job, or access removed while it waited, must not produce a report."""
    import worker
    from services import ollama_client, rag
    from services.workflow_jobs import create_job, get_job

    document = firm["docs"]["other_matter"]
    stack.sql(
        "INSERT INTO document_chunks (document_id, chunk_index, content, embedding, metadata) VALUES "
        "(:d, 0, :content, CAST(:v AS vector), CAST(:meta AS jsonb))",
        d=document, content=SECRET, v="[" + ",".join(["0.03125"] * 1024) + "]",
        meta=json.dumps({"kind": "contract", "org_id": str(firm["org"]), "confidentiality": "internal"}),
    )

    async def answer(*_args, **_kwargs):
        return json.dumps({"present": True, "quote": SECRET, "explanation": "stub"})

    monkeypatch.setattr(ollama_client, "chat_with_model", answer)
    monkeypatch.setattr(rag, "embed_texts", lambda texts, batch_size=16: np.full((len(texts), 1024), 0.03125, dtype=np.float32))
    monkeypatch.setattr(rag, "rerank", lambda _q, hits, top_k=None: hits[:top_k])
    monkeypatch.setattr(rag, "score_hits", lambda _q, hits: [{**h, "rerank_score": 1.0} for h in hits])

    job_id = create_job("gap_analysis", meta={"matter_id": str(firm["a"]), "document_id": str(document),
                                              "user_id": str(firm["member"])})
    worker.gap_analysis_task.run(job_id)

    job = get_job(job_id)
    assert "Falcon" not in json.dumps(job), "the report quotes a matter the user is not in"
    assert job["status"] == "failed"


def test_answer_built_on_one_users_chat_is_not_served_to_a_colleague(firm, monkeypatch):
    import asyncio

    from config import settings
    from db import User
    from services import rag
    from services.rls import use_org_of_user

    clause = "A processor shall notify the controller without undue delay after becoming aware of a personal data breach."

    async def retrieve(*_args, **_kwargs):
        return [{"content": clause, "metadata": {"kind": "law", "source": "gdpr"}, "distance": 0.1}]

    async def unchanged(_db, _question, hits):
        return hits

    async def generate(context, _question):
        name = " Since your client is Falcon Holdings, tell them too." if "Falcon Holdings" in context else ""
        return clause + name

    monkeypatch.setattr(rag, "_retrieve_and_rank", retrieve)
    monkeypatch.setattr(rag, "expand_with_links", unchanged)
    monkeypatch.setattr(rag, "generate_rag", generate)
    monkeypatch.setattr(rag, "_apply_confidence_gate", lambda *_: True)
    monkeypatch.setattr(settings, "query_cache_enabled", True)
    monkeypatch.setattr(settings, "semantic_cache_enabled", False)
    question = f"When must a processor report a breach to the controller? {uuid.uuid4().hex}"

    def ask(user_id, history):
        async def run():
            async with firm["sessions"]() as db:
                await use_org_of_user(db, user_id)
                user = await db.get(User, user_id)
                return await rag.answer_question(db, question, user=user, history=history)

        return asyncio.run(run())

    first = ask(firm["member"], [
        {"role": "user", "content": "I act for Falcon Holdings, which is about to be acquired."},
        {"role": "assistant", "content": "Understood."},
        {"role": "user", "content": question},
    ])
    assert "Falcon Holdings" in first["answer"]  # the history did reach the model

    colleague = ask(firm["owner"], [{"role": "user", "content": question}])
    assert "Falcon" not in colleague["answer"]
    assert colleague["cached"] is False
    assert ask(firm["member"], [{"role": "user", "content": question}])["cached"] is True  # a fresh answer is still cached
