"""Shared setup for the measurements: paths, product settings and the database.

Models and data live outside the repository, under JG_RAG_HOME (default ~/.cache/jg-rag): models/bge-m3,
models/reranker, data/cuad/x/CUADv1.json and the law corpus from `python scripts/download_assets.py`.
The law measurements need PostgreSQL with pgvector 0.8 or later in DATABASE_URL, used for nothing else.
Settings that reach a language model are switched off, as in docker-compose.prod.yml: nothing here calls one.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
HOME = Path(os.environ.get("JG_RAG_HOME", Path.home() / ".cache" / "jg-rag"))
RESULTS = HERE / "results"

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://postgres@127.0.0.1:55481/jg")
os.environ.update(
    HF_HUB_OFFLINE="1",
    EMBEDDING_MODEL_PATH=str(HOME / "models" / "bge-m3"),
    RERANKER_MODEL_PATH=str(HOME / "models" / "reranker"),
    LAW_CORPUS_PATH=os.environ.get("LAW_CORPUS_PATH", str(ROOT / "data" / "raw" / "law_corpus")),
    EMBEDDING_DEVICE="cpu",
    RERANKER_DEVICE="cpu",
    AIRGAP_LATENCY_PROFILE="true",
    ADAPTIVE_HYDE_ENABLED="false",
    QUERY_CACHE_ENABLED="false",
)
sys.path.insert(0, str(ROOT / "backend" / "src"))

