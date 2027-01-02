import asyncio
import logging
import os
import uuid
from celery import Celery
from pathlib import Path
from sqlalchemy import select, text as sql

from config import settings
from db import MatterDocument, engine, async_session_factory
from services import gpu_gate
from services.advanced_chunking import hierarchical_chunk
from services.contextual_retrieval import build_embedding_text
from services.embeddings import embed_texts
from services.rls import set_rls_org_context, use_org_of_corpus_source, use_org_of_user
from services import ingest_jobs
from services.ingest_jobs import PermanentIngestError
from services.document_routing import document_description
from services.vector_store import delete_by_document_id, insert_chunk, set_document_description

celery_app = Celery(
    "juris_worker",
    broker=settings.redis_url,
    backend=settings.redis_url,
)
celery_app.conf.update(
    task_time_limit=int(os.environ.get("CELERY_TASK_TIME_LIMIT", "600")),
    task_soft_time_limit=int(os.environ.get("CELERY_TASK_SOFT_TIME_LIMIT", "540")),
    # Uploads and contract reviews have separate queues, each with its own worker (docker-compose.yml).
    task_routes={
        "worker.process_document_task": {"queue": "uploads"},
        "worker.ingest_corpus_task": {"queue": "uploads"},
        "worker.gap_analysis_task": {"queue": "reviews"},
    },
    # An unacknowledged job is given out again after this long, so it must exceed the longest job.
    broker_transport_options={"visibility_timeout": int(os.environ.get("CELERY_VISIBILITY_TIMEOUT", "14400"))},
    worker_prefetch_multiplier=1,
    beat_schedule={
        "sweep-stuck-documents": {
            "task": "worker.sweep_documents_task",
            "schedule": ingest_jobs.SWEEP_INTERVAL_SECONDS,
        }
    },
)


async def _process_document_async(document_id: uuid.UUID) -> dict:
    """Claim the document and process it. Transient errors propagate, with the document back in "pending"."""
    async with async_session_factory() as db:
        claim = await ingest_jobs.claim_document(db, document_id)
    if claim is None:
        return {"status": "skipped", "message": "Document is missing, finished or held by another worker"}

    try:
        with ingest_jobs.Heartbeat(document_id, claim):
            return await _ingest_claimed_document(document_id, claim)
    except Exception as exc:
        transient = ingest_jobs.is_transient(exc)
        ocr_used = False
        if isinstance(exc, PermanentIngestError):
            status, reason, ocr_used = "failed", str(exc), exc.ocr_used
        elif not transient:
            status, reason = "failed", f"Processing failed ({type(exc).__name__}): {str(exc)[:200]}"
        elif claim.attempt < ingest_jobs.MAX_ATTEMPTS:
            status, reason = "pending", f"Temporary problem ({type(exc).__name__}); trying again"
        else:
            status, reason = "failed", f"Gave up after {claim.attempt} attempts ({type(exc).__name__})"
        logging.getLogger("jurisguard.worker").warning(
            "ingest doc_id=%s attempt=%s -> %s", document_id, claim.attempt, status, exc_info=True
        )
        async with async_session_factory() as db:
            await ingest_jobs.release_document(
                db, document_id, claim, status=status, error=reason, ocr_used=ocr_used
            )
        if status == "pending":
            raise
        return {"status": "error", "message": reason}


