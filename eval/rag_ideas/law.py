#!/usr/bin/env python3
"""Measure the law pipeline before generation, through the product's own `_prepare`: search, rerank, gate, citation graph.

  law.py build                      migrate and ingest the law corpus (once; CPU embedding)
  law.py run --variants off,retry,split,multi_query --split tune
"""
import argparse
import asyncio
import json
import os
import subprocess
import sys
import time

import env

VARIANTS = {
    # (retry once with a reworded query, split two-part questions, the sentence-level multi_query option)
    "off": (False, False, False),
    "retry": (True, False, False),
    "split": (False, True, False),
    "multi_query": (False, False, True),
}


async def build() -> None:
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"], cwd=env.ROOT / "backend", check=True,
        env={**os.environ, "PYTHONPATH": str(env.ROOT / "backend" / "src")},
    )
    import ingest_law

    await ingest_law.main()


async def run(variants: list[str], split: str, questions_file: str) -> None:
    from config import settings
    from db import async_session_factory
    from services import rag

    rows = [json.loads(line) for line in (env.HERE / questions_file).read_text().splitlines()]
    rows = [r for r in rows if split == "all" or r["split"] == split]
    env.RESULTS.mkdir(exist_ok=True)
    async with async_session_factory() as db:
        for name in variants:
            settings.crag_retry_enabled, settings.split_questions_enabled, multi_query = VARIANTS[name]
            out = []
            for row in rows:
                started = time.perf_counter()
                prepared = await rag._prepare(
                    db, row["question"], use_law_corpus=True, document_id=None, user=None, use_hyde=False,
                    multi_query=multi_query, skip_cache=True,
                )
                seconds = time.perf_counter() - started
                refused = "result" in prepared
                in_context = []
                if not refused:
                    sent = {source["chunk_id"] for source in prepared["sources"]}
                    for hit in prepared["ranked"]:
                        meta = hit.get("metadata") or {}
                        if str(hit.get("id")) in sent:
                            in_context.append([meta.get("source"), meta.get("article")])
                found = [gold in in_context for gold in row["gold"]]
                out.append({"id": row["id"], "kind": row["kind"], "style": row.get("style"), "refused": refused,
                            "gold": len(found), "found": sum(found), "context": in_context, "seconds": round(seconds, 2)})
            path = env.RESULTS / f"law_{split}_{name}.json"
            path.write_text(json.dumps(out, indent=1) + "\n")
            print(path.name, len(out), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["build", "run"])
    parser.add_argument("--variants", default="off,retry")
    parser.add_argument("--split", default="tune")
    parser.add_argument("--questions", default="law_questions.jsonl")
    args = parser.parse_args()
    asyncio.run(build() if args.command == "build" else run(args.variants.split(","), args.split, args.questions))
