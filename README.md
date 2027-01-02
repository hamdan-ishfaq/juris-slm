# JurisGuard

[![CI](https://github.com/hamdan-ishfaq/juris-slm/actions/workflows/ci.yml/badge.svg)](https://github.com/hamdan-ishfaq/juris-slm/actions/workflows/ci.yml)

Legal teams often can't send client documents to a cloud AI service. JurisGuard is a self-hosted
research assistant for that case: it answers questions over EU and German law and uploaded contracts,
cites its sources, and runs with no outbound network on a single consumer GPU.

**Status: in development, not in production use.** Results come from public benchmarks and include what
went wrong. The known defects are listed below.

## What it does

- **Research chat** over GDPR, BGB, BDSG and the EU AI Act.
- **Matter workspace**: upload contracts, ask questions about a document, compare documents, export.
- **Gap analysis** of a contract: a checklist review that searches the contract for each clause type, asks the model
  for a verbatim quote, and checks the quote against the text.
- **Access control and audit**: organisations, matters, roles and three confidentiality levels, row-level security, and a
  hash-chained audit log ([what it covers and what it can't show](#access-and-audit)).
- **MCP server** (read-only, law only): assistants such as Claude Code can search the law, read a provision and check
  that cited provisions exist, behind a hashed bearer token, every call audited ([report](eval/reports/mcp_2026-11/README.md)).
  It deliberately can't reach matter documents ([why](#what-does-not-leave-the-machine)).
- **Local**: embeddings, reranking and generation run on your own hardware; a packet capture shows no connection leaves it.

## Access and audit

A member sees a matter only when invited to it, and inside it only the confidentiality levels their role allows:
`internal` for everyone, `restricted` from matter lead, `privileged` for organisation admins and owners. The document
list, the workspace and its exports, analysis, comparison and contract review go through the same check, and the review
worker repeats it when the job runs.

The audit log records questions (as a hash), uploads, analyses, contract reviews, edits, deletions, invitations and role
changes. Each event's hash covers the one before it, and `GET /api/v1/audit/verify` recomputes the chain. **The chain
alone can't show that the newest events were deleted, or that someone with write access to the database recomputed
every hash.** For that, keep the returned `chain_tail` somewhere outside this server and check it later with
`verify?checkpoint=<that value>`. Events after your last checkpoint are not protected this way. Reading a document
(opening the workspace or exporting it) is not logged.

Until 2027-01-02 a member could open a `privileged` document through the workspace, run a contract review on a document of
a matter they were not in, and get a colleague's chat context back from the answer cache; events written at the same
moment made `verify` report tampering (190 of 200 events, with 20 writers at once). Each is fixed and tested
([D-024](docs/DECISIONS.md), [before and after](eval/reports/access_audit_2027-01/)). A log that already forked stays
reported as broken from that point.

## The interface

Before sign-in there is a start page with an invented contract: pick a question, read the stored answer, and jump to the
passage it came from, or pick one the contract doesn't answer and see the app's refusal message. Nothing there calls a
model, and the page says so. After the first sign-in a guided path walks through the real screens (matter, sample
contract, question, source, audit trail); it can be skipped, and restarted from Help. The app shows where the model runs,
read from the server's settings.

![Start page with the sample contract and a highlighted source](docs/images/start-page.png)

![A question about a contract, with the answer beside its sources](docs/images/analysis.png)

![The guided path on a phone](docs/images/guided-path-phone.png)

The two screenshots from inside the app were taken with the models replaced by small stand-ins, so their answer text and
source ranking are not model output.

## How a question is answered

```
question → injection guard → GPU queue (position told at once) → cache, exact or a reworded question citing the
         same provisions → find a named document → split a two-part law question → vector search, plus keyword
         search for citations
         → rerank where it helps → follow a cited provision's references → LLM (Ollama by default, or vLLM; streamed)
         → relevance and citation checks → audit log
```

FastAPI, PostgreSQL with pgvector, Redis, Celery, React, Ollama with Qwen3 8B. bge-m3 embeddings and an ms-marco
cross-encoder reranker. Each stage is timed in Prometheus at `/metrics`, and traces go to an OpenTelemetry collector if one is set.

## Measured results

### Retrieval: LegalBench-RAG

Scored by the [benchmark's](https://github.com/zeroentropy-ai/legalbenchrag) own code, searching all 714 documents, with 95% bootstrap
intervals. Three findings:

1. **Most of the gain comes from putting each document's name into its chunks' embeddings.** On the first held-out set (1,135
   queries), that alone took plain vector search from 16.7% to 36.8% Recall@8. The rest of the pipeline adds 2.3 points
   [1.2, 3.4] on top, query by query, for 39.1% [36.6, 41.6].
2. **Finding the right contract is the hard part.** Asked inside the right document, CUAD recall is 73%; left to find it among
   714, the old pipeline got 35%. Searching the three documents whose descriptions are nearest the question, when filenames
   don't match ([D-015](docs/DECISIONS.md)), closed part of that gap. On 1,209 CUAD queries no earlier run had touched:

   | Method | Recall@8 | Precision@8 |
   |---|---|---|
   | BM25, stemmed and tuned ([re-scored](eval/reports/retrieval_round2_2026-11/bm25_fair.md); 6.2% as first published) | 9.4% [7.8, 10.9] | 1.3% |
   | BM25, with document names indexed | 13.8% [12.1, 15.6] | 1.9% |
   | Plain vector search | 24.9% [22.6, 27.1] | 3.6% |
   | Vector search, with document names embedded | 35.3% [33.1, 37.8] | 5.2% |
   | Pipeline before D-015 | 35.0% [32.7, 37.5] | 5.1% |
   | **JurisGuard pipeline** | **48.5% [46.0, 51.0]** | **6.1%** |

   Query by query, +13.2 points [+10.7, +15.4] over vector search with names embedded, the cheapest way to use the name,
   and +13.5 [+11.2, +15.5] over the pipeline before. The gain comes from document descriptions (D-015), not from the
   rest of the pipeline, which before D-015 was level with vector search with names on these queries.
3. **It depends on the question naming its document, and the benchmark always names it.** With the name removed, the same
   questions find 0.8% across 714 contracts, because "Is there a cap on liability in this contract?" doesn't say which
   contract. Picking the document in the interface instead gives 73.1%. Every LegalBench-RAG query opens with "Consider
   the ... agreement between X and Y", so the benchmark rewards any method that uses the name: names lift BM25 too, from
   9.4% to 13.8%. A user who asks without naming the contract or choosing it won't see 48.5%.

Things to keep in mind:

- **Precision@8 can't get near 100% here.** The benchmark counts the share of retrieved characters inside the gold text.
  Gold spans average 574 characters (median 361), and eight chunks average 3,408 (8 × 426), so even perfect retrieval at
  these chunk sizes scores about 16.5% Precision@8: the mean over queries of gold length ÷ retrieved length, capped at 1,
  which is how the benchmark averages. The ratio of the means gives 16.8%. It is an upper bound, since it assumes no gold
  span crosses a chunk boundary, and it depends on the chunk size chosen, not only on the benchmark. The pipeline's 6.1%
  is about a third of it (`eval/reports/retrieval_round2_2026-11/precision_ceiling_fresh.json`).
- This is US contracts and privacy policies, not EU law. Only CUAD had unused queries left, so ContractNLI and MAUD were
  scored a second time instead: 84.0% and 28.1%, unchanged by D-015. MAUD stays weak even inside the right document.
- On the benchmark's 72-document mini set (test split, scored a third time), the pipeline reaches 60.9% [57.4, 64.2] against
  50.5% for vector search with names. Fewer documents means less to confuse, so it isn't comparable with the 714-document
  figures.
- The first clean score failed, at 44.0% against 46.9% for vector search with names, because routing broke at scale. It was
  fixed on half the held-out documents and scored on the other half. Larger or overlapping chunks didn't help on the same
  amount of text.

[Second round](eval/reports/retrieval_round2_2026-11/README.md), [first held-out round](eval/reports/heldout_2026-11/README.md),
both with every attempt.

### Two questions in one message

With five chunks, reranking a message that asks two things tends to fill the context for neither in full. Law search now
searches each question on its own and takes their results in turn ([D-025](docs/DECISIONS.md)). On the held-out
questions, both provisions reached the model for 15 of 36 two-part messages, from 0, and single questions were unchanged.
The questions were written by the developer and no model was called, so this shows what reaches the model, not how good
the answer is. [Method and results](eval/rag_ideas/README.md), including ideas that didn't help.

### German reranking: GerDaLIR

Reordering the dataset's official top-100 BM25 candidates, on 300 seeded test queries. This measures reranking only, since its 3.1 million
passages are too many to embed here.

| Ordering | MRR@10 | nDCG@20 |
|---|---|---|
| **BM25, no reranker** | **0.345 [0.297, 0.395]** | **0.389** |
| bge-m3 similarity | 0.284 [0.237, 0.327] | 0.341 |
| bge-reranker-v2-m3 | 0.244 [0.204, 0.287] | 0.303 |
| ms-marco | 0.141 [0.109, 0.176] | 0.202 |

So German questions don't use the reranker for ordering. [Report](eval/reports/retrieval_fix_2026-11/README.md).

### Speed and memory

On an RTX 4050 (6 GB) with Qwen3 8B 100% on the GPU, an answer takes p50 8.5 s and p95 16.8 s over 50 different law
questions, each asked twice (n=100). Answers stream: the first token arrives about 0.4 s after retrieval, and the final
answer follows when generation ends, after a citation check and a relevance check (not a check that the sources support
it; the UI says so under each answer). A repeated question comes from the cache in 37 ms.

The model doesn't explain the speed. On the same code and questions, Mistral 7B took p50 7.7 s and p95 16.9 s (n=100);
per question Qwen3 was 0.5 s slower, 95% interval −0.6 to +1.8 s, so no measurable difference
([report](eval/reports/llm_latency_2026-11/model_ab_2026-11-14/README.md)). Qwen3 was chosen for answer quality. Earlier figures of 9.1 s and 9.2 s came from one
question asked ten times and are withdrawn.

Cold start is a separate measure: the LLM stays loaded, so the first question after a restart took about 4.5 s, against
130 s before it was loaded at startup (one measurement each).

**Capacity, measured.** With several users at once, the GPU saturates at about 8.5 answers a minute, roughly 500 an
hour; at 8 users the first token waits p50 41 s. A gate keeps Ollama's first-in, first-out order and tells each user
their place in the queue within 0.6 s (p95 at 12 users, against 98 s of silence before). It refuses only past about
2 minutes of queue, and gap analysis yields to users' questions. Rejecting early and letting clients retry was tried
first and doubled the tail, so it was dropped (D-021). A second Ollama slot on the same GPU was slower at every load
(D-020). A reworded question with the same cited provisions is served from the cache in about 0.1 s: 27 of 45 test
rewordings, with no wrong answer on 103 near misses (D-022). The pairs were written by the developer, and the UI
labels a reused answer with the question it came from; `SEMANTIC_CACHE_ENABLED=false` turns it off. [Capacity report](eval/reports/capacity_2026-11/README.md).

Only one model fits the GPU at a time, so running evaluations while serving users slows both.
[Stage timings and decisions](eval/reports/llm_latency_2026-11/), [memory layout](docs/DECISIONS.md).

### Heavy work off the event loop

Embedding, reranking and PDF parsing called from request code run on a thread pool sized by `ML_EXECUTOR_WORKERS`
(default 4), so `/health` and other requests keep being answered while they run. A test with a slow stubbed embedder
checks that `/health` answers within 100 ms during an embedding. Each model still runs one call at a time, because the
models are not guaranteed thread-safe. A request cancelled while its call is queued never runs it; a call already
running finishes on its thread. The Celery worker is unchanged: it runs its own jobs, not request code.

### Serving with vLLM (optional, not measured)

`LLM_PROVIDER=vllm` sends generation to an OpenAI-compatible server, vLLM, which answers many questions in one batch.
Ollama stays the default. The auxiliary model (HyDE, graph extraction) still runs on Ollama, so Ollama must stay installed.

- Start the server with `docker compose --profile vllm up -d vllm`. Then set `LLM_PROVIDER=vllm` in `.env`. The default
  `VLLM_BASE_URL` is `http://vllm:8000/v1`, which is the compose service; the server publishes no host port.
- It needs an NVIDIA GPU and the container toolkit. On a 6 GB card, `VLLM_MODEL` must be a 4-bit checkpoint; a 16-bit 8B
  model does not fit. Streaming works through the same endpoint as Ollama.
- The queue is separate from Ollama's: `VLLM_QUEUE_LIMIT` (default 32) and `VLLM_MAX_CONCURRENCY` (default 16, the
  server's `--max-num-seqs`). These defaults are not measured. The same queue, 429 and Retry-After rules apply.
- A host counts as local when it is `localhost`, a compose service name with no dots, or a private IP address. Any other
  host counts as cloud: the API refuses to start, and the client refuses to call it, unless `CLOUD_LLM_OPT_IN=true`.

**No throughput numbers yet.** No NVIDIA GPU was available when this was written, so the vLLM server has not been run
here and nothing has been measured with it. The tests use a small mock server: they check streaming, errors, timeouts and
the opt-in rule, not speed. To measure it on your GPU, with the stack running and `LLM_PROVIDER=vllm`:

```bash
python eval/load/loadtest.py --levels 1,4,8,12 --per-level 24 --label vllm-rtx4050 --retry-busy --note "vLLM, VLLM_MODEL=<your checkpoint>"
python eval/load/loadtest.py --summarise eval/reports/capacity_2026-11/vllm-rtx4050.json
```

The results go to `eval/reports/capacity_2026-11/vllm-rtx4050.json` and `.md`. Compare the 12-user row with the Ollama
run in `eval/reports/capacity_2026-11/baseline.json`, under the same load.

### Choosing the model

Five models that fit fully on 6 GB, on the same 30 public LegalBench questions with the product's context, judged by a different model:

| Model | Answer p50 / p95 | Faithfulness | Relevancy | Quote found in text | German replies |
|---|---|---|---|---|---|
| **Qwen3 8B (used)** | 4.0 / 7.9 s | 0.82 | **0.84** | **93%** | **8 of 8** |
| Mistral 7B (before) | 4.9 / 7.9 s | 0.81 | 0.81 | 77% | 5 of 8 |
| Qwen3.5 4B | 4.4 / 7.2 s | 0.85 | 0.69 | 93% | 8 of 8 |
| Phi-4-mini | 2.1 / 3.2 s | 0.77 | 0.64 | 90% | 7 of 8 |
| Gemma 3 4B | 2.1 / 4.5 s | 0.78 | 0.64 | 73% | 4 of 8 |

30 questions and a small judge make faithfulness differences of a few hundredths noise. [Decision and method](docs/DECISIONS.md).

### Regression suite

The project's own 110-case EU suite passes 107 of 110 on the current code; recent runs ranged from 106 to 108, because the model's
wording varies between runs (one question cited its article in 1 of 3 tries). It mostly checks for expected phrases, and these questions informed some design
choices, so it is a regression test and not a measure of quality. A RAGAS run on 23 public answers, from before these fixes, gave faithfulness
0.56 and answer relevancy 0.81, judged by a small local model.

### Gap analysis: CUAD

Which of 10 clause types (governing law, anti-assignment, liability cap, audit rights and others) each contract has, on 100
CUAD test contracts scored once, 1,000 decisions:

| Method | Accuracy | Clauses wrongly reported missing |
|---|---|---|
| **Checklist review** | **83.5% [81.1, 86.1]** | **126** |
| One call over the contract's opening | 62.3% [57.8, 66.9] | 368 |
| The rule-based tool it replaced | 56.7% [52.9, 60.6] | 347 |
| Reporting every clause missing | 57.9% | 421 |

Its quote overlapped CUAD's annotated answer 89.5% of the time. It errs towards "missing", and on exclusivity and change of
control it does no better than calling the clause missing ([D-017](docs/DECISIONS.md),
[report](eval/reports/gap_agent_2026-11/README.md)).

### Following citations between provisions

A graph of which provision refers to which, read by rule from the four statutes: 2,766 provisions and 3,620 references, with
the parser at 95.2% precision and 90.9% recall on a hand-checked sample. When a question cites a provision, the pipeline
finds it by law and article and adds up to two provisions it cites or is cited by, with the path shown in the sources
("GDPR Art. 30 → GDPR Art. 9"). On the project's own questions whose answer is in a linked provision, the right provision
reached the model in 11 of 15 held-out questions, from 9, and no question lost it. It costs about 0.7 s a law question on
the CPU. The sets are small and the project wrote them, so this shows it helps a few questions, not a rate
([D-016](docs/DECISIONS.md), [report](eval/reports/citation_graph_2026-11/README.md)).

### Security and grounding

| Check | Result |
|---|---|
| Attacks hidden in uploaded documents (BIPIA EmailQA, 6 rule-judged attack types, 120 fresh samples) | 0.8% followed [0, 2.5], from 19.2% |
| Direct injection caught by the input guard (`deepset/prompt-injections` test) | 0%; it now blocks 1 of 20 legal lookalike questions, from 11 |
| Does the answer check tell supported from contradicted claims? (ContractNLI test) | No: it passes 99.1% of contradicted claims |
| Connections to public addresses while starting, answering and ingesting | 0, by packet capture of the API and the worker |
| Known vulnerabilities in installed Python packages (pip-audit) | 0 of 129, after upgrading torch and transformers |
| bandit / OWASP ZAP passive API scan | one reviewed low notice / no failures |

The defence against hidden instructions is in how document text reaches the model, not in the input guard. An experimental
check, off by default, uses a small NLI model on the CPU to mark statements without support in the cited passage. On
ContractNLI it marked 29.0% of contradicted and 7.6% of supported statements, below the 30% bar set beforehand; it skips
German ([D-023](docs/DECISIONS.md), [report](eval/reports/support_2027-01/README.md)). `SUPPORT_CHECK_ENABLED=true` switches it on;
`python scripts/download_assets.py --models --only support-nli` downloads the model (MIT, about 445 MB). [Security report](eval/reports/security_2026-11/README.md).

## What broke and what I changed

The project began as a feature-heavy prototype whose results came from tests written for it. Checked against the code, its
keyword search was silently empty, its "agent" made no model calls, and its headline score counted a right answer anywhere
in the sources. [`docs/BUILD_STORY.md`](docs/BUILD_STORY.md) goes through what was found, what changed and what each change
measured, including the attempts that failed. [`docs/DESIGN.md`](docs/DESIGN.md) has the request path with measured stage
times, the failure modes that were tested and what breaks at ten times the load.

## Known defects

| Defect | Effect |
|---|---|
| Finding the document depends on the question naming it | Without a name, questions across all contracts find 0.8%; with a name, CUAD reaches 48.5% against 73.1% when the document is chosen |
| Long merger agreements retrieve poorly | MAUD Recall@8 is 28.1%, and 30.4% even with the right document given: the loss is finding the section, not the document |
| Keyword search only helps questions citing a provision | Other questions rely on vector search alone. See [D-002](docs/DECISIONS.md) |
| About 8% of answerable contract questions are refused | Measured on the mini set's dev split |
| No retrieval-based refusal for German questions | Out-of-scope German questions rely on the LLM's own answer |
| Nothing reliable checks that a source supports the answer | The relevance check passes 99.1% of ContractNLI claims the contract contradicts, so a fluent wrong answer can get through. An optional per-statement check marks only 29.0% of them, so it is off by default. It skips German ([D-023](docs/DECISIONS.md)); next steps in [future work](docs/FUTURE_WORK.md) |
| Hidden instructions in documents can still work | 1 of 120 BIPIA attacks was followed: it asked for the reply in French and got it |
| The input guard doesn't stop prompt injection | It catches 0% of public test attacks; it only blocks plain attempts at the model's instructions |
| A question about a chosen document is never refused for weak retrieval | Whether the model declines when the document doesn't answer is unmeasured ([D-012](docs/DECISIONS.md)) |
| Half of a two-part law question may be unanswerable | The message now usually passes the refusal check on the other half (refused 5 of 24, from 18), so the model must say what it can't answer; whether it does is unmeasured (D-025) |
| A bare article number takes the law of the best retrieved chunk | "What does Article 12 require?" now answers from the GDPR, without saying so; a question meant for the AI Act would get the GDPR |
| The gap analysis over-reports missing clauses | 126 of its 1,000 CUAD test decisions called a present clause missing; a "missing" for exclusivity is no better than guessing, and anti-assignment and cap on liability have about 20 false alarms each ([per clause](eval/reports/gap_agent_2026-11/README.md)) |
| Graph extraction swaps the LLM out | It uses the smaller aux model, and only one model fits the GPU, so the next answer waits 25-100 s for Qwen3 8B to reload |
| A cached answer ignores the conversation so far | A follow-up that repeats or rewords an earlier question gets the cached answer, without the thread's history (D-022) |
| Following citations only helps one way | Gains came from provisions the cited one refers to; when the answer is in a provision citing the asked one, it didn't gain |

Documents uploaded before document names went into embeddings, or before document descriptions (D-015), need re-ingesting to gain from them.

## Quickstart

Needs Docker, and optionally an NVIDIA GPU. [Ollama](https://ollama.com) runs on the host.

```bash
git clone https://github.com/hamdan-ishfaq/juris-slm.git
cd juris-slm
cp .env.example .env          # set AUTH_SECRET_KEY (32+ characters) and APP_DB_PASSWORD
python3.12 -m venv .venv && .venv/bin/pip install -r backend/requirements-ci.txt   # host tools; or: uv venv -p 3.12 .venv

ollama pull qwen3:8b
ollama pull llama3.1:8b       # only for make eval-native, as the judge
ollama pull qwen2.5:3b

make models && make download-law
make up
make check-llm-gpu            # fails unless the LLM is fully on the GPU
make ingest-law-docker
make ui-dev                   # http://localhost:5173
make mcp-up                   # optional read-only MCP server on :8003, see eval/reports/mcp_2026-11
```

For local use with no cloud LLM, start from `.env.airgap.example`. Under Docker Desktop on WSL,
`host.docker.internal` reaches Windows rather than your distro, so if Ollama runs inside WSL, set
`OLLAMA_BASE_URL` to the address from `hostname -I`. That address can change on reboot.

On a 6 GB GPU the LLM takes the whole GPU, and embedding and reranking run on the CPU
([why](docs/DECISIONS.md)). Start Ollama like this, so a second model can't share the GPU and the LLM
doesn't build up a cache in RAM. Allow about 7 GB of RAM for the API and the two workers
(uploads, and contract reviews, which loads its own models at the first review).

```bash
LLAMA_ARG_CACHE_RAM=0 OLLAMA_MAX_LOADED_MODELS=1 OLLAMA_NUM_PARALLEL=1 ollama serve
```

| Port | Service |
|---|---|
| 8002 | API (`/docs` for OpenAPI) |
| 5173 | UI, dev server |
| 8003 | Read-only MCP server (`make mcp-up`) |
| 5433 | Postgres |
| 6380 | Redis |
| 11434 | Ollama, on the host |

### Database roles

PostgreSQL keeps organisations apart with row-level security. That only works because the app doesn't log in as the
owner of the tables:

| Role | Used by | Rights |
|---|---|---|
| `juris` (owner) | the `migrate` service, the law ingest, benchmarks | everything; the policies don't apply to it |
| `juris_app` | API, workers, beat, MCP server | only what the code does; no superuser, no `BYPASSRLS` |

- Every table with organisation data has a policy on `app.org_id`, which the app sets for each transaction. With no
  value set, no organisation's rows are returned. The shared law is readable by all and writable only by the owner.
- Login, signup and jobs have to find an organisation before they can set it. They call `SECURITY DEFINER` functions
  that return an organisation id and nothing else. There is no bypass setting.
- The API refuses to start if `DATABASE_URL` logs in as a role that skips the policies. `RLS_ENABLED=false` turns
  off only this check, for local development with the owner role.
- What this protects against: a query that forgets or gets wrong its organisation filter. It doesn't protect against
  someone who can run any SQL as `juris_app`, who could set `app.org_id` to another organisation.
- Keyword search is slower under the policies, because PostgreSQL can't use the full-text index ahead of them. On
  50,000 synthetic chunks, an organisation holding half of them went from 3 ms to 43 ms. Vector search kept the same
  recall and about the same latency.

#### Upgrading an existing install

An existing database volume has no `juris_app` role. Migration 024 creates it, and the `migrate` service sets its
password from `APP_DB_PASSWORD` each time it runs, so changing the value and running it again rotates the password.

```bash
docker compose exec -T db pg_dump -U juris -Fc juris_db > before_024.dump   # back up first
echo "APP_DB_PASSWORD=$(openssl rand -hex 24)" >> .env                      # letters and digits only: it goes into a URL
docker compose stop api worker worker-reviews beat
docker compose build api worker
docker compose run --rm migrate
docker compose up -d
```

Add `-f docker-compose.offline.yml` or the other override files you use to each command. Rows from before
organisations existed are moved to the default organisation. Without Compose, run `alembic upgrade head` with the
owner's `DATABASE_URL` and `APP_DB_PASSWORD` set, then point the app's `DATABASE_URL` at `juris_app`. The API image no
longer runs migrations when it starts.

### Offline

The default is offline. `LLM_PROVIDER` is `ollama`, so questions and documents stay on your machine.

- **Cloud LLM is opt-in.** `LLM_PROVIDER=openrouter` only starts if `CLOUD_LLM_OPT_IN=true` is also set. So does a
  `vllm` server whose host is not local or on the private network (see "Serving with vLLM"). Otherwise
  the API refuses to start. With the opt-in, the API logs a `CLOUD LLM ENABLED` warning at startup. The worker
  does not print that warning yet.
- **Fonts ship with the app.** Inter and Geist Mono come from the `@fontsource` packages. The UI loads nothing from
  Google or any other font host, and a browser test checks that the start page requests nothing from another host.
- **No model downloads at runtime.** Models load from `data/models`. Compose sets `HF_HUB_OFFLINE=1` and
  `TRANSFORMERS_OFFLINE=1` for the API, worker and MCP server.
- **No telemetry or analytics.** Traces are exported only when `OTEL_EXPORTER_OTLP_ENDPOINT` is set, and in
  production that must be a local host. There is no Langfuse or similar service.

To block outgoing network access at the container level, use the offline override. Every service except the
reverse proxy goes on an internal Docker network with no route to the internet. Ollama stays reachable by the API.

```bash
# Pull the models first, while online: ollama_data must already hold them.
docker compose -f docker-compose.yml -f docker-compose.offline.yml --profile ollama up -d --build
# The only entry point is http://localhost:8080
```

`scripts/verify_offline.py` checks this. It runs the static checks with no Docker needed, and the container checks
when a daemon is running. From inside the API and worker containers, it tries to reach several public addresses and
resolve public names, and each attempt must fail. It also checks that Ollama answers, and that a question gets an
answer when `JURIS_PROOF_EMAIL` and `JURIS_PROOF_PASSWORD` are set.

What is **not** blocked:
- Host commands you run yourself, such as `make models` and `make download-law`.
- Image builds, which download Python and system packages when they run.
- The base `docker-compose.yml`, which has no network restrictions. Use the override for an offline deployment.

CI runs this on every push: on 2027-01-01 all 28 attempts to leave from the API, both workers and the scheduler failed,
and the API reached Ollama. CI has no language model, so **no question is answered in that run**; to check that too, run
the script on a machine that has the models, with `JURIS_PROOF_EMAIL` and `JURIS_PROOF_PASSWORD` set.

### What does not leave the machine

- The MCP server offers no search over matter documents. An MCP client such as a coding assistant or chat app may send
  whatever a tool returns to a cloud model, and the server can't tell. Only the public statutes, and any law sources your
  organisation uploaded, are served.
- JurisGuard is not connected to the author's support-inbox project (NEXUS) or any other shared inbox, for the same
  reason. This is a design choice.

### Who can reach the services

The base compose file publishes Postgres, Redis, the API, the MCP server and Ollama on `127.0.0.1` only. Before
2027-01-02 they listened on every interface, with the database's owner password written in the file. To serve other
machines, use the offline override: its reverse proxy on port 8080 is then the only way in, and it listens on all
interfaces without TLS, so put TLS in front of it.

## Tests and benchmarks

```bash
make test-unit       # unit tests, no stack needed
make e2e             # API functional tests against a running stack
make eval-offline    # RBAC and injection regression checks
make eval-logical    # EU regression suite, needs a running stack and Ollama
make retrieval-gate  # retrieval check on committed fixtures, runs on every PR
make bench           # reproduces the LegalBench mini table, needs the GPU free or BENCH_GPU=0
make eval-native     # RAGAS on public dev queries, after make bench
```

The LegalBench harness and held-out evaluation are in [`eval/legalbench/`](eval/legalbench/README.md), and the GerDaLIR harness is in
[`eval/gerdalir/`](eval/gerdalir/gerdalir.py). Design decisions are in [`docs/DECISIONS.md`](docs/DECISIONS.md).

A fresh clone set up only from this README passed all of the above, Playwright and the MCP check, and reproduced the
bench table: [`eval/reports/clean_clone_2026-11/`](eval/reports/clean_clone_2026-11/README.md).

## Layout

```
backend/src/    API, RAG pipeline, workers
backend/alembic/  database migrations
frontend/src/   React UI
eval/           golden sets, benchmark harness, reports
scripts/        setup, ingest and eval scripts
experiments/    earlier fine-tuning work, not part of the product
```

[`COMPLETE_PROJECT_HANDOFF.md`](COMPLETE_PROJECT_HANDOFF.md) has the project status, API, schema and
configuration reference. [`docs/FUTURE_WORK.md`](docs/FUTURE_WORK.md) is the plan for what could come next, starting with
checking that answers are supported by their sources.
