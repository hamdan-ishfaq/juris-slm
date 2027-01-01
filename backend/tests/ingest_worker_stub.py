"""A real Celery worker with stubbed embeddings, for test_ingest_recovery.py.

With INGEST_STUB_HANG_FILE set, it creates that file after writing the first chunk and then sleeps, to be killed there.
"""
import asyncio
import os
import time
from pathlib import Path

import numpy as np

import worker

_insert_chunk = worker.insert_chunk


def _embed(texts, batch_size=16):
    return np.full((len(texts), 1024), 0.01, dtype=np.float32)


async def _insert_then_hang(db, **kwargs):
    await _insert_chunk(db, **kwargs)
    hang = os.environ.get("INGEST_STUB_HANG_FILE")
    if hang:
        await asyncio.sleep(0)
        Path(hang).touch()
        time.sleep(600)


worker.embed_texts = _embed
worker.insert_chunk = _insert_then_hang

if __name__ == "__main__":
    worker.celery_app.worker_main(
        ["worker", "--pool=solo", "--loglevel=info", "-Q", "uploads", "--without-gossip", "--without-mingle"]
    )
