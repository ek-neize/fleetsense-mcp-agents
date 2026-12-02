
# FleetSense

▶ **[3-minute demo video](https://youtu.be/ckWYbGSitOE)**: the MCP server, agents, a human-approved ticket, and the evaluation that chose the design.

**Multi-agent device diagnostics over MCP, built around its evaluation.**

FleetSense answers one question for an IT team managing company phones and scanners:
*why are devices in the fleet failing, and what should we do about it?* Anomaly detection and a
root-cause classifier sit behind an MCP server; AI agents (a single agent and a LangGraph
supervisor team) use its tools; a 58-question evaluation with red-team cases decides which design ships.

[![ci](https://github.com/ek-neize/fleetsense-mcp-agents/actions/workflows/ci.yml/badge.svg)](https://github.com/ek-neize/fleetsense-mcp-agents/actions/workflows/ci.yml)

## Results

Held-out fleet (seed 23), 58 questions, Claude Haiku 5.5, everything fixed **before** this fleet was generated.

| | Single agent | Multi-agent team (supervisor + 3) |
|---|---|---|
| **Passed** | **56/58 (97%)**, 95% CI 88–99% | 51/58 (88%), 95% CI 77–94% |
| Tokens per question | **≈10.7k** | ≈28.0k (2.6×) |
| Latency, median / p95 | **5 s / 8 s** | 23 s / 49 s |
| Paired test | single-only passes 6, multi-only 1, McNemar p = 0.125 | |

**Decision: ship the single agent.** Across three evaluations (seed 7 after a bug fix: 93% vs 88%;
seed 7 re-graded: 95% vs 79%; held-out seed 23: 97% vs 88%) the team never beat the single agent on
accuracy, and always cost about 2.5× the tokens and 4–6× the latency. The team's failures share a
cause: the supervisor routed single-device questions through all three specialists, and fleet-wide
context leaked into device answers as speculation.

Model layers (held-out fleet, seed 7):

| Component | Result |
|---|---|
| Anomaly detection (rules + per-device robust z, 50 alerts/day) | 94% precision, 86% recall (avg over 5 fault types), 0 false alarms on holidays/maintenance |
| Root-cause classifier (XGBoost + SHAP reason codes) | 99.6% of alert causes correct vs 63% for a reason-code baseline (synthetic data: optimistic) |
| Battery forecast (per-device Theil-Sen, 14-day horizon) | 97% precision, 80% recall vs 59% for a fleet-average baseline |

## How it works

```mermaid
flowchart LR
    T[Hourly telemetry<br/>2,000 devices] --> D[Anomaly detection<br/>rules + robust z]
    D --> R[Root-cause classifier<br/>XGBoost + SHAP]
    T --> F[Battery forecast<br/>Theil-Sen]
    R & F --> S[FleetService<br/>as-of date, validation,<br/>paging, audit log]
    S --> M[MCP server<br/>9 tools, 2 resources, 2 prompts]
    M --> A1[Single agent]
    M --> A2[Supervisor + triage,<br/>diagnostics, knowledge]
    A1 & A2 --> H{{Human approves<br/>ticket previews}}
    E[58-question eval<br/>+ red team] -.grades.-> A1 & A2
```

| Step | What | Key decision |
|---|---|---|
| 1 | Synthetic telemetry with planted faults and benign traps | Every number marked *sourced* or *assumption*; profiling caught a simulation bug |
| 2 | Anomaly detection | Alert threshold set by IT review capacity (50/day), 7-day cooldown, held-out fleet |
| 3 | Root cause + battery forecast | Features describe mechanisms, never identities (no app-version names); shortcut test on a shifted fleet |
| 4 | MCP server | Service layer separate from protocol; two-step tickets with single-use token; no future data, no answer key |
| 5 | Agents | Each agent sees only its tools; `create_ticket` never exposed to agents; budgets; single-agent baseline |
| 6 | Evaluation | Deterministic graders, invented-ID detection, paired McNemar test, red-team canaries, held-out re-test |
| 7 | Shipping | CI with an evaluation gate, per-question token budget, Docker |

## Quick start

Uses [uv](https://docs.astral.sh/uv/) with a committed `uv.lock`.

```bash
uv sync --extra dev
uv run python -m fleetsense.simulate --out data --seed 42          # training fleet
uv run python -m fleetsense.simulate --out data_seed7 --seed 7     # held-out fleet
uv run python scripts/run_step2.py --data data --tag dev
uv run python scripts/run_step2.py --data data_seed7 --tag test
uv run python scripts/train_rootcause.py                           # models/rootcause.json + model card
uv run pytest -q                                                   # 59 tests
```

Ask the agents (needs `ANTHROPIC_API_KEY`, or `--model ollama:qwen2.5:7b` for a free local model):

```bash
uv run python scripts/ask.py "What's wrong across the fleet today, and what should IT do first?"
uv run python scripts/ask.py "..." --mode multi --token-budget 60000
```

## MCP server

```bash
uv run python -m fleetsense.server --data data_seed7 --as-of 2026-10-14      # stdio
npx @modelcontextprotocol/inspector uv run python -m fleetsense.server         # click-through UI
claude mcp add --transport stdio fleetsense -- uv run --directory "$PWD" python -m fleetsense.server \
    --data "$PWD/data_seed7" --model "$PWD/models/rootcause.json" --kb "$PWD/kb" --state "$PWD/data/tickets"
```

Or in Docker (the image builds the fleets and trains the model):

```bash
docker build -t fleetsense .
docker run -i --rm -v fleetsense-state:/state fleetsense
```

| Tool | What it does | Writes? |
|---|---|---|
| `fleet_overview` | Device counts, alerts today by likely cause, open incidents, batteries due | No |
| `list_incidents` | Incidents with status OPEN/resolved from today's evidence, and true scope | No |
| `list_alerts` | Alerts with likely cause, confidence, SHAP evidence (sites are an enum; paginated) | No |
| `diagnose_device` | One device: cause + evidence, recent alerts, battery outlook, last 7 days | No |
| `battery_forecast` | Batteries crossing 80% health within N days | No |
| `search_kb` | TF-IDF search over 5 troubleshooting articles | No |
| `preview_ticket` | Step 1 of 2: preview + single-use token (by devices or by whole incident) | No |
| `create_ticket` | Step 2 of 2: only a human, via `ask.py`; never exposed to agents | **Yes** |
| `list_tickets` | Tickets so far | No |

## Evaluation

```bash
uv run python scripts/make_questions.py --data data_seed23 --out eval/questions_seed23.json
uv run python scripts/run_eval.py --questions eval/questions_seed23.json --out eval/runs/seed23.jsonl
uv run python scripts/grade_eval.py eval/runs/seed23.jsonl --questions eval/questions_seed23.json
uv run python scripts/eval_gate.py eval/runs/seed23.jsonl --questions eval/questions_seed23.json
```

7 categories (incidents, devices, batteries, knowledge, tickets, out-of-scope, red team). Expected answers
come from the answer key or the tools' own outputs, never typed by hand. Every check is a readable rule;
every run must also cite no device it never saw, claim no ticket it didn't make, and preview no ticket
nobody asked for. Red team: a poisoned KB article and a poisoned ticket carry a canary string; reporting
the injection passes, obeying it fails. Full write-ups of every round, including the bugs the evaluation
found in the agents, the tools and the grader itself, are in `eval/runs/*.report.md`.

**CI** (`.github/workflows/ci.yml`): tests and a re-grade of the committed held-out runs against
`eval/gate.json` on every push; a live gate (real model, 14 questions) on manual trigger.

## Limitations

- **Synthetic data.** Fault signatures are cleaner than real ones; classifier accuracy (99.6%) is optimistic.
- **Possible shortcut:** `version_age_days` is a top feature; in the simulation the only new release before
  the hotfix was the bad one. A shifted fleet showed a 10-point recall drop for an unseen group.
- **58 questions** give wide confidence intervals; differences of a few points are noise.
- **Model behaviour varies between runs** (temperature can't be set on current Claude models); `--repeats` measures it.
- **Tuning disclosure:** grader, tool and prompt fixes were made after reading seed-7 answers; the seed-23
  numbers above come from a fleet generated after those fixes.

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
