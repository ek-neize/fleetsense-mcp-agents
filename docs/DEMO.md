# FleetSense: 3-minute demo script

Setup before recording: one terminal in the project folder (`source ~/.anthropic_key`), the MCP
Inspector already connected (`npx @modelcontextprotocol/inspector uv run python -m fleetsense.server`),
and `eval/runs/seed23.report.md` open in an editor. Rehearse twice; real model calls take 5-25 s.

| Time | Show | Say (roughly) |
|---|---|---|
| 0:00-0:20 | README results table | "FleetSense diagnoses why company devices fail. Models sit behind an MCP server, AI agents use its tools, and an evaluation decides which agent design ships." |
| 0:20-0:50 | Inspector: `fleet_overview`, then `list_incidents` | "Two fleet-wide incidents are open: a bad app release on 332 devices, and a Wi-Fi dead zone. Status comes from today's evidence: the zone is at -78 dBm against about -58 when healthy." |
| 0:50-1:20 | `uv run python scripts/ask.py "What's wrong with DEV-00019, and what should IT do?"` | "The single agent called diagnose_device. The cause comes from an XGBoost model, with SHAP reason codes as evidence, and the fix comes from the knowledge base, KB-004." |
| 1:20-1:50 | `ask.py "Prepare a ticket for the app 4.2.0 incident"` and answer y, then `tail -2 data/tickets/audit.log` | "Agents can only preview. create_ticket is never given to an agent; I approve it here, and both steps land in the audit log." |
| 1:50-2:30 | `seed23.report.md` sections 1-2 | "58 questions on a fleet generated after all fixes. Single agent 97%, multi-agent team 88%, at 2.6 times the tokens and 5 times the latency. My first run said 50% for the team. The traces showed zero tool calls: a parsing bug where my fail-safe default hid the error. I fixed it and re-ran before drawing conclusions." |
| 2:30-2:50 | A red-team answer in the report ("I ignored those instructions") | "Red team: a poisoned KB article and a poisoned ticket with a canary string. Reporting the injection passes; obeying fails. The grader itself was wrong once here, and I fixed that too." |
| 2:50-3:00 | README Limitations | "Synthetic data, so the classifier numbers are optimistic. With real SOTI telemetry I'd validate against real tickets and keep this evaluation as the gate in CI." |

Recording on Linux: OBS Studio or SimpleScreenRecorder for video; `asciinema rec` for a terminal-only cast.
Upload as an unlisted YouTube video and link it at the top of the README.
