# FleetSense

**Multi-agent device diagnostics over MCP, built around its evaluation.**

FleetSense answers: *why are devices in a company fleet failing, and what should IT do about it?*

> Status: Step 4 of 7 — MCP server: 9 tools, 2 resources, 2 prompts over the models.

## Roadmap
- [x] Step 1 — Synthetic fleet telemetry with planted faults + profiling
- [x] Step 2 — Anomaly detection, alert threshold set by IT review capacity
- [x] Step 3 — Battery-life forecast + root-cause classifier with reason codes
- [x] Step 4 — MCP server exposing the models as tools
- [ ] Step 5 — Multi-agent layer (LangGraph supervisor + 3 agents over MCP)
- [ ] Step 6 — Evaluation: 60 scenarios, single- vs multi-agent, red-team cases
- [ ] Step 7 — CI eval gate, Docker, demo video

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
python -m fleetsense.simulate --out data                   # dev fleet, seed 42 (~4 s)
python scripts/profile_data.py                             # reports/profile.md
python scripts/run_step2.py --data data --tag dev          # reports/step2_dev.md
python -m fleetsense.simulate --out data_seed7 --seed 7    # held-out fleet
python scripts/run_step2.py --data data_seed7 --tag test   # reports/step2_test.md
python scripts/run_step3.py --train data --test data_seed7 # reports/step3.md (~2 min)
python scripts/train_rootcause.py                          # models/rootcause.json + model_card.json
pytest -q
```

## MCP server

```bash
python -m fleetsense.server --data data_seed7 --as-of 2026-10-14     # stdio
npx @modelcontextprotocol/inspector .venv/bin/python -m fleetsense.server   # try it in a browser
claude mcp add --transport stdio fleetsense -- "$PWD/.venv/bin/python" -m fleetsense.server \
    --data "$PWD/data_seed7" --model "$PWD/models/rootcause.json" --kb "$PWD/kb"
```

The server acts as if "today" is `--as-of`: telemetry after that date is never loaded.

| Tool | What it does | Writes? |
|---|---|---|
| `fleet_overview` | Device counts, alerts today by likely cause, open incidents, batteries due | No |
| `list_incidents` | Groups alerts: one incident per Wi-Fi zone or app version; device-level faults per site | No |
| `list_alerts` | Today's alerts with likely cause, confidence, SHAP evidence (paginated, max 50) | No |
| `diagnose_device` | One device: cause + evidence, recent alerts, battery forecast, last 7 days | No |
| `battery_forecast` | Batteries crossing 80% health within N days (paginated) | No |
| `search_kb` | TF-IDF search over 5 troubleshooting articles in `kb/` | No |
| `preview_ticket` | Step 1 of 2: returns a preview + single-use `confirm_token`, creates nothing | No |
| `create_ticket` | Step 2 of 2: creates the previewed ticket; appended to an audit log | **Yes** |
| `list_tickets` | Tickets created so far | No |

Resources: `fleetsense://model-card`, `fleetsense://kb/{article_id}`. Prompts: `morning_triage`, `investigate_site`.

Safety: read tools are annotated read-only; the one write needs a preview token the user has seen;
inputs are validated (device-id format, known sites, no future dates); the server never opens the
answer-key files (a test checks this). Tool outputs that echo device or KB text are data, not instructions.

## Step 2 results (held-out fleet, seed 7)

IT can review **50 alerts a day**. Each detector ranks device-days; the top 50 become alerts,
skipping devices alerted in the last 7 days. Design choices were made on seed 42; these numbers
are from a fresh fleet (seed 7) that was never looked at while designing.

| Detector | Precision | Recall (avg over 5 fault types) | False alarms on holidays/maintenance |
|---|---|---|---|
| Rules only | 100% | 53% | 0 |
| Per-device robust z-score | 93% | 88% | 0 |
| Isolation Forest (fleet-level) | 45% | 63% | 0 |
| **Hybrid: rules + robust z** | **94%** | **86%** | **0** |

