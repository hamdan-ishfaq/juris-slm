#!/usr/bin/env python3
"""How well does the shipped support check find contradicted statements, and how long does it take? (D-023)

Runs the product's own code (services/support_check.py) on ContractNLI (CC BY 4.0, not committed): each hypothesis
stands in for a statement in an answer. Two settings:

  retrieved  the contract is cut by the product's chunker and the check picks the passages itself, as it does for a
             statement that cites nothing. Harder than the product, which picks among five retrieved chunks.
  gold       the annotated evidence is the passage (contradicted and supported pairs only), to isolate the model.

Two thresholds, both chosen on dev in the retrieved setting:

  contradicted  best F1 for the "contradicted" label; test is scored once with it.
  mark          the product marks a statement when entailment is below it: the highest value that marks at most 10% of
                supported statements. Measured on the train split ("heldout"), which nothing here was tuned on.

  contractnli_support.py --data DIR --model DIR score --split dev
  contractnli_support.py --data DIR --model DIR score --split test
  contractnli_support.py --data DIR --model DIR score --split heldout
  contractnli_support.py --data DIR --model DIR latency
  contractnli_support.py --data DIR --model DIR table

--data holds dev.json, test.json and train.json (https://stanfordnlp.github.io/contract-nli/); --model holds onnx/model.onnx and
onnx/tokenizer.json (python scripts/download_assets.py --models --only support-nli).
"""
from __future__ import annotations

import argparse
import json
import platform
import random
import resource
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "src"))

from config import settings  # noqa: E402
from services import support_check as check  # noqa: E402
from services.advanced_chunking import hierarchical_chunk  # noqa: E402

OUT = ROOT / "eval" / "reports" / "support_2027-01"
SEED = 20270101
CONTRADICTION = "Contradiction"


def load(data: Path, split: str) -> list[dict]:
    raw = json.loads((data / f"{split}.json").read_text())
    rows = []
    for doc in raw["documents"]:
        chunks = [{"content": c["content"], "metadata": {}} for c in hierarchical_chunk(doc["text"])]
        for key, annotation in doc["annotation_sets"][0]["annotations"].items():
            evidence = [doc["text"][slice(*doc["spans"][i])] for i in sorted(annotation["spans"])]
            rows.append({"doc": doc["id"], "statement": raw["labels"][key]["hypothesis"],
                         "label": annotation["choice"], "chunks": chunks, "gold": " ".join(evidence)})
    return rows


def score(args: argparse.Namespace) -> None:
    rows = load(args.data, "train" if args.split == "heldout" else args.split)
    result = {"split": args.split, "labels": [r["label"] for r in rows], "docs": [r["doc"] for r in rows],
              "retrieved": [], "gold": []}
    for n, row in enumerate(rows, 1):
        passages = check.passages_for(row["statement"], row["chunks"])
        pairs = [(w, row["statement"]) for i in passages for w in check._windows(row["chunks"][i]["content"])]
        result["retrieved"].append(check.probabilities(pairs).tolist())
        gold = None
        if row["gold"] and row["label"] != "NotMentioned":
            gold = check.probabilities([(w, row["statement"]) for w in check._windows(row["gold"])]).tolist()
        result["gold"].append(gold)
        if n % 200 == 0:
            print(f"  {n}/{len(rows)}", flush=True)
    args.work.mkdir(parents=True, exist_ok=True)
    (args.work / f"scores_{args.split}.json").write_text(json.dumps(result))


def _predict(scores: list, threshold: float) -> str:
    return check.label(np.asarray(scores), threshold)


def _prf(actual: list[bool], predicted: list[bool]) -> tuple[float, float, float]:
    hit = sum(a and p for a, p in zip(actual, predicted))
    precision = hit / max(sum(predicted), 1)
    recall = hit / max(sum(actual), 1)
    return precision, recall, 2 * precision * recall / max(precision + recall, 1e-9)