async def _ingest_claimed_document(document_id: uuid.UUID, claim: ingest_jobs.Claim) -> dict:
    """Write chunks, graph and the "processed" status in one transaction."""
    async with async_session_factory() as db:
        await set_rls_org_context(db, claim.org_id)
        result = await db.execute(select(MatterDocument).where(MatterDocument.id == document_id))
        doc = result.scalar_one_or_none()
        if not doc:
            return {"status": "error", "message": "Document not found"}

        file_path = Path(doc.file_path)
        if not file_path.exists():
            raise PermanentIngestError("File not found on disk")

        from services.document_parser import parse_document_ex

        try:
            parsed = parse_document_ex(file_path, doc.filename)
        except MemoryError:
            raise
        except Exception as exc:
            raise PermanentIngestError(
                f"Could not read this file; it may be damaged or password protected ({type(exc).__name__})"
            ) from exc
        text = parsed.text
        ocr_used = parsed.ocr_used
        if not (text or "").strip():
            raise PermanentIngestError(
                "No text extracted from document; upload TXT or enable OCR for scanned PDFs", ocr_used=ocr_used
            )
        chunk_items = hierarchical_chunk(text)

        if not chunk_items:
            raise PermanentIngestError("No text extracted from document", ocr_used=ocr_used)

        await delete_by_document_id(db, document_id)
        own_nodes = "SELECT id FROM graph_nodes WHERE document_id = :doc_id"
        await db.execute(
            sql(f"DELETE FROM graph_edges WHERE source_node_id IN ({own_nodes})"),  # nosec B608
            {"doc_id": document_id},
        )
        await db.execute(sql("DELETE FROM graph_nodes WHERE document_id = :doc_id"), {"doc_id": document_id})

        embed_inputs: list[str] = []
        for item in chunk_items:
            meta = {
                "source": "contract",
                "title": doc.filename,
                "kind": "contract",
                "document_id": str(document_id),
                "confidentiality": doc.confidentiality,
                "matter_id": str(doc.matter_id),
                "parent_id": item.get("parent_id"),
                "parent_title": item.get("parent_title"),
                "parent_content": item.get("parent_content"),
                "child_index": item.get("child_index"),
                "ocr_used": ocr_used,
            }
            if settings.contextual_retrieval_enabled:
                embed_inputs.append(build_embedding_text(item["content"], meta))
            else:
                embed_inputs.append(item["content"])

        vectors = embed_texts(embed_inputs)
        # Lets a question find this document by what it calls it, when the filename rule doesn't match (D-015).
        await set_document_description(
            db, document_id, embed_texts([document_description(doc.filename, text)])[0]
        )
        from db import GraphNode, GraphEdge, Matter

        matter = await db.get(Matter, doc.matter_id)
        org_id_str = str(doc.org_id or (matter.org_id if matter else "")) or None

        nodes_created = 0
        edges_created = 0

        from services.graph_extractor import extract_graph_from_text

        for i, (item, vec) in enumerate(zip(chunk_items, vectors)):
            meta = {
                "source": "contract",
                "title": doc.filename,
                "kind": "contract",
                "document_id": str(document_id),
                "confidentiality": doc.confidentiality,
                "matter_id": str(doc.matter_id),
                "parent_id": item.get("parent_id"),
                "parent_title": item.get("parent_title"),
                "parent_content": item.get("parent_content"),
                "child_index": item.get("child_index"),
                "ocr_used": ocr_used,
            }
            if org_id_str:
                meta["org_id"] = org_id_str
            await insert_chunk(
                db,
                document_id=document_id,
                chunk_index=i,
                content=item["content"],
                embedding=vec,
                metadata=meta,
            )

            graph_data = {"nodes": [], "edges": []}
            if settings.graph_extraction_enabled:
                graph_data = await extract_graph_from_text(item["content"])
            node_map = {}
            for node_data in graph_data.get("nodes", []):
                node_name = node_data.get("name")
                if not node_name:
                    continue
                node = GraphNode(
                    document_id=document_id,
                    org_id=doc.org_id,
                    name=node_name,
                    type=node_data.get("type", "Concept"),
                    description=node_data.get("description", ""),
                )
                db.add(node)
                node_map[node_name] = node
                nodes_created += 1

            await db.flush()

            for edge_data in graph_data.get("edges", []):
                src_name = edge_data.get("source")
                tgt_name = edge_data.get("target")
                rel = edge_data.get("relationship", "RELATES_TO")
                if src_name in node_map and tgt_name in node_map:
                    edge = GraphEdge(
                        source_node_id=node_map[src_name].id,
                        target_node_id=node_map[tgt_name].id,
                        relationship=rel,
                        chunk_index=i,
                    )
                    db.add(edge)
                    edges_created += 1

        if not await ingest_jobs.finish_document(db, document_id, claim, ocr_used=ocr_used):
            # Another worker took the document over, or it was deleted: keep nothing from this run.
            await db.rollback()
            return {"status": "skipped", "message": "Superseded by another worker"}
        await db.commit()

        logging.getLogger("jurisguard.worker").info(
            "graph_yield doc_id=%s chunks=%s nodes=%s edges=%s ocr=%s",
            document_id,
            len(chunk_items),
            nodes_created,
            edges_created,
            ocr_used,
        )
        return {
            "status": "success",
            "chunks": len(chunk_items),
            "graph_nodes": nodes_created,
            "graph_edges": edges_created,
        }


