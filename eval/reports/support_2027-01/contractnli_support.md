| Set | Statements | Contradicted in data | Flagged | Precision | Recall | F1 |
|---|---|---|---|---|---|---|
| dev_retrieved | 1037 | 95 | 668 | 11.2% [9.3%, 13.2%] | 78.9% [71.6%, 86.7%] | 0.197 |
| test_retrieved | 2091 | 220 | 1289 | 13.1% [11.7%, 14.5%] | 76.8% [71.2%, 82.3%] | 0.224 |
| test_gold | 1188 | 220 | 317 | 37.5% [33.9%, 41.5%] | 54.1% [48.1%, 60.3%] | 0.443 |

Statements the product marks (entailment below 0.06):

| Set | Supported marked | Contradicted marked | Not mentioned marked |
|---|---|---|---|
| dev | 9.4% [6.8%, 12.3%] (n=519) | 45.3% [35.8%, 55.2%] (n=95) | 11.6% [8.6%, 14.7%] (n=423) |
| heldout_train | 7.6% [6.6%, 8.6%] (n=3530) | 29.0% [26.0%, 32.2%] (n=841) | 10.9% [9.7%, 12.1%] (n=2820) |
