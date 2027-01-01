# Document access and audit trail, 2027-01-02

Before is commit `c48f524`, after is the change of D-024. PostgreSQL 18 with pgvector 0.8.1 and Redis, app logging in as
`juris_app`, no language model (the model, embedder and reranker are stubbed where a test needs them).

| Measure | Before | After |
|---|---|---|
| New and extended test files (`tests_before.txt`, `tests_after.txt`) | 20 failed, 16 passed | 36 passed |
| Events forked, 20 writers at once, 10 trials (200 events) | 190 | 0 |
| Trials where `verify` then reported tampering | 10 of 10 | 0 of 10 |
| API tests against a running API (`api_tests.txt`) | 20 passed, 2 skipped | 20 passed, 2 skipped |

The concurrency script holds each transaction open for 10 ms, so writers are certain to overlap; how often real traffic
forked the chain was not measured. Of the 20 failures before, `test_a_long_review_does_not_hold_up_other_audit_events`
guards the new lock (the old code had none) and is not evidence of an old defect.

```bash
PYTHONPATH=backend/src python eval/audit/concurrent_writes.py --writers 20 --trials 10
```
