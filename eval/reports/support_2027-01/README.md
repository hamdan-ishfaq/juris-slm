# Support check on statements, 2027-01 (D-023)

**Result: weak.** The model cannot tell a contradiction from a missing mention well enough to name it, and it finds only
about three in ten contradicted statements. The product therefore keeps the check off by default. When switched on, it
marks statements as "support not found" and removes nothing.

## Setup

- Model: `MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli` (MIT), ONNX Runtime on the CPU, 2 threads.
- Data: ContractNLI (CC BY 4.0), not committed. Each hypothesis stands in for a statement in an answer.
- Code measured: `services/support_check.py`, with the product's chunker (`eval/support/contractnli_support.py`).
- "Retrieved": the check picks two passages from the whole contract by shared words, as it does for a statement that cites
  no provision. The product picks from five chunks found by bge-m3, so its passages should be better; that was not
  measured, since bge-m3 was not loaded for this run. "Gold": the annotated evidence is the passage.

## "Contradicted", threshold 0.21 from dev (best F1), test scored once

| Test, 95% intervals from resampling contracts | Precision | Recall | F1 |
|---|---|---|---|
| Retrieved (n=2091, 220 contradicted) | 13.1% [11.7, 14.5] | 76.8% [71.2, 82.3] | 0.224 [0.202, 0.245] |
| Gold evidence (n=1188, 220 contradicted) | 37.5% [33.9, 41.5] | 54.1% [48.1, 60.3] | 0.443 [0.405, 0.483] |

On retrieved passages precision is barely above the share of contradicted statements (10.5%): the label says almost
nothing. On dev it stayed at about 10% at every threshold from 0.5 to 0.9. The label is reported by the API and never
shown as a verdict. ContractNLI's test split had been scored once before, for a different check (D-014).

## What the product marks

A statement is marked when no passage entails it even slightly (entailment below 0.06, chosen on dev to mark at most 10%
of supported statements). This rule was chosen after the test result above was seen, from dev alone, so it is measured on
the train split, which nothing here was tuned on:

| Marked | Supported | Contradicted | Not mentioned |
|---|---|---|---|
| Dev (n=519 / 95 / 423) | 9.4% [6.8, 12.3] | 45.3% [35.8, 55.2] | 11.6% [8.6, 14.7] |
| Train (n=3530 / 841 / 2820) | **7.6% [6.6, 8.6]** | **29.0% [26.0, 32.2]** | 10.9% [9.7, 12.1] |

- About 7 in 10 contradicted statements pass unmarked, and statements the contract never mentions are marked hardly more
  often than supported ones.
- This is below the 30% detection that D-019 required before adding a flag. It was added anyway, at the project owner's
  request, as a mark that removes nothing.
- Statements are not removed, and an answer is not replaced by quoted text when many are marked: at these rates that would
  delete correct answers.
- ContractNLI hypotheses are single English sentences. Real answers are longer and less literal, and were not labelled.
  German is untested, so the check skips German answers and sources.

## Added time per answer

100 answers of two to six statements with five sources, Intel i5-13420H, 2 threads, while other jobs were running:

| Sources | p50 | p95 |
|---|---|---|
| About 600 characters each | 0.18 s | 0.26 s |
| 2,000 characters each | 0.83 s | 1.33 s |

The model loads in about 1 s on first use. Peak memory of the measuring process was 1.1 GB.

## Reproduce

Download and unzip ContractNLI from <https://stanfordnlp.github.io/contract-nli/>, then:

```
pip install numpy onnxruntime tokenizers==0.23.3 -r backend/requirements-ci.txt
python scripts/download_assets.py --models --only support-nli
E="python eval/support/contractnli_support.py --data <contract-nli dir> --model data/models/support-nli"
$E score --split dev && $E score --split test && $E score --split heldout
$E latency && $E table
```
