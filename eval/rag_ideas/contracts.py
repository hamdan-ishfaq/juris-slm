#!/usr/bin/env python3
"""Measure what gap analysis sends the model for each clause type, on CUAD contracts with expert-marked answers.

Chunking (`hierarchical_chunk`), the embedding header (`build_embedding_text`), the reranker scores and the context
(`_format_context`) are the product's. Search inside a chosen document is vector search for these questions (they cite no
provision, so the keyword leg stays out), done here with numpy instead of pgvector.

  contracts.py --set tune --variants base,xref,more,heading,title_only

A clause counts as found when at least half of one of CUAD's marked passages is inside the context.
"""
import argparse
import hashlib
import json
import random
import re

import numpy as np

import env
import sections

TOP_K, KEEP, EXTRA_CHARS, SECTION_CHARS = 20, 5, 2400, 1200
SETS = env.HERE / "contract_sets.json"
VECTORS = env.HOME / "emb"
CUAD = env.HOME / "data" / "cuad" / "x" / "CUADv1.json"


def squash(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def make_sets() -> None:
    """Tune: 20 of the gap-analysis dev contracts. Held out: 60 contracts no earlier gap-analysis set used."""
    used = json.loads((env.ROOT / "eval" / "gap_agent" / "sets.json").read_text())
    used_titles = {title for name in ("dev", "test") for title, _ in used[name]}
    docs = json.loads(CUAD.read_text())["data"]
    sized = {d["title"]: len(d["paragraphs"][0]["context"]) for d in docs if 8_000 <= len(d["paragraphs"][0]["context"]) <= 60_000}
    rng = random.Random(25)
    tune = rng.sample(sorted(t for t, _ in used["dev"] if t in sized), 20)
    heldout = rng.sample(sorted(t for t in sized if t not in used_titles), 60)
    SETS.write_text(json.dumps({"tune": tune, "heldout": heldout}, indent=1) + "\n")


def vectors(texts: list[str]) -> np.ndarray:
    """Embeddings, cached by the text, so a variant that changes only some headers embeds only those."""
    from services.embeddings import embed_texts

    VECTORS.mkdir(parents=True, exist_ok=True)
    paths = [VECTORS / f"{hashlib.sha256(t.encode()).hexdigest()[:32]}.npy" for t in texts]
    missing = [i for i, p in enumerate(paths) if not p.exists()]
    for start in range(0, len(missing), 64):
        batch = missing[start : start + 64]
        # Similar lengths together, so short chunks aren't padded to the longest.
        batch.sort(key=lambda i: len(texts[i]))
        for i, vec in zip(batch, embed_texts([texts[i] for i in batch], batch_size=8)):
            np.save(paths[i], vec)
    return np.stack([np.load(p) for p in paths])


def chunk_contract(title: str, text: str, header: str) -> tuple[list[dict], list[str]]:
    from services.advanced_chunking import hierarchical_chunk
    from services.contextual_retrieval import build_embedding_text

    hits, inputs, cursor = [], [], 0
    for i, item in enumerate(hierarchical_chunk(text)):
        meta = {"kind": "contract", "title": title + ".pdf", "parent_title": item["parent_title"],
                "parent_content": item["parent_content"]}
        if header == "heading":
            found = text.find(item["content"][:60], cursor)
            cursor = max(cursor, found)
            meta["section_title"] = sections.nearest_heading(text, found if found >= 0 else cursor)
        elif header == "title_only":
            meta["parent_title"] = None
        hits.append({"id": i, "content": item["content"], "metadata": meta})
        inputs.append(build_embedding_text(item["content"], meta))
    return hits, inputs


def coverage(blocks: list[str], doc: str, spans: list[str]) -> bool:
    seen = np.zeros(len(doc), dtype=bool)
    for block in blocks:
        needle = squash(block)
        at = doc.find(needle)
        if needle and at >= 0:
            seen[at : at + len(needle)] = True
    for span in spans:
        needle = squash(span)
        at = doc.find(needle)
        if needle and at >= 0 and seen[at : at + len(needle)].mean() >= 0.5:
            return True
    return False


def extra_sections(context: str, text: str) -> list[str]:
    """Sections the context refers to and doesn't already hold, within the extra room."""
    parts = sections.sections(text)
    have, extra, used = squash(context), [], 0
    for number in sections.referenced(context):
        body = parts.get(number, "")[:SECTION_CHARS]
        if body and squash(body) not in have and used + len(body) <= EXTRA_CHARS:
            extra.append(body)
            used += len(body)
    return extra


def more_hits(context: str, ranked: list[dict], room: int) -> list[str]:
    """The control for extra_sections: the same extra room given to the next chunks search found."""
    have, extra, used = squash(context), [], 0
    for hit in ranked[KEEP:]:
        body = hit["metadata"].get("parent_content") or hit["content"]
        if used + len(body) > room:
            body = hit["content"]
        if squash(body) not in have and used + len(body) <= room:
            extra.append(body)
            have += squash(body)
            used += len(body)
    return extra


def run(set_name: str, variants: list[str]) -> None:
    from services.agents.contract_review import COMMERCIAL_CHECKLIST
    from services.rag import _dedupe_hits, _format_context

    if not SETS.exists():
        make_sets()
    titles = json.loads(SETS.read_text())[set_name]
    docs = {d["title"]: d["paragraphs"][0] for d in json.loads(CUAD.read_text())["data"]}
    queries = vectors([f"{item.label}: {item.definition}" for item in COMMERCIAL_CHECKLIST])
    results: dict[str, list[dict]] = {v: [] for v in variants}
    for number, title in enumerate(titles):
        paragraph = docs[title]
        text = re.sub(r"\n{3,}", "\n\n", paragraph["context"].strip())
        doc = squash(text)
        gold = {qa["id"].split("__")[-1]: [a["text"] for a in qa["answers"]] for qa in paragraph["qas"]}
        for header in {"current"} | ({"heading", "title_only"} & set(variants)):
            hits, inputs = chunk_contract(title, text, header)
            matrix = vectors(inputs)
            for item, query in zip(COMMERCIAL_CHECKLIST, queries):
                spans = gold.get(item.label) or []
                if not spans:
                    continue
                order = np.argsort(-(matrix @ query), kind="stable")[:TOP_K]
                ranked = _dedupe_hits([hits[i] for i in order])
                context, sources = _format_context(ranked[:KEEP])
                blocks = [source["content"] for source in sources]
                names = [v for v in variants if (v == header) or (header == "current" and v in ("base", "xref", "more"))]
                for name in names:
                    extra: list[str] = []
                    if name in ("xref", "more"):
                        linked = extra_sections(context, text)
                        # The control gets exactly as much room as the references used on this question.
                        extra = linked if name == "xref" else more_hits(context, ranked, sum(map(len, linked)))
                    results[name].append({
                        "contract": title, "clause": item.key, "found": coverage(blocks + extra, doc, spans),
                        "chars": len(context) + sum(map(len, extra)),
                    })
        print(f"{number + 1}/{len(titles)}", flush=True)
    env.RESULTS.mkdir(exist_ok=True)
    for name, rows in results.items():
        (env.RESULTS / f"contracts_{set_name}_{name}.json").write_text(json.dumps(rows, indent=1) + "\n")
        print(name, sum(r["found"] for r in rows), "/", len(rows), "chars", round(np.mean([r["chars"] for r in rows])))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--set", default="tune", choices=["tune", "heldout"])
    parser.add_argument("--variants", default="base,xref,more")
    args = parser.parse_args()
    run(args.set, args.variants.split(","))