def _intervals(actual: list[bool], predicted: list[bool], docs: list, rounds: int = 2000) -> list[list[float]]:
    """95% bootstrap intervals, resampling whole contracts since their statements are not independent."""
    groups: dict = {}
    for i, doc in enumerate(docs):
        groups.setdefault(doc, []).append(i)
    keys, rng, values = list(groups), random.Random(SEED), []
    for _ in range(rounds):
        chosen = [i for key in rng.choices(keys, k=len(keys)) for i in groups[key]]
        values.append(_prf([actual[i] for i in chosen], [predicted[i] for i in chosen]))
    return [[round(float(np.percentile(column, q)), 3) for q in (2.5, 97.5)] for column in zip(*values)]


def _measure(data: dict, setting: str, threshold: float) -> dict:
    keep = [i for i, scores in enumerate(data[setting]) if scores is not None]
    labels = [data["labels"][i] for i in keep]
    predicted = [_predict(data[setting][i], threshold) for i in keep]
    actual = [label == CONTRADICTION for label in labels]
    flagged = [p == check.CONTRADICTED for p in predicted]
    precision, recall, f1 = _prf(actual, flagged)
    intervals = _intervals(actual, flagged, [data["docs"][i] for i in keep])
    marked = {label: sum(p != check.SUPPORTED for p, a in zip(predicted, labels) if a == label) / max(labels.count(label), 1)
              for label in ("Entailment", CONTRADICTION, "NotMentioned") if label in labels}
    return {"n": len(keep), "contradicted_in_data": sum(actual), "flagged_contradicted": sum(flagged),
            "precision": round(precision, 3), "recall": round(recall, 3), "f1": round(f1, 3),
            "precision_ci95": intervals[0], "recall_ci95": intervals[1], "f1_ci95": intervals[2],
            "marked_either_way": {k: round(v, 3) for k, v in marked.items()}}


def _marks(data: dict, threshold: float) -> dict:
    """The share of each class the product would mark."""
    marked = [check.unsupported(np.asarray(s), threshold) for s in data["retrieved"]]
    out = {}
    for label in ("Entailment", CONTRADICTION, "NotMentioned"):
        keep = [i for i, actual in enumerate(data["labels"]) if actual == label]
        rng, docs = random.Random(SEED), {}
        for i in keep:
            docs.setdefault(data["docs"][i], []).append(marked[i])
        keys = list(docs)
        means = [np.mean([m for key in rng.choices(keys, k=len(keys)) for m in docs[key]]) for _ in range(2000)]
        out[label] = {"n": len(keep), "marked": round(float(np.mean([marked[i] for i in keep])), 3),
                      "ci95": [round(float(np.percentile(means, q)), 3) for q in (2.5, 97.5)]}
    return out


