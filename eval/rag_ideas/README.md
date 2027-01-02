# Retrieval ideas: which ones help

Measurements of retrieval ideas against the pipeline as it stood at commit `486f9cd`. Results are in
[results.md](results.md); the decision is D-025. No language model is called, so these show what reaches the model,
not what it then answers.

## Law questions

`law.py` runs the product's `_prepare` (search, rerank, confidence gate, citation graph, context) over the four statutes
in PostgreSQL with pgvector. `make_questions.py` holds the questions: 60 with the provision that answers each, 40 legal
questions the corpus can't answer, 20 non-legal ones, 60 two-part questions paired from the 60, and 40 half-answerable messages (one question the corpus
answers, one it can't), added after the first run showed that splitting lets such messages through. **The developer wrote
and labelled them**, before running any, so they compare variants and aren't a benchmark. None cites an article number.
The split rule for two-part questions was adjusted on the tuning split only (40%).

## Contract clauses

`contracts.py` takes the ten clause questions of gap analysis on CUAD contracts (expert-marked passages, CC BY 4.0) and
checks whether at least half of a marked passage is in the context the model would get. Tuning: 20 of the gap-analysis
dev contracts. Held out: 60 contracts of 8,000 to 60,000 characters that no gap-analysis set used, sampled with a fixed
seed (`contract_sets.json`). Only clauses the contract has are scored, so this is recall, not the gap report's accuracy.

## Run it

```bash
pip install -r backend/requirements-ci.txt -r backend/requirements-ml.txt
python scripts/download_assets.py --models --only bge-m3      # or put the models under $JG_RAG_HOME/models
# law corpus: data/raw/law_corpus (make download-law); CUAD_v1.json: $JG_RAG_HOME/data/cuad/x/
cd eval/rag_ideas
export DATABASE_URL=postgresql+asyncpg://...   # an empty database with pgvector 0.8 or later, used for nothing else
python law.py build
python law.py run --split tune    --variants off,retry,split,multi_query
python law.py run --split heldout --variants off,retry,split,multi_query
python contracts.py --set tune    --variants base,xref,more,heading,title_only
python contracts.py --set heldout --variants base,xref,more    # the header variants lost on tuning, so not run here
python report.py
```