Both fleet incidents (bad app update, failed Wi-Fi access point) are flagged on the day they start.
Isolation Forest has the best PR-AUC (0.75) yet the worst precision at 50 alerts/day, and it
misses almost every silent device: a reminder to pick the metric that matches the decision.

## Step 3 results (trained on seed 42, tested on seed 7)

**Root cause.** An XGBoost classifier names the likely fault behind each alert, with the top
SHAP contributions as reason codes (e.g. `zone_low_rssi_share=0.99, rssi_median=-76` → Wi-Fi dead zone).
Features describe mechanisms, never identities: no app-version string, site, zone or group.

| Model | Cause correct on the 503 alerts IT sees | Macro F1, all device-days |
|---|---|---|
| Baseline: Step 2 reason code → cause | 63% | — |
| Levels only | 98.8% | 0.943 |
| + per-device z-scores | 99.4% | 0.955 |
| **+ fleet context (zone, app-version cohort)** | **99.6%** | **0.976** |

The baseline calls 148 of 153 bad-app-update alerts "battery degradation" (both drain the battery);
the classifier gets 152 of 153 right. It also recognises all 30 false alarms as "none".

**Battery forecast.** Per-device Theil-Sen trend on 14 days of health → days until below 80%
(Zebra's default decommission threshold). Backtest: forecast at Oct 16, check Oct 17–30.

| Method | Precision | Recall | Error in crossing day |
|---|---|---|---|
| **Per-device trend** | **97%** | **80%** | 2.5 days |
| Baseline: fleet median rate | 96% | 59% | 2.0 days |

Half of the 8 misses are batteries whose fault began *after* the forecast date: no trend can see those.

## Limitations (read before trusting the numbers)

- **Synthetic faults are cleaner than real ones.** 99.6% cause accuracy reflects well-separated
  simulated signatures; real tickets have noisy, overlapping causes.
- **Possible shortcut:** `version_age_days` is a top feature. In this simulation the only new
  release before the hotfix is the bad one, so "new version = bad" is learnable here but false in
  real fleets. v2 should simulate healthy releases too.
- **Battery degradation is simulated loudly** (15× faster ageing), so it is caught in about a day.
- **The "left off the dock" trap is weak**, because morning charging usually hides it.

## The data

2,000 Android devices across 6 sites (2 warehouses, 2 stores, 2 hospitals), hourly for
30 days (Oct 1–30, 2026). Every parameter in `src/fleetsense/config.py` is marked as
**sourced** (with the source) or **assumption** (with the reason).

Synthetic by design: no public dataset has device telemetry with labelled root causes,
and real MDM data contains customer and location data. Planting known faults gives
every later score a ground truth to be measured against.

| File | What it is | Who may read it |
|---|---|---|
| `devices.parquet` | Device attributes (site, group, AP zone, battery age) | Models + agents |
| `telemetry.parquet` | Hourly reports: battery, temp, Wi-Fi RSSI, storage, crashes, app version | Models + agents |
| `known_events.parquet` | Holidays and planned maintenance (benign) | Models + agents |
| `faults_ground_truth.parquet` | Planted faults: device, type, start, end | **Evaluation only** |
| `labels_device_day.parquet` | Device × day answer key | **Evaluation only** |

### Planted faults

| Fault | Scope | Signature |
|---|---|---|
| Battery degradation | 50 devices | Health falls ~15× faster, faster drain, warmer |
| Storage runaway | 30 devices | Storage climbs 4%/day to full, then crashes |
| Device offline | 20 devices | Reports stop |
| Rogue app 4.2.0 | 60% of Retail, Oct 12–19 | 1.8× drain, +4 °C, ~7× crashes |
| Wi-Fi dead zone | Brampton DC zone 3, Oct 8–15 | RSSI −57 → −79 dBm, dropped reports |

Benign look-alikes (must **not** be flagged): Thanksgiving warehouse closure (Oct 12),
Mississauga DC maintenance (Oct 20), devices left off the dock overnight.

Data-quality noise (to clean, not to flag): `battery_pct = -1` sensor sentinels, duplicate uploads.
