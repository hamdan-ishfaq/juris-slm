#!/usr/bin/env python3
"""Write results.md from results/: each variant beside its baseline, with paired bootstrap intervals."""
import json
import random
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAW = [("off", "No retry, no split"), ("retry", "Retry only (default before)"), ("multi_query", "Sentence split, merged (existing option)"), ("split", "Split, take in turn")]
CONTRACT = [("base", "Product"), ("xref", "+ referenced sections"), ("more", "+ next search hits (control)"), ("heading", "Nearest heading in the header"), ("title_only", "No section line in the header")]


def load(name):
    path = HERE / "results" / f"{name}.json"
    return json.loads(path.read_text()) if path.exists() else None


def interval(pairs, rounds=5000):
    """Paired difference in percentage points with a 95% bootstrap interval, resampling clusters of (a, b) pairs."""
    rng = random.Random(0)
    clusters = list(pairs.values())
    totals = [(sum(b - a for a, b in c), len(c)) for c in clusters]
    point = 100 * sum(t for t, _ in totals) / sum(n for _, n in totals)
    draws = []
    for _ in range(rounds):
        sample = rng.choices(totals, k=len(totals))
        draws.append(100 * sum(t for t, _ in sample) / sum(n for _, n in sample))
    draws.sort()
    return f"{point:+.1f} ({draws[int(0.025 * rounds)]:+.1f} to {draws[int(0.975 * rounds)]:+.1f})"


def count(rows, test):
    hit = sum(test(r) for r in rows)
    return f"{hit}/{len(rows)}"


MEASURES = [
    ("Single questions: answering provision reached the model", "answerable", lambda r: r["found"] == r["gold"]),
    ("Single questions: wrongly refused", "answerable", lambda r: r["refused"]),
    ("Two-part questions: both provisions reached the model", "multipart", lambda r: r["found"] == r["gold"]),
    ("Two-part questions: provisions reached (of 2 each)", "multipart", None),
    ("Legal questions the corpus can't answer: refused", "near", lambda r: r["refused"]),
    ("Non-legal questions: refused", "far", lambda r: r["refused"]),
    ("Half-answerable messages: whole message refused", "half", lambda r: r["refused"]),
    ("Half-answerable messages: answering provision reached the model", "half", lambda r: r["found"] == r["gold"]),
]


def law_table(split):
    runs = {name: load(f"law_{split}_{name}") for name, _ in LAW}
    names = [(n, label) for n, label in LAW if runs[n]]
    lines = [f"| Measure | {' | '.join(label for _, label in names)} |", f"|---|{'---|' * len(names)}"]
    for title, kind, test in MEASURES:
        cells = []
        for name, _ in names:
            rows = [r for r in runs[name] if r["kind"] == kind]
            if test is None:
                cells.append(f"{sum(r['found'] for r in rows)}/{sum(r['gold'] for r in rows)}")
            else:
                cells.append(count(rows, test))
        lines.append(f"| {title} | {' | '.join(cells)} |")
    for name, label in names:
        seconds = sorted(r["seconds"] for r in runs[name])
        lines.append(f"\n{label}: median {seconds[len(seconds) // 2]:.2f} s, slowest 5% from {seconds[int(0.95 * len(seconds))]:.2f} s.")
    base = {r["id"]: r for r in runs["off"]}
    lines.append("\nPaired differences, percentage points (95% bootstrap interval):\n")
    for name, against, title, kind, test in (
        ("retry", "off", "retry against no retry, refusals of unanswerable legal questions", "near", lambda r: r["refused"]),
        ("retry", "off", "retry against no retry, single questions answered", "answerable", lambda r: r["found"] == r["gold"]),
        ("split", "off", "split against no split, both provisions reached", "multipart", lambda r: r["found"] == r["gold"]),
        ("split", "off", "split against no split, single questions answered", "answerable", lambda r: r["found"] == r["gold"]),
        ("multi_query", "off", "sentence split against none, both provisions reached", "multipart", lambda r: r["found"] == r["gold"]),
    ):
        if runs[name]:
            base = {r["id"]: r for r in runs[against]}
            pairs = {r["id"]: [(test(base[r["id"]]), test(r))] for r in runs[name] if r["kind"] == kind}
            lines.append(f"- {title}: {interval(pairs)}")
    return "\n".join(lines)


def contract_table(split):
    runs = {name: load(f"contracts_{split}_{name}") for name, _ in CONTRACT}
    lines = ["| Variant | Clause's marked passage reached the model | Mean context, characters | Paired difference from product | Gained / lost |",
             "|---|---|---|---|---|"]
    base = {(r["contract"], r["clause"]): r["found"] for r in runs["base"]}
    for name, label in CONTRACT:
        rows = runs[name]
        if not rows:
            continue
        pairs = defaultdict(list)
        for r in rows:
            pairs[r["contract"]].append((base[r["contract"], r["clause"]], r["found"]))
        gained = sum(b > a for c in pairs.values() for a, b in c)
        lost = sum(a > b for c in pairs.values() for a, b in c)
        share = 100 * sum(r["found"] for r in rows) / len(rows)
        lines.append(f"| {label} | {count(rows, lambda r: r['found'])} ({share:.1f}%) | {sum(r['chars'] for r in rows) / len(rows):,.0f} | "
                     f"{'-' if name == 'base' else interval(pairs)} | {'-' if name == 'base' else f'{gained} / {lost}'} |")
    if runs["xref"] and runs["more"]:
        control = {(r["contract"], r["clause"]): r["found"] for r in runs["more"]}
        pairs = defaultdict(list)
        for r in runs["xref"]:
            pairs[r["contract"]].append((control[r["contract"], r["clause"]], r["found"]))
        lines.append(f"\nReferenced sections against the control, same room: {interval(pairs)}. Intervals resample whole contracts.")
    return "\n".join(lines)


if __name__ == "__main__":
    out = ["# Retrieval ideas, measured", "", "Made by `report.py` from `results/`. Method and data: `README.md`."]
    for split, title in (("heldout", "Held out"), ("tune", "Tuning split (used to choose; not a test result)")):
        if load(f"law_{split}_off"):
            out += ["", f"## Law questions: {title}", "", law_table(split)]
        if load(f"contracts_{split}_base"):
            out += ["", f"## Contract clauses (CUAD): {title}", "", contract_table(split)]
    (HERE / "results.md").write_text("\n".join(out) + "\n")
    print("\n".join(out))
