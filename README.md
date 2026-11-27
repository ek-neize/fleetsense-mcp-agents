# FleetSense

**Multi-agent device diagnostics over MCP, built around its evaluation.**

FleetSense answers: *why are devices in a company fleet failing, and what should IT do about it?*

> Status: Step 2 of 7 — anomaly detection with a capacity-based alert threshold.

## Roadmap
- [x] Step 1 — Synthetic fleet telemetry with planted faults + profiling
- [x] Step 2 — Anomaly detection, alert threshold set by IT review capacity
- [ ] Step 3 — Battery-life forecast + root-cause classifier with reason codes
- [ ] Step 4 — MCP server exposing the models as tools
- [ ] Step 5 — Multi-agent layer (LangGraph supervisor + 3 agents over MCP)
- [ ] Step 6 — Evaluation: 60 scenarios, single- vs multi-agent, red-team cases
- [ ] Step 7 — CI eval gate, Docker, demo video

## Roadmap
- [x] Step 1 — Synthetic fleet telemetry with planted faults + profiling
- [ ] Step 2 — Anomaly detection, alert threshold set by IT review capacity
- [ ] Step 3 — Battery-life forecast + root-cause classifier with reason codes
- [ ] Step 4 — MCP server exposing the models as tools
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
pytest -q
```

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

## The data
Synthetic by design: no public dataset has device telemetry with labelled root causes,
and real MDM data contains customer and location data. Planting known faults gives
every later score a ground truth to be measured against.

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