# acks_late + reject_on_worker_lost: the message stays in Redis until the job ends, so a crash does not lose it.
# ignore_result: nothing reads the result, and publishing must not wait on the result backend.
@celery_app.task(bind=True, acks_late=True, reject_on_worker_lost=True, ignore_result=True, max_retries=None)
def process_document_task(self, document_id_str: str):
    """Run async ingest in an isolated event loop; dispose DB pool after each task."""
    doc_id = uuid.UUID(document_id_str)

    async def _run() -> dict:
        try:
            with gpu_gate.background_lane():
                return await _process_document_async(doc_id)
        finally:
            await engine.dispose()

    try:
        return asyncio.run(_run())
    except Exception as exc:
        # The database attempt count bounds claimed runs; this also bounds failures before a claim.
        if not ingest_jobs.is_transient(exc) or self.request.retries >= ingest_jobs.MAX_RETRIES:
            raise
        raise self.retry(exc=exc, countdown=ingest_jobs.retry_delay(self.request.retries + 1))


@celery_app.task(ignore_result=True)
def sweep_documents_task():
    """Every few minutes (beat): queue documents again whose job was lost, or fail them when out of attempts."""

    async def _run() -> dict:
        queued = 0
        try:
            async with async_session_factory() as db:
                for document_id in await ingest_jobs.sweep_documents(db):
                    # If the broker is down this raises, and the next sweep finds the document still waiting.
                    process_document_task.delay(str(document_id))
                    await ingest_jobs.mark_queued(db, document_id)
                    queued += 1
        finally:
            await engine.dispose()
        return {"queued": queued}

    return asyncio.run(_run())


@celery_app.task
def gap_analysis_task(job_id: str):
    async def _run() -> dict:
        from db import User
        from deps import get_document_in_matter
        from services.agents.gap_analysis import run_gap_analysis
        from services.workflow_jobs import get_job, update_job

        job = get_job(job_id)
        if not job:
            return {"status": "error", "message": "Job not found"}
        meta = job.get("meta") or {}
        update_job(job_id, status="running", progress_step="review_contract")
        try:
            async with async_session_factory() as db:
                await use_org_of_user(db, uuid.UUID(meta["user_id"]))
                user = await db.get(User, uuid.UUID(meta["user_id"]))
                if not user:
                    raise ValueError("User not found")
                # Checked again here: access may have been removed while the job waited.
                await get_document_in_matter(db, user, uuid.UUID(meta["matter_id"]), uuid.UUID(meta["document_id"]))
                with gpu_gate.background_lane():  # each model call waits for users' questions (D-021)
                    report = await run_gap_analysis(
                        db,
                        matter_id=uuid.UUID(meta["matter_id"]),
                        document_id=uuid.UUID(meta["document_id"]),
                        user=user,
                        baseline=meta.get("baseline", "gdpr"),
                        commit=db.commit,
                    )
                await db.commit()
            update_job(job_id, status="completed", progress_step="report", report=report)
            return {"status": "completed", "job_id": job_id}
        except Exception as exc:
            update_job(job_id, status="failed", error=str(exc)[:500])
            return {"status": "failed", "error": str(exc)}
        finally:
            await engine.dispose()

    return asyncio.run(_run())