def table(args: argparse.Namespace) -> None:
    dev = json.loads((args.work / "scores_dev.json").read_text())
    test = json.loads((args.work / "scores_test.json").read_text())
    actual = [label == CONTRADICTION for label in dev["labels"]]
    thresholds = [t / 100 for t in range(1, 100)]
    f1 = {t: _prf(actual, [_predict(s, t) == check.CONTRADICTED for s in dev["retrieved"]])[2] for t in thresholds}
    threshold = max(thresholds, key=f1.get)
    report = {"benchmark": "ContractNLI (CC BY 4.0)", "model": "MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli (MIT)",
              "threshold": threshold, "threshold_from": "dev, retrieved setting, best F1 for contradicted",
              "dev_retrieved": _measure(dev, "retrieved", threshold),
              "test_retrieved": _measure(test, "retrieved", threshold),
              "test_gold": _measure(test, "gold", threshold)}
    heldout = json.loads((args.work / "scores_heldout.json").read_text())
    best = [max(s[0] for s in scores) for scores, actual in zip(dev["retrieved"], dev["labels"]) if actual == "Entailment"]
    mark = max(t / 100 for t in range(1, 100) if np.mean([e < t / 100 for e in best]) <= 0.10)
    report["mark"] = {"threshold": mark, "threshold_from": "dev, at most 10% of supported statements marked",
                      "dev": _marks(dev, mark), "heldout_train": _marks(heldout, mark)}
    latency = args.work / "latency.json"
    if latency.exists():
        report["latency"] = json.loads(latency.read_text())
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "contractnli_support.json").write_text(json.dumps(report, indent=1) + "\n")
    lines = ["| Set | Statements | Contradicted in data | Flagged | Precision | Recall | F1 |", "|---|---|---|---|---|---|---|"]
    for name in ("dev_retrieved", "test_retrieved", "test_gold"):
        m = report[name]
        cells = " | ".join(f"{m[k]:.1%} [{m[k + '_ci95'][0]:.1%}, {m[k + '_ci95'][1]:.1%}]" for k in ("precision", "recall"))
        lines.append(f"| {name} | {m['n']} | {m['contradicted_in_data']} | {m['flagged_contradicted']} | {cells} | {m['f1']:.3f} |")
    lines += ["", f"Statements the product marks (entailment below {mark}):", "",
              "| Set | Supported marked | Contradicted marked | Not mentioned marked |", "|---|---|---|---|"]
    for name in ("dev", "heldout_train"):
        cells = " | ".join(f"{v['marked']:.1%} [{v['ci95'][0]:.1%}, {v['ci95'][1]:.1%}] (n={v['n']})"
                           for v in report["mark"][name].values())
        lines.append(f"| {name} | {cells} |")
    (OUT / "contractnli_support.md").write_text("\n".join(lines) + "\n")
    print(f"threshold {threshold}")
    print("\n".join(lines))
    for name in ("test_retrieved", "test_gold"):
        print(name, "marked either way:", report[name]["marked_either_way"])


def latency(args: argparse.Namespace) -> None:
    """Seconds check_answer adds to one answer: five retrieved sources, two to six statements."""
    rows = load(args.data, "dev")
    started = time.perf_counter()
    check.probabilities([("warm up", "warm up")])
    result = {"cpu": platform.processor() or platform.machine(), "threads": settings.support_check_threads,
              "load_seconds": round(time.perf_counter() - started, 2), "answers": 100, "settings": {}}
    for line in Path("/proc/cpuinfo").read_text().splitlines():
        if line.startswith("model name"):
            result["cpu"] = line.split(":", 1)[1].strip()
            break
    documents = {row["doc"]: row for row in rows}
    for name, size in (("sources of about 600 characters", 600), ("sources of 2,000 characters", 2000)):
        rng, seconds = random.Random(SEED), []
        for _ in range(result["answers"]):
            doc = rng.choice(list(documents))
            text = " ".join(c["content"] for c in documents[doc]["chunks"])
            sources = [{"chunk_id": str(i), "content": text[i * size : (i + 1) * size]} for i in range(5)]
            sources = [s for s in sources if s["content"]]
            statements = [r["statement"] for r in rows if r["doc"] == doc]
            answer = " ".join(rng.sample(statements, rng.randint(2, 6)))
            started = time.perf_counter()
            _, report = check.check_answer(answer, sources, [])
            seconds.append(time.perf_counter() - started)
            assert report["status"] == "checked", report
        result["settings"][name] = {"p50_seconds": round(float(np.percentile(seconds, 50)), 3),
                                    "p95_seconds": round(float(np.percentile(seconds, 95)), 3)}
    result["peak_rss_mb"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
    args.work.mkdir(parents=True, exist_ok=True)
    (args.work / "latency.json").write_text(json.dumps(result))
    print(json.dumps(result, indent=1))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--work", type=Path, default=ROOT / "data" / "benchmarks" / "support", help="raw scores")
    sub = parser.add_subparsers(dest="command", required=True)
    scoring = sub.add_parser("score")
    scoring.add_argument("--split", choices=("dev", "test", "heldout"), required=True)
    scoring.set_defaults(func=score)
    sub.add_parser("latency").set_defaults(func=latency)
    sub.add_parser("table").set_defaults(func=table)
    args = parser.parse_args()
    settings.support_model_path = args.model
    args.func(args)


if __name__ == "__main__":
    main()
