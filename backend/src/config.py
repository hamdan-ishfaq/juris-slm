from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "JurisGuard V2"
    environment: str = Field(default="development", validation_alias="ENVIRONMENT")
    database_url: str = "postgresql+asyncpg://juris:juris_password@localhost:5433/juris_db"
    redis_url: str = "redis://localhost:6380/0"
    ollama_base_url: str = Field(default="http://localhost:11434", validation_alias="OLLAMA_BASE_URL")
    ollama_model: str = Field(default="qwen3:8b", validation_alias="OLLAMA_MODEL")
    ollama_aux_model: str = Field(default="qwen2.5:0.5b", validation_alias="OLLAMA_AUX_MODEL")
    ollama_num_gpu: int | None = Field(default=None, validation_alias="OLLAMA_NUM_GPU")
    ollama_num_ctx: int = Field(default=4096, validation_alias="OLLAMA_NUM_CTX")
    # How long Ollama keeps the model loaded. "-1m" means always: a cold load reads the whole model file from disk, which
    # took 83-90 s on the target machine, and the LLM has the GPU to itself (D-001). Ollama rejects "-1" without a unit.
    ollama_keep_alive: str = Field(default="-1m", validation_alias="OLLAMA_KEEP_ALIVE")
    llm_aux_provider: str = Field(default="ollama", validation_alias="LLM_AUX_PROVIDER")
    llm_provider: str = Field(default="ollama", validation_alias="LLM_PROVIDER")
    # Cloud LLM (OpenRouter) sends question and document text off the machine. It is refused unless this is true.
    # A vLLM endpoint is treated the same way when its host is not local or on the private network (see llm_client).
    cloud_llm_opt_in: bool = Field(default=False, validation_alias="CLOUD_LLM_OPT_IN")
    # OpenAI-compatible server for LLM_PROVIDER=vllm (the compose profile "vllm" runs one on the GPU).
    vllm_base_url: str = Field(default="http://vllm:8000/v1", validation_alias="VLLM_BASE_URL")
    vllm_model: str = Field(default="Qwen/Qwen3-8B", validation_alias="VLLM_MODEL")
    vllm_api_key: str = Field(default="", validation_alias="VLLM_API_KEY")
    vllm_timeout_seconds: float = Field(default=120.0, validation_alias="VLLM_TIMEOUT_SECONDS")
    # Requests admitted to the vLLM queue before a new question is refused (429). Separate from GPU_QUEUE_LIMIT, which
    # sizes the Ollama queue. Defaults are not measured; see README, "Serving with vLLM".
    vllm_queue_limit: int = Field(default=32, validation_alias="VLLM_QUEUE_LIMIT")
    # How many requests the server runs together (its --max-num-seqs); used for the retry-time estimate.
    vllm_max_concurrency: int = Field(default=16, validation_alias="VLLM_MAX_CONCURRENCY")
    vllm_disable_thinking: bool = Field(default=True, validation_alias="VLLM_DISABLE_THINKING")
    graph_extraction_enabled: bool = Field(default=True, validation_alias="GRAPH_EXTRACTION_ENABLED")
    query_cache_enabled: bool = Field(default=True, validation_alias="QUERY_CACHE_ENABLED")
    query_cache_ttl_seconds: int = Field(default=3600, validation_alias="QUERY_CACHE_TTL_SECONDS")
    # Semantic cache (D-022): threshold chosen on the first pair set's dev half, adopted on a second, fresh set.
    semantic_cache_enabled: bool = Field(default=True, validation_alias="SEMANTIC_CACHE_ENABLED")
    semantic_cache_threshold: float = Field(default=0.9531, validation_alias="SEMANTIC_CACHE_THRESHOLD")
    semantic_cache_max_entries: int = Field(default=500, validation_alias="SEMANTIC_CACHE_MAX_ENTRIES")
    # GPU admission and priority (D-021). Must match the Ollama server's OLLAMA_NUM_PARALLEL.
    ollama_num_parallel: int = Field(default=1, validation_alias="OLLAMA_NUM_PARALLEL")
    gpu_gate_enabled: bool = Field(default=True, validation_alias="GPU_GATE_ENABLED")
    # From the baseline sweep (eval/reports/capacity_2026-11/baseline.md): saturated, the GPU finishes an answer about
    # every 7 s (8.5 a minute). 16 in the system is about 2 minutes of waiting; beyond that a question is refused.
    gpu_queue_limit: int = Field(default=16, validation_alias="GPU_QUEUE_LIMIT")
    gpu_mean_answer_seconds: float = Field(default=7.0, validation_alias="GPU_MEAN_ANSWER_SECONDS")
    gpu_slot_stale_seconds: int = Field(default=600, validation_alias="GPU_SLOT_STALE_SECONDS")
    gpu_background_max_wait_seconds: float = Field(default=300, validation_alias="GPU_BACKGROUND_MAX_WAIT_SECONDS")
    gpu_background_poll_seconds: float = Field(default=1.0, validation_alias="GPU_BACKGROUND_POLL_SECONDS")
    tracing_enabled: bool = Field(default=False, validation_alias="TRACING_ENABLED")
    openrouter_api_key: str = Field(default="", validation_alias="OPENROUTER_API_KEY")
    openrouter_model: str = Field(
        default="microsoft/phi-4-mini-instruct",
        validation_alias="OPENROUTER_MODEL",
    )
    openrouter_base_url: str = Field(
        default="https://openrouter.ai/api/v1",
        validation_alias="OPENROUTER_BASE_URL",
    )
    training_mount_path: Path = Field(default=Path("/training"), validation_alias="TRAINING_MOUNT_PATH")

    auth_secret_key: str = Field(default="change-me-in-production", validation_alias="AUTH_SECRET_KEY")
    auth_token_expire_minutes: int = 60
    registration_open: bool = Field(default=True, validation_alias="REGISTRATION_OPEN")

    allowed_origins: str = Field(
        default="http://localhost:5173,http://localhost:3000,http://localhost:8002",
        validation_alias="ALLOWED_ORIGINS",
    )
    expose_openapi: bool = Field(default=True, validation_alias="EXPOSE_OPENAPI")
    max_upload_bytes: int = Field(default=20 * 1024 * 1024, validation_alias="MAX_UPLOAD_BYTES")

    embedding_dim: int = 1024
    embedding_model_path: Path = Field(
        default=Path("/app/data/models/bge-m3"), validation_alias="EMBEDDING_MODEL_PATH"
    )
    reranker_model_path: Path = Field(
        default=Path("/app/data/models/reranker"), validation_alias="RERANKER_MODEL_PATH"
    )
    law_corpus_path: Path = Field(
        default=Path("/app/data/raw/law_corpus"), validation_alias="LAW_CORPUS_PATH"
    )

    rag_top_k: int = 20
    rag_rerank_k: int = 5
    rag_max_context_chars: int = 6000

    hybrid_search_enabled: bool = Field(default=True, validation_alias="HYBRID_SEARCH_ENABLED")
    rag_rrf_k: int = Field(default=60, validation_alias="RAG_RRF_K")
    hyde_enabled: bool = Field(default=False, validation_alias="HYDE_ENABLED")
    contextual_retrieval_enabled: bool = Field(default=True, validation_alias="CONTEXTUAL_RETRIEVAL_ENABLED")
    rag_min_rerank_score: float = Field(default=-2.0, validation_alias="RAG_MIN_RERANK_SCORE")
    adaptive_hyde_enabled: bool = Field(default=True, validation_alias="ADAPTIVE_HYDE_ENABLED")
    crag_retry_enabled: bool = Field(default=True, validation_alias="CRAG_RETRY_ENABLED")
    # Search each question of a two-part message on its own (D-025).
    split_questions_enabled: bool = Field(default=True, validation_alias="SPLIT_QUESTIONS_ENABLED")
    airgap_latency_profile: bool | None = Field(default=None, validation_alias="AIRGAP_LATENCY_PROFILE")
    embedding_device: str = Field(default="auto", validation_alias="EMBEDDING_DEVICE")
    # Threads for embedding, reranking and PDF parsing called from request code (services/ml_executor.py).
    ml_executor_workers: int = Field(default=4, validation_alias="ML_EXECUTOR_WORKERS")
    reranker_device: str = Field(default="auto", validation_alias="RERANKER_DEVICE")
    auth_refresh_expire_days: int = Field(default=7, validation_alias="AUTH_REFRESH_EXPIRE_DAYS")
    auth_access_expire_minutes: int = Field(default=15, validation_alias="AUTH_ACCESS_EXPIRE_MINUTES")
    brand_name: str = Field(default="JurisGuard", validation_alias="BRAND_NAME")
    brand_tagline: str = Field(default="V2 · On-Premise", validation_alias="BRAND_TAGLINE")
    brand_logo_url: str = Field(default="", validation_alias="BRAND_LOGO_URL")
    brand_primary_color: str = Field(default="#5eead4", validation_alias="BRAND_PRIMARY_COLOR")
    ocr_enabled: bool = Field(default=True, validation_alias="OCR_ENABLED")
    ocr_min_chars_per_page: int = Field(default=50, validation_alias="OCR_MIN_CHARS_PER_PAGE")
    citation_verify_enabled: bool = Field(default=True, validation_alias="CITATION_VERIFY_ENABLED")
    # Marks statements the cited passage may not back. Off: it missed the project's own bar (D-023). Both thresholds were tuned on ContractNLI dev.
    support_check_enabled: bool = Field(default=False, validation_alias="SUPPORT_CHECK_ENABLED")
    support_model_path: Path = Field(default=Path("/app/data/models/support-nli"), validation_alias="SUPPORT_MODEL_PATH")
    support_check_threads: int = Field(default=2, validation_alias="SUPPORT_CHECK_THREADS")
    # Entailment below this marks the statement. The second only sets the label reported by the API.
    support_mark_threshold: float = Field(default=0.06, validation_alias="SUPPORT_MARK_THRESHOLD")
    support_contradiction_threshold: float = Field(default=0.21, validation_alias="SUPPORT_CONTRADICTION_THRESHOLD")
    semantic_context_min_cosine: float = Field(default=0.55, validation_alias="SEMANTIC_CONTEXT_MIN_COSINE")
    rls_enabled: bool = Field(default=True, validation_alias="RLS_ENABLED")
    rag_min_query_words: int = Field(default=3, validation_alias="RAG_MIN_QUERY_WORDS")
    audit_log_answers: bool = Field(default=False, validation_alias="AUDIT_LOG_ANSWERS")
    chat_history_turns: int = Field(default=3, validation_alias="CHAT_HISTORY_TURNS")
    serve_ui_from_api: bool = Field(default=True, validation_alias="SERVE_UI_FROM_API")
    ui_dist_path: Path = Field(default=Path("/app/frontend/dist"), validation_alias="UI_DIST_PATH")

    # Dev master — local eval/E2E only; disabled by default (enable in .env for dev)
    dev_master_enabled: bool = Field(default=False, validation_alias="DEV_MASTER_ENABLED")
    # In production /metrics needs this as a bearer token, and is hidden when it is unset.
    metrics_token: str = Field(default="", validation_alias="METRICS_TOKEN")
    # The read-only MCP server (D-018): the SHA-256 of its bearer token, the user its calls act as, and accepted hosts.
    mcp_token_sha256: str = Field(default="", validation_alias="MCP_TOKEN_SHA256")
    mcp_user_email: str = Field(default="", validation_alias="MCP_USER_EMAIL")
    mcp_allowed_hosts: str = Field(default="localhost:8003,127.0.0.1:8003,mcp:8000", validation_alias="MCP_ALLOWED_HOSTS")
    dev_master_email: str = Field(
        default="devmaster@example.com",
        validation_alias="DEV_MASTER_EMAIL",
    )
    dev_master_password: str = Field(
        default="DevMasterPass123!",
        validation_alias="DEV_MASTER_PASSWORD",
    )

    @property
    def is_airgap_latency_profile(self) -> bool:
        """Low-latency retrieval settings for on-prem Ollama deployments."""
        if self.airgap_latency_profile is not None:
            return self.airgap_latency_profile
        return self.llm_provider.strip().lower() == "ollama"

    @property
    def effective_access_token_minutes(self) -> int:
        return self.auth_access_expire_minutes if self.auth_access_expire_minutes > 0 else self.auth_token_expire_minutes

    @property
    def is_production(self) -> bool:
        return self.environment.strip().lower() == "production"

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    @field_validator("environment")
    @classmethod
    def normalize_environment(cls, v: str) -> str:
        return (v or "development").strip().lower()


settings = Settings()
