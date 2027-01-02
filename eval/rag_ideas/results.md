# Retrieval ideas, measured

Made by `report.py` from `results/`. Method and data: `README.md`.

## Law questions: Held out

| Measure | No retry, no split | Retry only (default before) | Sentence split, merged (existing option) | Split, take in turn |
|---|---|---|---|---|
| Single questions: answering provision reached the model | 23/36 | 23/36 | 23/36 | 23/36 |
| Single questions: wrongly refused | 7/36 | 6/36 | 7/36 | 7/36 |
| Two-part questions: both provisions reached the model | 0/36 | 0/36 | 0/36 | 15/36 |
| Two-part questions: provisions reached (of 2 each) | 17/72 | 17/72 | 19/72 | 47/72 |
| Legal questions the corpus can't answer: refused | 20/24 | 20/24 | 20/24 | 20/24 |
| Non-legal questions: refused | 12/12 | 12/12 | 12/12 | 12/12 |
| Half-answerable messages: whole message refused | 18/24 | 17/24 | 18/24 | 5/24 |
| Half-answerable messages: answering provision reached the model | 4/24 | 5/24 | 4/24 | 12/24 |

No retry, no split: median 0.67 s, slowest 5% from 1.05 s.

Retry only (default before): median 1.06 s, slowest 5% from 1.99 s.

Sentence split, merged (existing option): median 0.70 s, slowest 5% from 1.14 s.

Split, take in turn: median 0.87 s, slowest 5% from 1.42 s.

Paired differences, percentage points (95% bootstrap interval):

- retry against no retry, refusals of unanswerable legal questions: +0.0 (+0.0 to +0.0)
- retry against no retry, single questions answered: +0.0 (+0.0 to +0.0)
- split against no split, both provisions reached: +41.7 (+25.0 to +58.3)
- split against no split, single questions answered: +0.0 (+0.0 to +0.0)
- sentence split against none, both provisions reached: +0.0 (+0.0 to +0.0)

## Contract clauses (CUAD): Held out

| Variant | Clause's marked passage reached the model | Mean context, characters | Paired difference from product | Gained / lost |
|---|---|---|---|---|
| Product | 190/240 (79.2%) | 3,133 | - | - |
| + referenced sections | 191/240 (79.6%) | 3,349 | +0.4 (+0.0 to +1.4) | 1 / 0 |
| + next search hits (control) | 190/240 (79.2%) | 3,343 | +0.0 (+0.0 to +0.0) | 0 / 0 |

Referenced sections against the control, same room: +0.4 (+0.0 to +1.4). Intervals resample whole contracts.

## Law questions: Tuning split (used to choose; not a test result)

| Measure | No retry, no split | Retry only (default before) | Sentence split, merged (existing option) | Split, take in turn |
|---|---|---|---|---|
| Single questions: answering provision reached the model | 21/24 | 23/24 | 21/24 | 21/24 |
| Single questions: wrongly refused | 3/24 | 1/24 | 3/24 | 3/24 |
| Two-part questions: both provisions reached the model | 2/24 | 2/24 | 2/24 | 16/24 |
| Two-part questions: provisions reached (of 2 each) | 15/48 | 16/48 | 18/48 | 40/48 |
| Legal questions the corpus can't answer: refused | 13/16 | 13/16 | 13/16 | 13/16 |
| Non-legal questions: refused | 8/8 | 8/8 | 8/8 | 8/8 |
| Half-answerable messages: whole message refused | 7/16 | 5/16 | 7/16 | 1/16 |
| Half-answerable messages: answering provision reached the model | 9/16 | 11/16 | 9/16 | 11/16 |

No retry, no split: median 0.65 s, slowest 5% from 1.01 s.

Retry only (default before): median 0.92 s, slowest 5% from 1.54 s.

Sentence split, merged (existing option): median 0.65 s, slowest 5% from 0.90 s.

Split, take in turn: median 0.85 s, slowest 5% from 1.40 s.

Paired differences, percentage points (95% bootstrap interval):

- retry against no retry, refusals of unanswerable legal questions: +0.0 (+0.0 to +0.0)
- retry against no retry, single questions answered: +8.3 (+0.0 to +20.8)
- split against no split, both provisions reached: +58.3 (+33.3 to +79.2)
- split against no split, single questions answered: +0.0 (+0.0 to +0.0)
- sentence split against none, both provisions reached: +0.0 (+0.0 to +0.0)

## Contract clauses (CUAD): Tuning split (used to choose; not a test result)

| Variant | Clause's marked passage reached the model | Mean context, characters | Paired difference from product | Gained / lost |
|---|---|---|---|---|
| Product | 60/71 (84.5%) | 3,267 | - | - |
| + referenced sections | 60/71 (84.5%) | 3,430 | +0.0 (+0.0 to +0.0) | 0 / 0 |
| + next search hits (control) | 60/71 (84.5%) | 3,424 | +0.0 (+0.0 to +0.0) | 0 / 0 |
| Nearest heading in the header | 57/71 (80.3%) | 3,211 | -4.2 (-10.0 to +1.5) | 1 / 4 |
| No section line in the header | 57/71 (80.3%) | 3,301 | -4.2 (-10.0 to +1.5) | 1 / 4 |

Referenced sections against the control, same room: +0.0 (+0.0 to +0.0). Intervals resample whole contracts.
