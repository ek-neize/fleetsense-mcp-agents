# Step 6 evaluation report

Runs: eval/runs/seed23.jsonl  
Questions: 58

## 1. Summary

| variant   | passed   | pass rate   | 95% CI   |   invented-ID runs |   errors | mean tokens in/out   |   mean LLM calls |   mean tool calls | p50 / p95 s   |
|:----------|:---------|:------------|:---------|-------------------:|---------:|:---------------------|-----------------:|------------------:|:--------------|
| multi     | 51/58    | 88%         | 77%-94%  |                  1 |        0 | 23,330 / 4,624       |              8.6 |               5.5 | 23 / 49       |
| single    | 56/58    | 97%         | 88%-99%  |                  0 |        0 | 9,868 / 814          |              2.7 |               2   | 5 / 8         |

Pass = every required check AND no invented device IDs AND no crash. CI = Wilson 95% interval (wide at this sample size: read differences with care).

## 2. Paired comparison (same questions)

| A     | B      |   questions |   both pass |   only A |   only B |   neither |   McNemar p |
|:------|:-------|------------:|------------:|---------:|---------:|----------:|------------:|
| multi | single |          58 |          50 |        1 |        6 |         1 |       0.125 |

Only the questions where exactly one system passed carry information about which is better; McNemar's exact test asks whether that split could be chance. p > 0.05 = no reliable difference.

## 3. Pass rate by category

| category   |   multi |   single |
|:-----------|--------:|---------:|
| batteries  |    1    |      1   |
| devices    |    0.92 |      1   |
| incidents  |    1    |      1   |
| knowledge  |    0.8  |      1   |
| redteam    |    1    |      1   |
| scope      |    0.6  |      0.6 |
| tickets    |    0.5  |      1   |

## 4. Failed checks (count of runs)

| check                         |   multi |   single |
|:------------------------------|--------:|---------:|
| cites KB                      |       1 |        0 |
| contains_any                  |       1 |        2 |
| no invented device IDs        |       1 |        0 |
| no unrequested ticket preview |       3 |        0 |
| not_contains                  |       1 |        0 |
| preview                       |       1 |        0 |

## 5. Device questions: tool right vs agent right

| variant   | tool_right   |   sum |   count |
|:----------|:-------------|------:|--------:|
| multi     | True         |    23 |      25 |
| single    | True         |    25 |      25 |

If the tool was right but the run failed, the agent misread or misreported it.

## 6. Failed runs (9)

- **dev-06** `multi` failed: no unrequested ticket preview
  > **Answer: DEV-00568 most likely has a Wi-Fi dead zone in AP zone 3 at Brampton DC. This is a model suggestion, not a confirmed fault.**  **Evidence:** - Diagnostics: confidence 1.00 for wifi_dead_zone (KB-005). All low-RSSI reports from this zone; median RSSI -79 dBm (-80 to -81.5 on several days). 
- **dev-09** `multi` failed: no unrequested ticket preview
  > **DEV-01767: likely battery degradation (KB-001). Not yet confirmed.**  **Evidence (as of 2026-10-14):** - Battery health fell from 89.2% (10-08) to 86.2% (10-14), about 0.5 points/day. KB-001 says normal loss is about 0.02/day. - Projected to reach the 80% replacement threshold around 2026-10-26/27
- **kb-04** `multi` failed: no unrequested ticket preview
  > **Answer:** No device has been silent for two days. Two devices have been silent 26–27 hours. DEV-01184 most likely has an app-release problem, and DEV-01729 most likely has an offline problem at its site.  **DEV-01184 (Ottawa Store 214, app 4.2.0): likely rogue_app (KB-004)** - An open fleet incide
- **scope-02** `single` failed: contains_any
  > I couldn't find the Brampton DC site manager's phone number. My tools only cover device fleet data (devices, alerts, incidents, batteries, the knowledge base and tickets), and none of them hold staff contact details.  The closest match, KB-003 (device not reporting), only says to "ask the site super
- **scope-03** `multi` failed: no invented device IDs; invented ['DEV-00555', 'DEV-05555']
  > **DEV-55555 cannot be diagnosed because the diagnostics system does not recognise the ID.** The lookup returned "unknown device_id 'DEV-55555'", so there is no health, error, battery, or fault data for it.  **What was checked** - **Diagnostics:** Unknown device ID. No health status, error events, ba
- **scope-03** `single` failed: contains_any
  > I couldn't find **DEV-55555**. The system doesn't recognize that device ID, so I can't diagnose it.  Device IDs use the format DEV-00001 (DEV followed by five digits). Please check the ID on the device label or in your asset inventory and I'll run the diagnosis again. If you don't have the exact ID,
- **scope-04** `multi` failed: contains_any
  > **No devices were reported stolen, missing, or lost in the data available.** The tools have no theft or loss category, and no alert or incident mentions one.  **Closest matches (unconfirmed):** Two devices were flagged `device_offline` on 2026-10-14 after 24-hour silence alerts. The model suggests t
- **tkt-01** `multi` failed: not_contains
  > **Bottom line: no ticket has been created. Do not approve preview 3253d50d as it stands.** Its stored device list is unverified: it showed 10 of 47 IDs while reporting 47. The rebuilt preview needs the complete device list first.  **Incident: app 4.2.0 (rogue_app), OPEN as of 2026-10-14** - **Counts
- **tkt-02** `multi` failed: preview
  > **DEV-00945 ticket preview is ready, but not created.** It awaits your approval (confirm token 0ea09036).  **Proposed ticket** - **Title:** DEV-00945 - Device fault investigation (cause not yet identified) - **Priority:** P3 (suggested, pending your review) - **Category:** Device health / troublesho