@celery_app.task
def chat_task(job_id: str):
    async def _run() -> dict:
        from db import User
        from routers.chat import _audit_chat, _resolve_thread
        from routers.threads import append_message
        from services.rag import answer_question, load_thread_history
        from services.workflow_jobs import get_job, update_job

        job = get_job(job_id)
        if not job:
            return {"status": "error", "message": "Job not found"}
        meta = job.get("meta") or {}
        update_job(job_id, status="running", progress_step="retrieve")
        try:
            async with async_session_factory() as db:
                await use_org_of_user(db, uuid.UUID(meta["user_id"]))
                user = await db.get(User, uuid.UUID(meta["user_id"]))
                if not user:
                    raise ValueError("User not found")
                from schemas import ChatRequest

                body = ChatRequest(
                    message=meta["message"],
                    use_law_corpus=meta.get("use_law_corpus", True),
                    use_hyde=meta.get("use_hyde", False),
                    thread_id=uuid.UUID(meta["thread_id"]) if meta.get("thread_id") else None,
                )
                thread_id = await _resolve_thread(db, user, body)
                await append_message(db, thread_id=thread_id, role="user", content=body.message, org_id=user.org_id)
                history = await load_thread_history(db, thread_id, max_turns=settings.chat_history_turns)
                await db.commit()

                update_job(job_id, progress_step="generate")
                result = await answer_question(
                    db,
                    body.message,
                    use_law_corpus=body.use_law_corpus,
                    user=user,
                    use_hyde=body.use_hyde,
                    history=history,
                    skip_cache=meta.get("skip_cache", False),
                )
                await append_message(
                    db,
                    thread_id=thread_id,
                    role="assistant",
                    content=result["answer"],
                    sources=result.get("sources"),
                    model=result.get("model"),
                    org_id=user.org_id,
                )
                await _audit_chat(
                    db,
                    user,
                    question=body.message,
                    result=result,
                    thread_id=thread_id,
                    use_law_corpus=body.use_law_corpus,
                )
                await db.commit()
            report = {
                "answer": result["answer"],
                "model": result["model"],
                "sources": result.get("sources") or [],
                "thread_id": str(thread_id),
                "cached": result.get("cached", False),
                "answer_mode": result.get("answer_mode"),
                "support": result.get("support"),
                "timings_ms": result.get("timings_ms"),
            }
            update_job(job_id, status="completed", progress_step="done", report=report)
            return {"status": "completed", "job_id": job_id}
        except Exception as exc:
            update_job(job_id, status="failed", error=str(exc)[:500])
            return {"status": "failed", "error": str(exc)}
        finally:
            await engine.dispose()

    async def _gated() -> dict:
        # Queued already, so never rejected; counted so background jobs yield to it (D-021).
        async with gpu_gate.interactive_slot(force=True):
            return await _run()

    return asyncio.run(_gated())


@celery_app.task
def ingest_corpus_task(source_id: str):
    async def _run() -> dict:
        from db import CorpusSource
        from services.corpus_ingest import ingest_file_corpus

        async with async_session_factory() as db:
            await use_org_of_corpus_source(db, uuid.UUID(source_id))
            src = await db.get(CorpusSource, uuid.UUID(source_id))
            if not src:
                return {"status": "error", "message": "Source not found"}
            src.status = "processing"
            await db.commit()
            try:
                count = await ingest_file_corpus(
                    db,
                    file_path=Path(src.file_path),
                    source=src.slug,
                    title=src.title,
                    document_id=src.document_id,
                    jurisdiction=src.jurisdiction,
                    org_id=src.org_id,
                )
                src.chunk_count = count
                src.status = "processed" if count > 0 else "failed"
                await db.commit()
                if count > 0:
                    from services.query_cache import bump_corpus_version

                    bump_corpus_version()
                return {"status": src.status, "chunks": count}
            except Exception as exc:
                src.status = "failed"
                await db.commit()
                return {"status": "failed", "error": str(exc)}
            finally:
                await engine.dispose()

    async def _background() -> dict:
        with gpu_gate.background_lane():
            return await _run()

    return asyncio.run(_background())
