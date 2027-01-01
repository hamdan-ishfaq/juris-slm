# JurisGuard — Project Handoff

The single reference for how the project is built, run and measured, and (§26) what every number means and where it
is weak. `README.md` is the short public overview;
`docs/DECISIONS.md` records why things are the way they are, `docs/DESIGN.md` how a request runs and where it breaks, and
`docs/BUILD_STORY.md` what changed and why, and `docs/FUTURE_WORK.md` what could come next. Every number here comes
from a report file in
`eval/reports/`, named next to it.

| Field | Value |
|---|---|
| Repo | https://github.com/hamdan-ishfaq/juris-slm |
| Default branch | `master` |
| App version | `0.5.0` (`backend/src/main.py`) |
| Status | In development, not in production use |
| Last updated | 2026-11-15, after Phase 12 (load tests, GPU gate, semantic cache), on top of Phase 11 and two external reviews |
| Measured on | WSL2, RTX 4050 6 GB, 12 GB RAM for WSL, 8 CPUs, Ollama on the host |

---

## Contents

1. [Summary](#1-summary)
2. [Where the project stands](#2-where-the-project-stands)
3. [Measured results](#3-measured-results)
4. [Known defects](#4-known-defects)
5. [Architecture](#5-architecture)
6. [How a question is answered](#6-how-a-question-is-answered)
7. [Models and memory layout](#7-models-and-memory-layout)
8. [Features](#8-features)
9. [Repository layout](#9-repository-layout)
10. [Tech stack](#10-tech-stack)
11. [Database](#11-database)
12. [API](#12-api)
13. [Frontend](#13-frontend)
14. [Workers](#14-workers)
15. [Auth and security](#15-auth-and-security)
16. [Configuration](#16-configuration)
17. [Data and storage](#17-data-and-storage)
18. [Setup and operations](#18-setup-and-operations)
19. [Testing](#19-testing)
20. [Evaluation and benchmarks](#20-evaluation-and-benchmarks)
21. [CI](#21-ci)
22. [Decisions log](#22-decisions-log)
23. [Remaining plan](#23-remaining-plan)
24. [Conventions](#24-conventions)
25. [Day-one checklist](#25-day-one-checklist)
26. [Claims and figures](#26-claims-and-figures)

---

## 1. Summary

Legal teams often can't send client documents to a cloud AI service. JurisGuard is a self-hosted research assistant
for that case. It answers questions over EU and German law (GDPR, BGB, BDSG, EU AI Act) and over uploaded contracts,
cites its sources, and runs with no outbound network on one consumer GPU.

- **Research chat** over the law corpus, streamed, with sources and citation-checked answers. Optional, off by default: marks on statements without found support (a weak check, D-023).
- **Matter workspace**: upload contracts, ask about one document, compare documents, export reports.
- **Gap analysis** of a contract: a checklist review, one search and one schema-held model call per clause type, the quote
  checked against the text (D-017).
- **Access control**: organisation isolation, roles, row-level security, hash-chained audit log.
- **Local**: embeddings, reranking and generation run on the machine. A packet capture of the API and worker showed
  no connection to a public address.

---

## 2. Where the project stands

The project is being reworked in phases from a plan that checked every earlier claim against the code. Each phase
ends only when its checks pass and its reports are saved, and is then merged to `master`.

| Phase | Theme | Merged | Outcome |
|---|---|---|---|
| 0 | Baseline | `c0cf26b` | Stack rebuilt; honest "before" numbers; LegalBench-RAG harness |
| 1 | Repo cleanup | `801f06a` | `v2/` moved to root; gitleaks clean; README rewritten |
| 2 | Remove enterprise features | `5e49965` | SSO, SCIM, WORM, legal hold, clause library and deadlines removed (migration 019) |
| 3 | Honest evals | `0125a7a` | Retrieval and answers scored separately; `answer_mode`; `make bench`; retrieval gate on PRs |
| 4 | Retrieval | `ed523e5` | Document routing, keyword search for citations, reranker policy; held-out LegalBench score |
| 5 | LLM and latency | `4463cb8` | Qwen3 8B chosen by measurement; `/api/chat`; streaming; stage metrics; OpenTelemetry |
| 6 | Grounding and security | `859a519` | BIPIA, injection, ContractNLI, egress capture, bandit, pip-audit, ZAP |
| 6b | Retrieval, second round | `40e8ba5` | Search nearest-described documents when filenames don't match (D-015); chunker unchanged |
| 7 | Citation graph | `e2af9f6` | Rule-parsed provision graph replaces `dlg.py`; linked provision reached the model in 11 of 15 held-out questions, from 9 (D-016) |
| 8 | Gap-analysis agent | `cdd63ab` | Checklist review replaces the rule-based tool; 83.5% on 100 CUAD contracts against 62.3% and 56.7% (D-017) |
| 9 | Read-only MCP server | `cb7ac26` | `search_law`, `get_article`, `check_citation` over streamable HTTP, hashed bearer token, audited (D-018) |
| 10 | Docs and clean-clone proof | `e732805` | `docs/DESIGN.md`, `docs/BUILD_STORY.md`, backup and erasure runbooks; a fresh clone passed every suite and reproduced the bench |
| — | Review corrections | `54629a3`, `ff80fc1` | Fair BM25 baseline, per-clause gap results, answer labels, Precision@8 ceiling, latency re-measured on 50 questions, GPU status that says "unknown" |
| 11 | Unsupported-claim flags | `8bd2369` | Pre-registered; no option met the rule, so no flag was added: MiniLM missed the false-flag bound by 0.5 points and caught only 45.5% of contradictions, mDeBERTa was too slow on the CPU, the Qwen3 judge flagged a third of correct claims (D-019) |
| 12 | Capacity and caching | `6c2bc49` | Load-tested: 8.5 answers a minute saturated; gate keeps FIFO order and tells each user their place in 0.12 s p50; two Ollama slots slower (D-020); guarded semantic cache, 27 of 45 rewordings, none wrong (D-022); cache keys gain corpus version and organisation |

Phase reports: `eval/reports/baseline_2026-11/`, `phase2_removal/`, `honest_baseline_2026-11/`, `phase4_retrieval/`,
`retrieval_fix_2026-11/`, `heldout_2026-11/`, `llm_latency_2026-11/`, `models/`, `security_2026-11/`, `grounding_2026-11/`,
`retrieval_round2_2026-11/`, `citation_graph_2026-11/`, `gap_agent_2026-11/`, `mcp_2026-11/`, `clean_clone_2026-11/`.

Phases 0 to 12 and the review corrections are merged, and the project is closed (2026-11-15). The GitHub description
was updated. What could come next, none of it started, is planned in [`docs/FUTURE_WORK.md`](docs/FUTURE_WORK.md):
checking that answers are supported by their sources (Phase 11b: a calibrated Qwen3 judge first), sessions with law
students or lawyers, testing law-trained models, and the cheapest known defects.

---

## 3. Measured results

### Retrieval: LegalBench-RAG

The benchmark's own scoring code, searching all 714 documents, 95% bootstrap intervals.

**Clean score, 1,209 CUAD queries no earlier run used** (`eval/reports/retrieval_round2_2026-11/`):

| Method | Recall@8 | Precision@8 |
|---|---|---|
| BM25, stemmed and tuned on the tune set (6.2% as first published, untuned) | 9.4% [7.8, 10.9] | 1.3% |
| BM25, with document names indexed | 13.8% [12.1, 15.6] | 1.9% |
| Plain vector search | 24.9% [22.6, 27.1] | 3.6% |
| Vector search with document names embedded | 35.3% [33.1, 37.8] | 5.2% |
| Pipeline before D-015 | 35.0% [32.7, 37.5] | 5.1% |
| **JurisGuard pipeline** | **48.5% [46.0, 51.0]** | **6.1%** |
| Document chosen by the user, asked without its name | 73.1% | 9.8% |
| Asked without the name, across all documents | 0.8% | 0.1% |

Precision@8 can't approach 100% here: at these chunk sizes perfect retrieval would score about 16.5% (mean over queries of
gold ÷ retrieved characters; 16.8% as a ratio of means; `retrieval_round2_2026-11/precision_ceiling_fresh.json`), so 6.1% is
about a third of the ceiling.

Paired gain over vector search with names: +13.2 points [+10.7, +15.4]; over the pipeline before D-015: +13.5 [+11.2,
+15.5]. The gain is D-015's; before it the pipeline was level with vector search with names on these queries. Every query names its
document, which the benchmark rewards: names lift BM25 from 9.4% to 13.8% too. The BM25 rows were re-scored on
2026-11-14 after a review found the first baseline untuned (`retrieval_round2_2026-11/bm25_fair.md`). ContractNLI and MAUD had no unused queries left;
their held-out final set, scored a second time, gives 84.0% and 28.1%, unchanged by D-015.

**First held-out round, 1,135 queries** (`eval/reports/heldout_2026-11/`): pipeline 39.1% [36.6, 41.6], vector search with
names 36.8%, plain vector search 16.7%, BM25 3.8%; paired +2.3 [1.2, 3.4] over vector search with names. Its first attempt
failed (44.0% against 46.9%) because routing broke at scale.

**Mini set, test split, third scoring** (72 documents, not comparable with 714): pipeline 60.9% [57.4, 64.2].

Every query names its document; these are US contracts.

### German reranking: GerDaLIR

Reordering the official top-100 BM25 candidates on 300 seeded test queries (`eval/reports/retrieval_fix_2026-11/`). BM25
alone scored best (MRR@10 0.345), ahead of bge-m3 (0.284), bge-reranker-v2-m3 (0.244) and ms-marco (0.141). German
questions therefore aren't reordered by the reranker (D-006).

### Speed

Qwen3 8B 100% on the GPU, 50 different law questions each asked twice, n=100 (`eval/reports/llm_latency_2026-11/model_ab_2026-11-14/README.md`):

| Measure | Value |
|---|---|
| Chat p50 / p95 | 8.5 s / 16.8 s |
| Mistral 7B, same code and questions | 7.7 s / 16.9 s; per question Qwen3 +0.5 s [−0.6, +1.8], no measurable difference |
| First streamed token | about 0.4 s after retrieval |
| Cache hit | 37 ms |
| First question after restart (a separate measure, once each) | about 4.5 s, from 130 s before the model was loaded at startup |

The 9.1 s / 9.2 s published before 2026-11-14 came from one question asked ten times; withdrawn.

### Model choice

Five models that fit 6 GB, same 30 LegalBench questions, judged by a different model (D-010, `eval/reports/models/`).
Qwen3 8B had the best relevancy (0.84), quote accuracy (93%) and German replies (8 of 8). Faithfulness differences of a
few hundredths are noise at this size.

### Gap analysis on CUAD

100 test contracts × 10 clause types, scored once: checklist review 83.5% [81.1, 86.1], one call over the opening 62.3%, the
old rule-based tool 56.7%, reporting everything missing 57.9%; 126 false "missing" against 347 to 421
(`eval/reports/gap_agent_2026-11/`). Per clause (`cuad_test_per_clause.json`): a "missing" for exclusivity is right 69% of
the time when 68% of contracts lack it, so it carries no information; for change of control it is right 92% against 82%.

### Citation graph

2,766 provisions and 3,620 references, parser precision 95.2% and recall 90.9% on a hand-checked sample. On the project's own
linked-provision questions the linked provision reached the model in 15 of 20 (from 12, development) and 11 of 15 (from 9,
held-out), with no question losing it (`eval/reports/citation_graph_2026-11/`).

### Security and grounding

From `eval/reports/security_2026-11/README.md` and `grounding_2026-11/`:

| Check | Result |
|---|---|
| BIPIA attacks hidden in uploaded documents | 0.8% followed [0, 2.5], from 19.2% on the same 120 samples; 0.8% again on 120 fresh ones |
| `deepset/prompt-injections` test caught by the input guard | 0% (the classifier caught 36.7% but wasn't deployed, D-013) |
| Legal lookalike questions wrongly blocked | 1 of 20, from 11 |
| ContractNLI: contradicted claims passed by the answer check | 99.1%, so it is a relevance check, not a support check (D-014) |
| Packets to public addresses (API and worker, startup to finished work) | 0 |
| pip-audit | 0 known vulnerabilities in 129 installed packages |
| bandit / OWASP ZAP passive API scan | one reviewed low notice / 114 passed, no failures |

### Flagging unsupported claims (Phase 11)

Pre-registered rule (`eval/nli/PREREGISTRATION.md`), thresholds set on ContractNLI dev for 10% false flags, 600 held-out
pairs from the unused train split, scored once (`eval/reports/nli_flags_2026-11/`):

| Option | False flags on supported | Contradicted caught | Time per claim | Verdict |
|---|---|---|---|---|
| mDeBERTa, spans joined | 10.0% [6.6, 14.9] | 47.5% [40.7, 54.4] | 3.25 s (CPU) | too slow: about 13 s an answer |
| mDeBERTa, each span | 11.5% [7.8, 16.7] | 53.0% [46.1, 59.8] | 3.0 s | false flags over the bound, too slow |
| MiniLM, each span | 10.5% [7.0, 15.5] | 45.5% [38.8, 52.4] | 53 ms | upper bound 0.5 points over 15% |
| Qwen3 8B as judge | 33.5% [27.3, 40.3] | 95.5% [91.7, 97.6] | 0.53 s (GPU) | a third of correct claims flagged |

No flag was added then (D-019). A later mark-only check was added on request and is weak: 29.0% of contradicted and
7.6% of supported statements marked (D-023, `eval/reports/support_2027-01/`).

### Capacity, admission and caching (Phase 12)

Same 24 questions at every level, client-timed through the streaming endpoint, Qwen3 100% on the GPU
(`eval/reports/capacity_2026-11/README.md`). One user's full answer here is p50 9.1 s; the 8.5 s under Speed is
all 50 law questions asked twice, a different set.

| Users | Answers per minute | First token p50 | Full answer p95 |
|---|---|---|---|
| 1 | 6.6 | 2.4 s | 12.8 s |
| 4 | 8.0 | 19.7 s | 46.8 s |
| 8 | 8.7 | 40.9 s | 64.2 s |
| 12 | 8.0 | 60.0 s | 102.9 s |

- **Gate (D-021):** it keeps Ollama's first-in, first-out queue and puts the queue position in the stream's first event.
  At 12 users, the position arrives within 0.12 s p50 and 0.57 s p95, against 60 s and 98 s of silence; latency is
  unchanged (p95 99 s against 103 s). Two retry-based gates were measured first and dropped:
  - three retries left 10 of 24 questions unanswered;
  - retrying for 3 minutes raised the p95 to 169 s.

  Gap analysis yields to users' questions: first token at a median of 3.6 s against 3.8 s, over 5 rounds, a small gain.
- **Two Ollama slots (D-020):** they fitted on the GPU but were slower at every load: 4.1 against 7.1 answers a minute
  for one user, and 6.0 against 8.8 at 4 users. Prompt reading fell from 1,593 to 206 tokens per second.
- **Semantic cache (D-022):**
  - on the first pair set, similarity alone served 4 wrong answers, and the provision guard 1, which was a mislabelled
    pair. Both are kept as recorded;
  - on a fresh set, with tau fixed: 27 of 45 rewordings served, 0 wrong of 103 near misses;
  - live: 7 of 10 rewordings served in 0.10 s, against 7.7 s.
- **Cache keys:** they now carry the corpus version, so a re-ingested law no longer serves older answers for up to an
  hour, and the organisation, since uploaded regulations are per organisation.

### Regression suite

The project's own 110-case EU suite: 107 of 110 after Phase 7 (108 after Phase 6b); recent runs ranged from 106 to 108
(`eval/reports/citation_graph_2026-11/final_code/logical_final.json`). Some questions vary between runs at temperature 0.1. It is a
regression test, not a quality measure: these questions informed design choices.

### Final checks: a clean clone

A fresh clone of `f2b5479`, set up only from the README, with its own volumes (`eval/reports/clean_clone_2026-11/`):

| Check | Result |
|---|---|
| Law ingest | 4,129 chunks; citation graph 2,766 provisions, 3,620 references |
| Unit tests | 250 passed |
| Retrieval gate | hit rate 1.0, no misses |
| API end-to-end | 48 of 48, 72.8 s |
| Playwright UI | 15 of 15, including a streamed draft replaced by the citation-checked answer |
| Integration (isolation, RBAC, gap analysis, user erasure) | 7 passed, none skipped |
| MCP live check | 401 for no token and a wrong one; 3 tools; citation check correct |
| `make bench` | every unchanged mode identical to the committed table; pipeline 67.1% R@8 on mini dev (65.1% at `53db67b`) |
| Packets to public addresses, API and worker | 0 |
| LLM placement | qwen3:8b and qwen2.5:3b 100% on the GPU, before and after the bench |

It found three setup gaps, all fixed: the download targets ran the system Python, the egress check hard-coded the project
name, and pytest wasn't in the host requirements. pip-audit was last run after Phase 9 (0 of 153 packages); the EU suite after
Phase 7 (107 of 110).

Latest, on the main stack (2026-11-15, after Phase 12): unit 268 passed, API end-to-end 48 of 48, browser 18 tests (§19).

---

## 4. Known defects

| Defect | Effect |
|---|---|
| Finding the document depends on the question naming it | No name: 0.8% across all contracts. Named: CUAD 48.5%, against 73.1% with the document chosen |
| Long merger agreements retrieve poorly | MAUD Recall@8 28.1%, and 30.4% with the right document given |
| Keyword search only helps questions citing a provision | Others rely on vector search alone (D-002) |
| About 8% of answerable contract questions are refused | Mini set dev split |
| No retrieval-based refusal for German questions | Out-of-scope German questions rely on the LLM |
| Nothing reliable checks that a source supports the answer | A fluent wrong answer on the right topic gets through; the optional per-statement check marks only 29.0% of contradicted claims, so it is off (D-023) |
| Hidden instructions in documents can still work | 1 of 120 BIPIA attacks: a reply in French |
| The input guard doesn't stop prompt injection | It only blocks plain attempts at the model's instructions |
| A chosen document is never refused for weak retrieval | Whether the model declines is unmeasured (D-012) |
| A bare article number takes the law of the best retrieved chunk | "What does Article 12 require?" answers from the GDPR without saying so |
| Following citations only helps one way | When the answer is in a provision citing the asked one, it didn't gain (D-016) |
| The graph step costs 0.73 s a law question | Mostly the CPU reranker over every chunk of up to 12 linked provisions |
| Graph extraction swaps the LLM out | It uses the aux model and only one model fits the GPU; the next answer waits 25-100 s for Qwen3 8B to reload |
| Answer time has a long tail | p95 16.8 s against p50 8.5 s (n=100); long answers take longest |
| The gap analysis over-reports missing clauses | 126 false "missing" on 1,000 CUAD decisions; "missing" for exclusivity no better than guessing; most false alarms on exclusivity, cap on liability and anti-assignment (D-017) |
| A cached answer ignores the conversation so far | A follow-up that repeats or rewords an earlier question gets the cached answer, without the thread's history; rewordings now hit too (D-022) |

Documents uploaded before document names went into embeddings need re-embedding to benefit.

---

## 5. Architecture

```
┌──────────────────────────────────────────────────────────┐
│ React UI: Research, Matters, Graph, Corpus, Audit, Admin │
│ (Vite :5173, or static /app served by the API)           │
└────────────────────────────┬─────────────────────────────┘
                             │ REST + SSE (/api/v1/chat/stream)
┌────────────────────────────▼─────────────────────────────┐
│ FastAPI: auth, chat, matters, workflows, export, audit   │
│ Middleware: CORS, rate limit, request log, sec. headers  │
│ RAG pipeline (services/rag.py), see §6                   │
└──────┬──────────────────────────────┬────────────────────┘
       │                              │
┌──────▼─────────┐            ┌───────▼────────┐
│ Celery worker  │            │ PostgreSQL 15  │
│ ingest, OCR,   │            │ + pgvector,    │
│ gap, chat jobs │            │ FTS, RLS, audit│
└──────┬─────────┘            └────────────────┘
┌──────▼─────────┐     ┌───────────────────────────────┐
│ Redis: broker, │     │ Ollama on the host, GPU only  │
│ cache, limits  │     │ (OpenRouter possible in dev)  │
└────────────────┘     └───────────────────────────────┘
```

| Process | Entry | Responsibility |
|---|---|---|
| api | `uvicorn main:app` | HTTP, sync and streamed chat, enqueue jobs |
| worker | Celery, `backend/src/worker.py`, queues `uploads` and `celery` | Document ingest, corpus ingest, async chat, stuck-document sweep |
| worker-reviews | same image, queue `reviews` | Gap analysis |
| beat | `celery beat` | Starts the stuck-document sweep every 5 minutes |
| db | Postgres + pgvector | Users, matters, chunks and embeddings, audit, graph |
| cache | Redis | Celery broker, answer cache, rate-limit keys |
| ollama | Host process | Generator and aux model |

---

## 6. How a question is answered

```
question
 → guard: plain attempts at the model's instructions, or over 2,000 characters → 400   (security.py)
 → GPU gate: admitted and told its queue position, or 429 past 16 in the system (D-021)  (gpu_gate.py)
 → short-question refusal, then answer cache: exact, else a rewording with the same
   cited provisions at bge-m3 cosine ≥ 0.9531 (D-022); keys carry corpus version and org (query_cache.py)
 → access: documents the user may see; a chosen document limits search to it
 → find a named document: filename rule, else the 3 nearest descriptions (D-015)       (document_routing.py)
 → vector search; keyword search joins only when a provision is cited (D-002)         (vector_store.py)
 → RRF merge, rerank for law search and cited questions (D-004), not for German (D-006)
 → confidence gate, except for a chosen document (D-012)
 → context: five chunks (D-011), marked as data; reply instructions kept out of quotes
 → law questions citing a provision: it by law and article, plus up to 2 linked provisions (D-016)  (law_graph.py)
 → generation on Ollama /api/chat, streamed as a draft (D-009)                        (llm_client.py)
 → relevance check: bge-m3 cosine ≥ 0.55 or six shared content words; else quoted text
 → citation check: a cited article must match a retrieved chunk of the same law       (citation_verifier.py)
 → citation-checked answer replaces the draft; cache; audit log; GPU slot released
```

Each response carries `answer_mode`: `llm`, `extractive` (quoted text) or `refused`. Each stage is a Prometheus
histogram and, when `OTEL_EXPORTER_OTLP_ENDPOINT` is set, an OpenTelemetry span (D-008). Sync, async and streamed chat
share `_prepare` and `_finish` in `rag.py`.

| Stage | File |
|---|---|
| Orchestration | `backend/src/services/rag.py` |
| Hybrid search SQL | `services/vector_store.py` |
| Embeddings / rerank | `services/embeddings.py`, `services/reranker.py` |
| Document routing | `services/document_routing.py` |
| Law chunking | `services/law_chunking.py` (splits between sentences, drops navigation lines) |
| Contract chunking | `services/advanced_chunking.py` |
| Citation check | `services/citation_verifier.py` |
| LLM | `services/llm_client.py`, `services/ollama_client.py` |
| GPU admission and priority | `services/gpu_gate.py` (Redis sorted set shared by API and worker; background lane) |
| Answer cache | `services/query_cache.py` (exact and guarded semantic; corpus version and organisation in keys) |
| Gap analysis | `services/agents/contract_review.py` (checklist review), `services/agents/gap_analysis.py` (report) |
| Citation graph | `services/law_references.py` (parser), `services/law_graph.py` (build, lookup, expansion) |
| Contract graph | `services/graph_extractor.py`, `graph_persistence.py` (off in the air-gap profile) |

**What it does not do:** check that an answer is supported by its sources; formal legal reasoning; graph retrieval over
the law (yet).

---

## 7. Models and memory layout

| Role | Model | Where |
|---|---|---|
| Generator | `qwen3:8b` (D-010), temperature 0.1, thinking off, `num_ctx` 4096 | GPU, 100% |
| Aux (HyDE, decompose, graph extraction) | `qwen2.5:3b` | GPU; off in the air-gap profile |
| Embeddings | `BAAI/bge-m3`, 1024-dim | CPU |
| Reranker | `cross-encoder/ms-marco-MiniLM-L-6-v2` | CPU |
| RAGAS judge (eval only) | `llama3.1:8b` | GPU, only when nothing else runs |

On 6 GB the LLM gets the whole GPU and embedding and reranking run on the CPU (D-001). The LLM must never spill to CPU or
RAM; `make check-llm-gpu` fails if it does. Start Ollama with:

```bash
LLAMA_ARG_CACHE_RAM=0 OLLAMA_MAX_LOADED_MODELS=1 OLLAMA_NUM_PARALLEL=1 ollama serve
```

`OLLAMA_NUM_GPU=99` forces all layers onto the GPU, and `OLLAMA_KEEP_ALIVE=-1m` keeps the model loaded (D-003). Run one
heavy GPU job at a time: evaluations and serving share the same GPU.

---

## 8. Features

| Feature | Code |
|---|---|
| Research chat (sync, async, SSE) | `routers/chat.py`, `services/rag.py` |
| Queue position, overload refusal, background jobs yield to users (D-021) | `services/gpu_gate.py`, `App.jsx` |
| Answer cache for repeats and rewordings (D-022) | `services/query_cache.py` |
| Threads and feedback | `routers/threads.py` |
| Matters, members, documents | `routers/matters.py` |
| Upload: PDF, DOCX, TXT, MD, EML, MSG, OCR | `services/document_parser.py`, `worker.py` |
| Analyse and compare | `routers/matters.py` |
| Gap analysis | `routers/workflows.py`, `services/agents/contract_review.py`, `services/agents/gap_analysis.py` |
| Contract workspace: versions, annotations, DOCX export | `routers/contracts.py` |
| Contract entity graph | `services/graph_*`, `GraphView.jsx` |
| Audit log: hash chain, CSV export, verify | `routers/audit.py`, `services/audit_chain.py` |
| Admin and corpus admin | `routers/admin.py`, `routers/corpus_admin.py` |
| Report export (PDF/DOCX) | `routers/export.py` |
| Branding | `routers/public_config.py`, `BRAND_*` |

---

## 9. Repository layout

```
.github/workflows/   ci, eval, functional-e2e, benchmark-weekly
backend/
  Dockerfile, Dockerfile.gpu, docker-entrypoint.sh
  alembic/versions/  migrations 001–020 plus graph and matters revisions
  requirements-base.txt, -ml.txt, -ci.txt
  src/               main.py, config.py, db.py, worker.py, routers/, services/, middleware/
  tests/             unit and integration tests
frontend/            React 18 + Vite 5; e2e/ holds Playwright tests
eval/
  golden/            project-written regression sets
  legalbench/        LegalBench-RAG harness
  gerdalir/          GerDaLIR reranking harness
  security/          BIPIA, injection, egress capture
  grounding/         ContractNLI check
  nli/               unsupported-claim flags, pre-registered (D-019)
  gap_agent/         CUAD gap-analysis harness
  law_graph/         citation-graph checks
  mcp/               MCP live check
  load/              load test, chat-during-gap-analysis test, semantic-cache pairs and scoring (Phase 12)
  reports/           every saved result, by phase
docs/                DECISIONS.md, compliance templates, architecture SVG
scripts/             setup, ingest, eval and bench scripts
experiments/         earlier fine-tuning work, not part of the product
data/                git-ignored: models, corpora, benchmarks, captures
```

---

## 10. Tech stack

| Area | Technology |
|---|---|
| Language | Python 3.12, JavaScript (React 18, Vite 5), SQL, Bash |
| API | FastAPI, uvicorn, pydantic-settings |
| Database | SQLAlchemy async + asyncpg, Alembic, PostgreSQL 15 + pgvector |
| Queue / cache | Celery, Redis 7 |
| Auth | PyJWT (HS256), passlib/bcrypt, slowapi rate limits |
| Documents | pypdf, python-docx, extract-msg, pdf2image, pytesseract, fpdf2 |
| ML | torch 2.14.1 (CPU wheel; cu130 in `Dockerfile.gpu`), transformers 5.22.2, sentence-transformers 6.2.0, tokenizers 0.23.3 |
| Observability | prometheus-client, OpenTelemetry SDK with OTLP HTTP exporter |
| LLM | Ollama on the host |

torch 2.15 for CUDA ships only for CUDA 13.2, which the current driver (13.1) can't run, so 2.14.1 is used; it is past
every fix version pip-audit lists. The library upgrade gave the same embeddings (cosine 1.0) and reranker scores within
2e-6 (`eval/reports/security_2026-11/ml_upgrade_check.json`).

Published ports listen on `127.0.0.1` only (D-024).

| Image | Role | Host port |
|---|---|---|
| `pgvector/pgvector:pg15` | Postgres | 5433 |
| `redis:7-alpine` | Redis | 6380 |
| API / worker (custom) | FastAPI / Celery | 8002 → 8000 |
| MCP server (`mcp` profile) | MCP SDK, streamable HTTP | 8003 → 8000 |

---

## 11. Database

PostgreSQL 15 with pgvector. Models in `backend/src/db.py`; migrations in `backend/alembic/versions/`. Never edit an old
migration; add a forward one.

| Table | Purpose |
|---|---|
| `organizations`, `users`, `refresh_tokens` | Tenants, accounts, hashed rotating refresh tokens |
| `document_chunks` | Text, JSONB metadata, `vector(1024)`, full-text index |
| `matters`, `matter_members`, `matter_documents` | Workspaces, per-matter roles, uploads with ingest status |
| `document_versions`, `clause_annotations` | Contract workspace |
| `chat_threads`, `chat_messages`, `answer_feedback` | Chat history and ratings |
| `audit_events` | Actions with `prev_hash` / `row_hash` chain |
| `graph_nodes`, `graph_edges` | Contract entity graph (FK to `matter_documents`, so law needs its own tables) |
| `corpus_sources` | Admin-uploaded corpus files |
| `document_descriptions` | One embedded description per document, for finding it by what a question calls it (D-015) |
| `law_provisions`, `law_references` | Provisions of the four statutes and which refers to which, read by rule (D-016) |

Migration 019 removed the enterprise tables; 020 scoped corpus chunks; 021 added `document_descriptions` (one embedded
description per document, written at ingest and deleted with the document, D-015); 022 added `law_provisions` and
`law_references`, the citation graph, rebuilt from the shared statutes by `ingest_law.py` (`--graph-only` rebuilds it alone). 023 added the ingest attempt, claim, lease and queued-at columns to `matter_documents` (§14). Law files use fixed document UUIDs in
`backend/src/ingest_law.py` (`gdpr_en.txt` …110001, `bgb_en.txt` …110002, `bdsg_de.txt` …110003, `eu_ai_act_en.txt`
…110004). **Law chunks indexed: 4,129** (re-chunked in Phase 6, from 4,172).

---

## 12. API

Base `http://localhost:8002`. OpenAPI at `/docs` when `EXPOSE_OPENAPI=true`.

| Area | Endpoints |
|---|---|
| Public | `GET /health`, `GET /api/v1/config/branding` (includes `model_location`: `this_machine`, `own_network` or `cloud`) |
| Metrics | `GET /metrics`: open in development; in production needs `Authorization: Bearer $METRICS_TOKEN`, 404 otherwise |
| MCP | `POST :8003/mcp`, a separate service: read-only tools `search_law`, `get_article`, `check_citation`; bearer token checked against `MCP_TOKEN_SHA256` (D-018) |
| Status | `GET /api/v1/status` (JWT) |
| Auth `/api/v1/auth` | `POST /register` (if `REGISTRATION_OPEN`), `POST /login`, `POST /refresh`, `GET /me` |
| Chat `/api/v1/chat` | `POST /` sync, `POST /async` + `GET /jobs/{id}`, `POST /stream` SSE: first a `queue` event (`ahead`, `wait_s`), then draft tokens, then the citation-checked answer (with `cache_match` when a similar question's answer is reused) |
| Threads | `GET/POST /api/v1/threads`, `GET /threads/{id}/messages`, `POST /api/v1/feedback` |
| Matters `/api/v1/matters` | CRUD, members, documents (upload, bulk, status, delete), graph, analyse, compare |
| Contracts | Workspace, versions, annotations, `export/docx`, under matter documents |
| Workflows | `POST /api/v1/matters/{id}/workflows/gap-analysis`, `GET /api/v1/workflows/gap-analysis/{job_id}` |
| Corpus | `GET /api/v1/corpus/stats`, `POST /corpus/ingest-law` |
| Admin corpus | `/api/v1/admin/corpus`: sources, upload, ingest |
| Audit (org_admin+) | list, export, verify |
| Admin (org_admin+) | run-eval, eval-status, users, roles, org settings, revoke sessions |
| Export | analyse report, compare report, audit |

Every response carries `X-Content-Type-Options: nosniff`, `Cross-Origin-Resource-Policy: same-origin`,
`Referrer-Policy: no-referrer` and `X-Frame-Options: DENY` (`middleware/security_headers.py`, safe for streaming).
Cross-organisation access returns 404, not 403. When more than `GPU_QUEUE_LIMIT` questions are in the system, chat,
stream, analyse and compare answer 429 with `Retry-After` (seconds) and `retry_after` in the body (D-021).

---

## 13. Frontend

`frontend/`, React 18 + Vite 5, no router library (view state in `App.jsx`), API client `src/lib/api.js`, custom CSS.
A queued question shows "N questions ahead of yours, about M s"; a 429 shows "Busy … retrying in N s" and is retried
after `Retry-After` plus up to 2 s of jitter for up to three minutes, never by a second, non-streaming request (D-021).
Components: `StartPage` (public, with the stored sample in `src/sample/sample.json`, and sign-in), `Tour` (first-run
guided path), `ChatView` (streams answers), `SourcePanel`, `MattersView`, `AnalysisResult`, `ContractEditor`,
`GraphView`, `CorpusView`, `AuditView`, `AdminView`, `SystemView`, `HelpView`, `ExportModal`, `Toast`. The top bar and
shared states are in `src/ui/`; colours and type are at the top of `src/styles.css`.

| Mode | Command | URL |
|---|---|---|
| Dev | `make ui-dev` | http://localhost:5173 |
| Built | `make ui-build`, `SERVE_UI_FROM_API=true` | http://localhost:8002/app |

Env: `VITE_API_URL`, `VITE_DEV_EMAIL` / `VITE_DEV_PASSWORD`, `VITE_PORT`, `VITE_DEBUG_API`.

---

## 14. Workers

`backend/src/worker.py`, broker Redis.

| Task | Trigger | Work |
|---|---|---|
| `process_document_task` | Upload | Parse (OCR if sparse) → chunk → embed with document name → optional graph → status |
| `gap_analysis_task` | Gap workflow | Checklist review: per item a search inside the contract and one schema-held model call, 2 calls an item at most (D-017) |
| `chat_task` | Async chat | Same pipeline as sync chat |
| `ingest_corpus_task` | Corpus admin | Ingest an uploaded law source |
| `sweep_documents_task` | beat, every 5 min | Queue stuck documents again, or fail them when out of attempts |

A failed enqueue is logged; for uploaded documents the sweep queues them again after 15 minutes.

**Surviving a crash** (`services/ingest_jobs.py`, migration 023). `process_document_task` is acknowledged only when it
ends. A worker claims a document with one `UPDATE` that stores a random token and a 120 s lease, which a heartbeat
thread renews; a second delivery finds the claim and does nothing. Chunks, graph and the `processed` status commit in
one transaction that matches on the token, so a superseded worker writes nothing. Temporary errors are retried up to
3 times (after 30, 60 and 120 s); an unreadable file fails at once with a reason. A document gets at most 4 runs.
Settings: `INGEST_LEASE_SECONDS`, `INGEST_RETRY_BASE_SECONDS`, `INGEST_PENDING_STALE_SECONDS`,
`INGEST_SWEEP_INTERVAL_SECONDS`, `CELERY_VISIBILITY_TIMEOUT` (4 h; must exceed the longest job). Deploying: run
`alembic upgrade head` (the API does on start) and start `worker-reviews` and `beat` with `worker`.
Document ingest, gap analysis and corpus ingest run in the GPU gate's background lane: before each model call they wait
while a user's question is in the system, up to 300 s a call. `chat_task` counts as a user's question. A finished corpus
ingest bumps the cache's corpus version (D-021, D-022).

---

## 15. Auth and security

- JWT HS256 access tokens (15 min) and hashed refresh tokens (7 days); bcrypt passwords.
- Org roles `member` → `matter_lead` → `org_admin` → `owner`; matter roles `viewer` → `editor` → `owner`;
  confidentiality tiers `internal` / `restricted` / `privileged` (`services/access_control.py`). Row-level security applies to the app's role `juris_app` (migration 024); migrations and the law ingest run as the owner in the `migrate` service. See README, Database roles.
- Dev master user (`DEV_MASTER_ENABLED`) for local eval and E2E only.

`validate_settings()` (`services/config_security.py`) stops a production start when: dev master is on, registration is
open, OpenAPI is exposed, the secret is under 32 characters or a known default, an `OPENROUTER_API_KEY` is set with
`LLM_PROVIDER=ollama`, or the OTLP endpoint is not on the local network.

| Control | Where |
|---|---|
| Input guard (narrow, D-013) | `services/security.py` |
| Document text marked as data | `services/rag.py`, `llm_client.py` |
| Citation check | `services/citation_verifier.py` |
| Rate limits | slowapi + Redis |
| Upload checks | `services/upload_security.py` |
| Security headers | `middleware/security_headers.py` |
| Offline models | HF offline flags, no Hub fallback, remote code off |
| Audit chain | `services/audit_chain.py`; run `GET /api/v1/audit/verify` after upgrades, and keep its `chain_tail` as a `checkpoint` (D-024) |

Erasure: deleting a document or matter removes its uploaded file (it didn't before), and deleting a user anonymises
and disables the account instead of failing on its audit events (`docs/GDPR_ERASURE.md`). Backup and restore:
`docs/DISASTER_RECOVERY.md`.
The MCP server holds only its token's hash, accepts only listed Host headers, has no write tools, and audits every call.
The egress check is `eval/security/egress_capture.sh api|worker`. No pen test has been done. Compliance files in
`docs/compliance/` are templates, not certification.

---

## 16. Configuration

Settings live in `backend/src/config.py`. Templates: `.env.example` (dev) and `.env.airgap.example` (production, local).

| Env var | Default | Air-gap template |
|---|---|---|
| `ENVIRONMENT` | `development` | `production` |
| `LLM_PROVIDER` / `LLM_AUX_PROVIDER` | `openrouter` / `ollama` | `ollama` / `ollama` |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | `http://host.docker.internal:11434` |
| `OLLAMA_MODEL` / `OLLAMA_AUX_MODEL` | `qwen3:8b` / `qwen2.5:0.5b` | `qwen3:8b` / `qwen2.5:3b` |
| `OLLAMA_NUM_GPU` / `OLLAMA_NUM_CTX` / `OLLAMA_KEEP_ALIVE` | unset / 4096 / `-1m` | 99 / 4096 / default |
| `EMBEDDING_DEVICE` / `RERANKER_DEVICE` | `auto` | `cpu` |
| `AIRGAP_LATENCY_PROFILE` | on when provider is ollama | `true` |
| `HYDE_ENABLED`, `ADAPTIVE_HYDE_ENABLED`, `CRAG_RETRY_ENABLED` | false, true, true | all false |
| `GRAPH_EXTRACTION_ENABLED` | true | false |
| `HYBRID_SEARCH_ENABLED`, `CITATION_VERIFY_ENABLED`, `QUERY_CACHE_ENABLED`, `RLS_ENABLED` | true | true |
| `SEMANTIC_CACHE_ENABLED` / `SEMANTIC_CACHE_THRESHOLD` / `SEMANTIC_CACHE_MAX_ENTRIES` | true / 0.9531 / 500 | same; re-choose the threshold if the embedding model changes (D-022) |
| `GPU_GATE_ENABLED` / `GPU_QUEUE_LIMIT` | true / 16 | same (D-021) |
| `GPU_MEAN_ANSWER_SECONDS` / `OLLAMA_NUM_PARALLEL` | 7.0 / 1 | for wait estimates; must match the Ollama server (D-020) |
| `GPU_SLOT_STALE_SECONDS` / `GPU_BACKGROUND_MAX_WAIT_SECONDS` / `GPU_BACKGROUND_POLL_SECONDS` | 600 / 300 / 1 | same |
| `SEMANTIC_CONTEXT_MIN_COSINE` / `RAG_MIN_RERANK_SCORE` | 0.55 / -2.0 | |
| `REGISTRATION_OPEN`, `EXPOSE_OPENAPI`, `DEV_MASTER_ENABLED` | true, true, false | false |
| `AUTH_SECRET_KEY` | placeholder | set 32+ characters |
| `METRICS_TOKEN` | empty | set to expose `/metrics` |
| `MCP_TOKEN_SHA256` / `MCP_USER_EMAIL` | empty | from `scripts/mcp_token.py`; without them the MCP server refuses every request |
| `MCP_ALLOWED_HOSTS` | `localhost:8003,127.0.0.1:8003,mcp:8000` | Host headers the MCP server accepts |
| `TRACING_ENABLED` / `OTEL_EXPORTER_OTLP_ENDPOINT` | false / unset | local collector only |

Fixed in code: `rag_top_k` 20, `rag_rerank_k` 5, `rag_rrf_k` 60, `embedding_dim` 1024, `chat_history_turns` 3.

Under Docker Desktop on WSL, `host.docker.internal` reaches Windows; if Ollama runs inside WSL, set `OLLAMA_BASE_URL`
to the address from `hostname -I` (it can change on reboot).

---

## 17. Data and storage

`data/` is git-ignored.

| Path | Contents |
|---|---|
| `data/models/bge-m3/`, `data/models/reranker/` | Model weights |
| `data/raw/law_corpus/` | The four law texts |
| `data/benchmarks/` | LegalBench-RAG, GerDaLIR, BIPIA, ContractNLI scores, egress captures |
| `data/airgap-bundle/` | Offline deploy bundle |

Docker volumes: `postgres_data`, `uploads_data`, `hf_cache`.

Golden sets in `eval/golden/` (project-written, regression only): `law_qa` 50, `contract_qa` 20, `injection` 15,
`injection_benign` 20, `rbac` 10.

---

## 18. Setup and operations

Needs Docker, Python 3.12, Node 20, and for local generation an NVIDIA GPU with Ollama on the host.

```bash
git clone https://github.com/hamdan-ishfaq/juris-slm.git && cd juris-slm
cp .env.example .env          # set AUTH_SECRET_KEY; .env.airgap.example for local-only
ollama pull qwen3:8b && ollama pull qwen2.5:3b
make models && make download-law
make up && make migrate
make check-llm-gpu            # fails unless the LLM is fully on the GPU
make ingest-law-docker
make ui-dev                   # http://localhost:5173
```

| Target | Action |
|---|---|
| `up`, `down`, `rebuild`, `logs`, `ps` | Compose lifecycle (`up-gpu`, `gpu-build`, `gpu-up`, `verify-gpu` for CUDA) |
| `migrate`, `models`, `verify`, `check-llm-gpu` | Schema, weights, asset check, GPU check |
| `download-law`, `ingest-law`, `ingest-law-docker` | Law corpus |
| `test`, `test-unit`, `test-integration`, `e2e`, `ui-e2e` | Tests |
| `eval-offline`, `eval-logical`, `eval-proxy`, `eval-native`, `eval-latency` | Evaluations |
| `retrieval-gate`, `bench` | Retrieval check on fixtures; LegalBench mini table |
| `eval-ollama-full`, `eval-full-local`, `eval-3x`, `brutal-gate` | Longer runs |
| `airgap-bundle`, `airgap-eval` | Offline packaging |
| `ui-dev`, `ui-dev-stop`, `ui-dev-restart`, `ui-build` | Frontend |
| `regulatory-diff`, `generate-golden`, `fix-upload-perms` | Utilities |

Deploy modes: dev Compose; production with `-f docker-compose.prod.yml`; air-gap bundle; UI served from the API.

---

## 19. Testing

| Suite | Command | Last result |
|---|---|---|
| Unit | `make test-unit` | 268 passed |
| Integration (isolation, RBAC, gap analysis, user erasure; needs the ML packages) | run inside the API image | 7 of 7 |
| API end-to-end | `make e2e` (`CI_SKIP_LLM=1` on CI) | 48 of 48 |
| Browser | `make ui-e2e` (one worker: tests share one GPU) | 18 tests: 17 passed in the full run; the System test then failed on a status poll still in flight at teardown, fixed and passing alone |
| EU regression suite | `make eval-logical` | 107 of 110 |

On the host, the two isolation tests fail only because `sentence_transformers` isn't installed there; run them in the
container. Results are from the main stack on 2026-11-15; the clean-clone run had 250, 48 and 15 (`eval/reports/clean_clone_2026-11/`). Playwright on WSL may need `LD_LIBRARY_PATH` pointing at extracted browser libraries such as `libnspr4`.

---

## 20. Evaluation and benchmarks

Rules followed: tune on dev only; score test once and don't read its failures; pin commit, dataset, model and config;
keep failed runs; bootstrap 95% intervals; use the benchmark's own scoring or state the adaptation.

| Harness | Path |
|---|---|
| LegalBench-RAG (retrieval) | `eval/legalbench/`, `make bench` |
| GerDaLIR (German reranking) | `eval/gerdalir/gerdalir.py` |
| BIPIA (document injection) | `eval/security/bipia_attack.py` |
| Direct injection | `eval/security/injection.py` |
| ContractNLI (answer check) | `eval/grounding/contractnli.py` |
| Egress | `eval/security/egress_capture.sh` |
| RAGAS (secondary, local judge) | `make eval-native` |
| Regression suite | `scripts/run_logical_eval.py` |
| Citation graph (linked provisions) | `eval/law_graph/linked.py` |
| Gap analysis on CUAD | `eval/gap_agent/cuad.py` |
| MCP live check | `eval/mcp/live_check.py` |
| Latency | `scripts/run_latency_bench.py --questions eval/golden/law_qa.jsonl` (each question once; without it, one question repeated) |
| Model latency A-B-B-A | `eval/reports/llm_latency_2026-11/model_ab_2026-11-14/analyse.py` |
| Precision@8 ceiling | `eval/legalbench/round2.py precision-ceiling` |
| BM25 tuning | `eval/legalbench/round2.py bm25-tune` |
| Load and capacity (SSE, 1-12 users) | `eval/load/loadtest.py --levels 1,2,4,8 --per-level 24 --label X [--retry-busy]` |
| Chat during a gap analysis | `eval/load/priority_test.py --label X` |
| Semantic cache pairs | `eval/load/semantic_cache_eval.py` (in the API image), pairs in `eval/load/cache_pairs*.jsonl` |
| Semantic cache, live | `eval/load/cache_live.py` |

The June 2026 files in `eval/reports/` (`ollama_eval_summary_*`, `latency_*`, `brutal_gate_*`) predate the rework and
are kept as history only; their 91.8% and 2.7-minute figures don't describe the current system.

---

## 21. CI

| Workflow | Trigger | Runs |
|---|---|---|
| `ci.yml` | push, PR | Unit tests, functional E2E without the LLM, offline regression ×3, frontend build |
| `eval.yml` | push, PR, Mondays 03:00 UTC | Security and golden tests, retrieval gate on fixtures, production config guard, latency, E2E |
| `functional-e2e.yml` | push, PR | Unit and functional E2E |
| `benchmark-weekly.yml` | Mondays 04:00 UTC | `make bench` on CPU, table as annotations and artifact |

CI has no GPU, so LLM answers aren't tested there; the retrieval gate is the quality check that can fail a PR.

---

## 22. Decisions log

Full entries in `docs/DECISIONS.md` (append-only).

| ID | Decision |
|---|---|
| D-001 | LLM takes the GPU; embedding and reranking on CPU |
| D-002 | Keyword search only joins when a question cites a provision |
| D-003 | Keep the LLM's RAM use small while it runs on the GPU |
| D-004 | Reorder by reranker for law search and cited questions |
| D-005 | Search a document first when the question names it |
| D-006 | No English reranker on German; trust a retrieved citation |
| D-007 | Tighter document routing after it failed at scale |
| D-008 | OpenTelemetry tracing, local collector only |
| D-009 | Stream a draft, then the citation-checked answer |
| D-010 | Qwen3 8B as the generator |
| D-011 | Five chunks of context |
| D-012 | No retrieval-score refusal for a chosen document |
| D-013 | Narrow input guard; injection classifier not deployed |
| D-014 | No NLI gate yet; the current check is a relevance check |
| D-015 | When the filename rule fails, search the 3 documents with the nearest descriptions |
| D-016 | A rule-parsed citation graph over the law corpus, in place of dlg.py |
| D-017 | A fixed-plan checklist review as the gap-analysis agent |
| D-018 | A read-only MCP server as its own service behind one hashed bearer token |
| D-019 | No support flag yet: no option met the pre-registered rule (superseded by D-023) |
| D-020 | Keep one Ollama slot; two were slower at every load |
| D-021 | Keep Ollama's FIFO queue, tell users their place, cap overload, let users go first |
| D-022 | Serve rewordings from the cache only for the same cited provisions |
| D-023 | Ship the support check switched off; it marks, and removes nothing |
| D-024 | One document check, local ports, and an audit chain checked against an outside checkpoint |

---

## 23. Remaining plan

Phases 0 to 12 are complete and the project is closed (2026-11-15). The plan for picking it up again is
[`docs/FUTURE_WORK.md`](docs/FUTURE_WORK.md); start with Phase 11b there, which builds on D-019.

Not planned: fine-tuning the generator, Kubernetes, voice, Neo4j, an LLM-extracted law graph.

---

## 24. Conventions

- Branch from `master`: `feature/`, `fix/`, `chore/`, `docs/`. Each finished phase is merged to `master` with the README
  updated.
- Small commits, imperative subject under 72 characters, body only to explain why.
- Decisions that are costly to reverse go in `docs/DECISIONS.md`; amend, don't rewrite.
- Never edit an old migration. Settings use `SCREAMING_SNAKE_CASE` env names via `validation_alias`.
- Numbers in docs must trace to a saved report. Failed runs are kept.
- Git-ignored: `data/`, `.env`, model files, uploads, tool config.

---

## 25. Day-one checklist

1. Read `README.md`, then this file, then `docs/DECISIONS.md`.
2. Set up as in §18 and confirm `make check-llm-gpu` passes.
3. Log in as dev master and ask one law question; watch the draft turn into the citation-checked answer.
4. Run `make test-unit` and `CI_SKIP_LLM=1 make e2e`.
5. Read `services/rag.py` (`_prepare`, `_finish`) once end to end.
6. Before changing retrieval or prompts, run `make bench` and `make eval-logical` for a before figure.

---

## 26. Claims and figures

Every number the README, the chart or a CV line uses: what it measures, the condition it holds under, the weak spot to say
out loud, and the report it comes from. If a number isn't here, don't quote it.

### Retrieval

| Claim | Figure | Holds under | Say out loud | Source |
|---|---|---|---|---|
| Contract retrieval | 48.5% Recall@8 [46.0, 51.0] | 1,209 CUAD queries no earlier run used, all 714 documents searched, benchmark's own scorer | The queries name their contract; asked without the name it's 0.8%. US contracts, not EU law | `retrieval_round2_2026-11/fresh_score.md` |
| Gain over the simplest strong method | +13.2 points [+10.7, +15.4], paired | Same queries; vector search with document names embedded scores 35.3% | Nearly all of it is D-015 (searching the documents with the nearest descriptions); before D-015 the pipeline was level with this baseline | same |
| Against plain vector search | 1.9× (48.5% vs 24.9%) | Same queries | Plain vector search ignores the name the query gives; quote the +13.2 instead | same |
| BM25 baselines | 9.4% (13.8% with names) | Stemmed, k1 and b tuned on the tune set, scored once | First published untuned at 6.2%; every "against BM25" gain was 3 to 8 points too large | `retrieval_round2_2026-11/bm25_fair.md` |
| With the document chosen in the UI | 73.1% | Same queries, name removed, search limited to that document | Shows retrieval inside a document is fine; finding the document is the hard part | `fresh_no_name.md` |
| Precision@8 | 6.1% | Same queries | The ceiling at these chunk sizes is about 16.5%, so it's a third of what's possible, not near random | `precision_ceiling_fresh.json` |
| ContractNLI and MAUD | 84.0% and 28.1% | Held-out final set, scored a second time | Scored twice, labelled so; MAUD is weak even inside the right document (30.4%) | `retrieval_round2_2026-11/final_score.md` |
| First held-out round | 39.1% [36.6, 41.6], +2.3 [1.2, 3.4] over names | 1,135 queries | Its first attempt failed (44.0% against 46.9%) and is kept | `heldout_2026-11/` |
| Mini set | 60.9% [57.4, 64.2] | 72 documents, test split, third scoring | Not comparable with the 714-document figures | `retrieval_round2_2026-11/mini_test_third.md` |
| German reranking | BM25 alone best, MRR@10 0.345 | GerDaLIR, 300 seeded test queries | The English reranker hurt German (0.141), so German isn't reranked | `retrieval_fix_2026-11/` |

### Answers and speed

| Claim | Figure | Holds under | Say out loud | Source |
|---|---|---|---|---|
| Answer time | p50 8.5 s, p95 16.8 s | 50 different law questions, each asked twice, n=100, Qwen3 8B 100% on an RTX 4050 6 GB | The tail is real: long answers take twice the median | `llm_latency_2026-11/model_ab_2026-11-14/` |
| Model and speed | No measurable difference | Same code and questions, A-B-B-A; Qwen3 minus Mistral +0.5 s per question [−0.6, +1.8] | The earlier "9.1 s / 9.2 s" and "faster after the model switch" came from one question asked ten times; withdrawn | same |
| Why Qwen3 8B | Quotes found word for word 93.3% vs Mistral 76.7%; relevancy 0.84 (best of 5); German replies 8 of 8 vs 5 of 8 | 30 LegalBench questions with the product's context, judged by `llama3.1:8b`; 8 BDSG questions | Small samples (30 and 8); faithfulness differences of a few hundredths are noise | `models/`, D-010 |
| First streamed token | about 0.4 s after retrieval | Model-comparison harness, 30 questions | Measured on the model call, not end to end in the UI | `models/comparison.md` |
| Cache hit | 37 ms | A repeated question | Exact repeats; rewordings with the same cited provisions take about 0.1 s (Capacity and caching below) | `llm_latency_2026-11/cache_hit_latency.json` |
| Cold start | about 4.5 s, from 130 s | First question after a restart, model loaded at startup | One measurement each; separate from answer time | D-003, `llm_latency_2026-11/` |
| Answer checks | Cited articles must appear in the sources; the answer must be on their topic; optionally, statements with no found support are marked (off by default) | English only for the support mark; the UI says what it misses | The relevance check passes 99.1% of contradicted claims; the mark catches 29.0% of them | `grounding_2026-11/contractnli_check.md`, `support_2027-01/`, D-014, D-023 |
| A support flag | Not added; best fast option MiniLM: 10.5% false flags [7.0, 15.5], 45.5% of contradictions caught, 53 ms a claim | 600 held-out ContractNLI pairs, threshold from dev, rule fixed in advance | Missed the 15% bound by 0.5 points, and even then caught under half of contradictions; English only; a negative result, published as one | `nli_flags_2026-11/`, D-019 |

### Capacity and caching

| Claim | Figure | Holds under | Say out loud | Source |
|---|---|---|---|---|
| Capacity | About 8.5 answers a minute saturated, roughly 500 an hour | 24 law questions, the same at every level, 1-12 users, one RTX 4050 6 GB | One GPU, one request at a time; past 2 users more users only wait | `capacity_2026-11/baseline.md` |
| Time to first text, one user | p50 2.4 s, p95 4.0 s | Same, client-timed through the streaming endpoint | The full citation-checked answer is p50 9.1 s on these 24 GDPR questions; the 8.5 s answer-time figure is a different set (all 50 law questions, n=100), not a contradiction | same |
| Queue feedback | Place in the queue told in 0.12 s p50, 0.57 s p95, against 60 s and 98 s | 12 users, same questions | Doesn't make answers faster: p95 99 s against 103 s | `capacity_2026-11/overload_gate_fifo.md` |
| Retry-based gate | Dropped: p95 169 s, or 10 of 24 unanswered with 3 retries | 12 users | Shows why FIFO order was kept | `overload_gate_on*.md` |
| Two Ollama slots | Slower: 4.1 against 7.1 answers a minute for 1 user | Same code and questions | Prompt reading 206 against 1,593 tokens/s; cause not investigated | `p1_current.md`, `p2.md` |
| Semantic cache | 27 of 45 rewordings served, 0 wrong of 103 near misses (upper bound 3.6%) | Fresh hand-written set, tau fixed beforehand | It reuses another question's answer, and the UI labels it so; the first set failed with 1 wrong, a mislabelled pair; pairs were written by the developer, so the real hit rate is unknown. For a demo, label it or set `SEMANTIC_CACHE_ENABLED=false` | `semantic_cache*.json` |
| Cache hit, reworded | 0.10 s against 7.7 s | Live, 7 of 10 hits | Exact repeats take 37 ms | `semantic_cache_live.json` |

### Gap analysis

| Claim | Figure | Holds under | Say out loud | Source |
|---|---|---|---|---|
| Missing-clause accuracy | 83.5% [81.1, 86.1] | 100 CUAD test contracts × 10 clause types, scored once, same model for every method | Against 62.3% for one LLM call, 56.7% for the old rule-based tool and 57.9% for "everything missing" | `gap_agent_2026-11/` |
| False alarms | 126 of 1,000 | Same | Most of its errors; a "missing" means "not found in the best five passages" | same |
| Quotes | 89.5% overlap CUAD's answer | Clauses both found and present | Quotes are checked against the contract text | same |
| Per clause | Exclusivity no better than guessing (69% vs 68%) | `cuad_test_per_clause.json` | Change of control's accuracy matches guessing, but its "missing" is right 92% vs 82% | same |

### Citation graph

| Claim | Figure | Holds under | Say out loud | Source |
|---|---|---|---|---|
| Graph size | 2,766 provisions, 3,620 references | GDPR, BDSG, BGB, AI Act, parsed by rules | 80 references cross laws | `citation_graph_2026-11/` |
| Parser | Precision 95.2% (40/42), recall 90.9% (40/44) | Hand-checked sample of 32 chunks | Small sample | same |
| Linked provision reaches the model | 11 of 15 held-out (from 9); 15 of 20 dev (from 12) | The project's own questions | A gain of 2 questions on sets the project wrote; costs 0.73 s a law question | same |

### Security and operations

| Claim | Figure | Holds under | Say out loud | Source |
|---|---|---|---|---|
| No outbound traffic | 0 packets to public addresses | Packet capture of the API and worker from startup through a question and an upload | Covers those two containers, not Ollama on the host; it shows no attempts, it isn't a firewall | `security_2026-11/`, `clean_clone_2026-11/` |
| Hidden instructions in uploads | 0.8% [0, 2.5] followed, from 19.2% | BIPIA EmailQA, same 120 samples; 0.8% again on 120 fresh | Defences were designed after reading the first sample's failures; 1 of 120 still worked (reply in French) | `security_2026-11/` |
| Direct injection | Input guard catches 0% | `deepset/prompt-injections` test | The guard only blocks plain attempts at the model's instructions; legal lookalikes wrongly blocked 1 of 20, from 11 | same |
| Dependencies | pip-audit 0 known vulnerabilities (153 packages) | After Phase 9 | 129 packages at Phase 6; bandit one reviewed low notice; ZAP passive scan no failures | `mcp_2026-11/`, `security_2026-11/` |
| EU regression suite | 107 of 110 | Project's own cases, after Phase 7 | A regression test, not a quality measure: these questions informed design | `citation_graph_2026-11/final_code/` |
| Tests | 268 unit, 48 end-to-end, 18 browser, 7 integration | Main stack, 2026-11-15 | Counts, not a quality claim | §19 |
| Reproducibility | A fresh clone passed every suite and matched the committed bench table | Commit `f2b5479`, set up only from the README | It found three setup gaps, fixed | `clean_clone_2026-11/` |

### Corrected along the way

Kept so the history can be explained: an untuned BM25 baseline (6.2%, now 9.4%), a scorer that double-counted overlapping
spans, a chunk sweep that searched 17 of 72 documents, a latency gain that came from repeating one question, and the
"88.6% end-to-end" and "2.7 minutes" figures from before the rework. Each is in `docs/BUILD_STORY.md`.
