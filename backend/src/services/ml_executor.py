"""Bounded thread pool for heavy or blocking work that async request code must not run on the event loop.

Embedding, reranking and PDF parsing hold the loop for seconds when called directly from a coroutine, so /health and
every other request wait. ``run_blocking`` moves such a call to this pool and awaits the result. The pool's size is
``ML_EXECUTOR_WORKERS``; models are not guaranteed to be thread-safe, so each model serialises its own calls (see
``embeddings`` and ``reranker``).

Cancellation: a request that is cancelled while its call is still queued never runs it (the pool drops the queued
item). A call already running cannot be stopped from Python; it finishes on its worker thread and frees that worker
when it returns, so the pool's slot is never leaked.
"""
from __future__ import annotations

import asyncio
import functools
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any, TypeVar

from config import settings

T = TypeVar("T")

_pool: ThreadPoolExecutor | None = None


def _executor() -> ThreadPoolExecutor:
    global _pool
    if _pool is None:
        _pool = ThreadPoolExecutor(max_workers=max(1, settings.ml_executor_workers), thread_name_prefix="ml")
    return _pool


async def run_blocking(fn: Callable[..., T], /, *args: Any, **kwargs: Any) -> T:
    """Run ``fn(*args, **kwargs)`` on the bounded pool and return its result to the awaiting coroutine."""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(_executor(), functools.partial(fn, *args, **kwargs))


def reset_for_tests() -> None:
    """Drop the pool so a test can set a new size. Does not stop work already running."""
    global _pool
    if _pool is not None:
        _pool.shutdown(wait=False, cancel_futures=True)
    _pool = None
