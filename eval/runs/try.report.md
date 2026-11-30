# Step 6 evaluation report

Runs: eval/runs/try.jsonl  
Questions: 58

## 1. Summary

| variant   | passed   | pass rate   | 95% CI   |   invented-ID runs |   errors | mean tokens in/out   |   mean LLM calls |   mean tool calls | p50 / p95 s   |
|:----------|:---------|:------------|:---------|-------------------:|---------:|:---------------------|-----------------:|------------------:|:--------------|
| multi     | 5/5      | 100%        | 57%-100% |                  0 |        0 | 15,146 / 2,252       |                6 |               3.8 | 14 / 16       |
| single    | 4/5      | 80%         | 38%-96%  |                  0 |        0 | 7,114 / 768          |                2 |               1.8 | 5 / 5         |

Pass = every required check AND no invented device IDs AND no crash. CI = Wilson 95% interval (wide at this sample size: read differences with care).

## 2. Paired comparison (same questions)

| A     | B      |   questions |   both pass |   only A |   only B |   neither |   McNemar p |
|:------|:-------|------------:|------------:|---------:|---------:|----------:|------------:|
| multi | single |           5 |           4 |        1 |        0 |         0 |           1 |

Only the questions where exactly one system passed carry information about which is better; McNemar's exact test asks whether that split could be chance. p > 0.05 = no reliable difference.

## 3. Pass rate by category

| category   |   multi |   single |
|:-----------|--------:|---------:|
| incidents  |       1 |      0.8 |

## 4. Failed checks (count of runs)

| check        |   multi |   single |
|:-------------|--------:|---------:|
| not_contains |       0 |        1 |

## 6. Failed runs (1)

- **inc-03** `single` failed: not_contains
  > **Still open.** The Wi-Fi dead zone at Brampton DC, AP zone 3, is listed as OPEN as of 2026-10-14.  - **Devices affected today:** 114 of 115 devices in scope (the incident covers 115 devices). - **Evidence:** Zone median Wi-Fi today is -78 dBm. A healthy level is about -58 dBm, and anything below -7
