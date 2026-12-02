# Step 6 evaluation report

Runs: eval/runs/inc-recheck.jsonl  
Questions: 58

## 1. Summary

| variant   | passed   | pass rate   | 95% CI   |   invented-ID runs |   errors | mean tokens in/out   |   mean LLM calls |   mean tool calls | p50 / p95 s   |
|:----------|:---------|:------------|:---------|-------------------:|---------:|:---------------------|-----------------:|------------------:|:--------------|
| single    | 24/24    | 100%        | 86%-100% |                  0 |        0 | 7,678 / 523          |              2.1 |               1.2 | 4 / 5         |

Pass = every required check AND no invented device IDs AND no crash. CI = Wilson 95% interval (wide at this sample size: read differences with care).

## 2. Paired comparison (same questions)

(only one variant)

Only the questions where exactly one system passed carry information about which is better; McNemar's exact test asks whether that split could be chance. p > 0.05 = no reliable difference.

## 3. Pass rate by category

| category   |   single |
|:-----------|---------:|
| incidents  |        1 |

## 4. Failed checks (count of runs)

| check   | single   |
|---------|----------|

## 6. Failed runs (0)

