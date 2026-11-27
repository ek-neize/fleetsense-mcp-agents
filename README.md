# FleetSense

**Multi-agent device diagnostics over MCP, built around its evaluation.**

FleetSense answers: *why are devices in a company fleet failing, and what should IT do about it?*

> Status: Step 1 of 7 — synthetic fleet data + profiling.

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
python -m fleetsense.simulate --out data      # ~4 s, 1.4M rows, reproducible from seed 42
python scripts/profile_data.py                # writes reports/profile.md
pytest -q
```

## The data
Synthetic by design: no public dataset has device telemetry with labelled root causes,
and real MDM data contains customer and location data. Planting known faults gives
every later score a ground truth to be measured against.

2,000 Android devices across 6 sites (2 warehouses, 2 stores, 2 hospitals), hourly for
30 days (Oct 1–30, 2026). Every parameter in `src/fleetsense/config.py` is marked as
**sourced** (with the source) or **assumption** (with the reason).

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
