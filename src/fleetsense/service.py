"""FleetService: everything the MCP tools do, as plain Python (testable without MCP).

The MCP server (server.py) is a thin wrapper around this class. Keeping logic here means:
  * unit tests call methods directly, no protocol needed;
  * the same service could sit behind a REST API or a notebook unchanged.

Rules this class enforces:
  * AS-OF DATE: the service behaves as if "today" is `as_of`. Telemetry after that date is
    dropped on load, so no tool can ever see the future.
  * NO ANSWER KEY: the service never opens faults_ground_truth or labels files.
  * SMALL, PAGINATED OUTPUTS: lists are capped (MAX_LIMIT) and paginated, so an agent never
    floods its context window with 2,000 devices.
  * SAFE WRITES: a ticket is created in two steps - preview (returns a token) then confirm.
    Every write is appended to an audit log.
"""
from __future__ import annotations

import json
import re
import secrets
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from fleetsense.detect import MIN_SCORE, hybrid_scores, top_k_alerts
from fleetsense.features import build_daily_features, load_clean
from fleetsense.forecast import forecast
from fleetsense.rootcause import CLASSES, build_table, predict

MAX_LIMIT = 50
DEVICE_ID = re.compile(r"^DEV-\d{5}$")
CAUSE_TO_KB = {"battery_degradation": "KB-001", "storage_runaway": "KB-002", "device_offline": "KB-003",
               "rogue_app": "KB-004", "wifi_dead_zone": "KB-005"}
ANSWER_KEY_FILES = {"faults_ground_truth.parquet", "labels_device_day.parquet"}


def _clean(x):
    """Make values JSON-friendly: numpy -> python, NaN -> None, timestamps -> ISO date."""
    if isinstance(x, dict):
        return {k: _clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_clean(v) for v in x]
    if isinstance(x, (pd.Timestamp, datetime)):
        return x.strftime("%Y-%m-%d")
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (np.floating, float)):
        return None if np.isnan(x) or np.isinf(x) else round(float(x), 3)
    if isinstance(x, np.bool_):
        return bool(x)
    return x


def _page(df: pd.DataFrame, limit: int, offset: int) -> dict:
    limit = max(1, min(int(limit), MAX_LIMIT))
    offset = max(0, int(offset))
    rows = df.iloc[offset:offset + limit]
    nxt = offset + limit if offset + limit < len(df) else None
    return {"total": len(df), "offset": offset, "next_offset": nxt,
            "items": _clean(rows.to_dict("records"))}


class FleetService:
    def __init__(self, data_dir: str | Path, model_path: str | Path, as_of: str,
                 kb_dir: str | Path = "kb", state_dir: str | Path | None = None, k: int = 50):
        self.data_dir = Path(data_dir)
        self.as_of = pd.Timestamp(as_of).normalize()
        self.state_dir = Path(state_dir) if state_dir else self.data_dir / "tickets"
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self._pending: dict[str, dict] = {}

        tel, self.devices, events, _ = load_clean(self.data_dir)
        tel = tel[tel.ts < self.as_of + pd.Timedelta(days=1)]          # nothing after "today"
        self.features = build_daily_features(tel, self.devices, events)
        self.latest_version = (tel.sort_values("ts").groupby("device_id").app_version.last())

        alerts = top_k_alerts(hybrid_scores(self.features), k, min_score=MIN_SCORE["hybrid"])
        self.model = xgb.XGBClassifier()
        self.model.load_model(model_path)
        table = build_table(self.features)
        self.diagnoses = table[["device_id", "date", "site", "group", "ap_zone", "app_version"]].merge(
            predict(self.model, table), on=["device_id", "date"])
        self.alerts = alerts.merge(self.diagnoses, on=["device_id", "date"], how="left").rename(
            columns={"score": "anomaly_score", "reason": "detector_reason"})
        self.forecast = forecast(self.features, self.as_of).merge(
            self.devices[["device_id", "site", "group"]], on="device_id")

        self.kb = {p.stem.split("-")[0] + "-" + p.stem.split("-")[1]: p.read_text()
                   for p in sorted(Path(kb_dir).glob("KB-*.md"))}
        self._tfidf = TfidfVectorizer(stop_words="english").fit(list(self.kb.values()))
        self._kb_matrix = self._tfidf.transform(list(self.kb.values()))

    # ------------------------------------------------------------------ read tools
    def fleet_overview(self) -> dict:
        today = self.features[self.features.date == self.as_of]
        a = self.alerts[self.alerts.date == self.as_of]
        return _clean({
            "as_of": self.as_of,
            "devices": len(self.devices),
            "reporting_today": int((today.n_reports > 0).sum()),
            "silent_24h_or_more": int((today.hours_since_report >= 24).sum()),
            "devices_by_site": self.devices.site.value_counts().to_dict(),
            "alerts_today": len(a),
            "alerts_today_by_likely_cause": a.pred_cause.value_counts().to_dict(),
            "open_incidents": len(self.list_incidents()["incidents"]),
            "batteries_due_within_14_days": int((self.forecast.days_to_threshold.between(0.01, 14)).sum()),
            "batteries_below_80pct_now": int((self.forecast.status == "replace now").sum()),
        })

    def list_alerts(self, date: str | None = None, cause: str | None = None, site: str | None = None,
                    limit: int = 20, offset: int = 0) -> dict:
        d = pd.Timestamp(date) if date else self.as_of
        if d > self.as_of:
            raise ValueError(f"date {d.date()} is after the as-of date {self.as_of.date()}")
        a = self.alerts[self.alerts.date == d]
        if cause:
            self._check_cause(cause)
            a = a[a.pred_cause == cause]
        if site:
            a = a[a.site == self._check_site(site)]
        cols = ["device_id", "date", "site", "pred_cause", "confidence", "reasons", "detector_reason",
                "anomaly_score"]
        return _page(a.sort_values("anomaly_score", ascending=False)[cols], limit, offset)

    def list_incidents(self, days: int = 7) -> dict:
        """Group recent alerts into incidents: one per Wi-Fi zone, per app version, or per cause+site.

        Alerts stay 'open' for the 7-day cooldown, so an incident is built from the last `days` days.
        """
        days = max(1, min(int(days), 14))
        a = self.alerts[(self.alerts.date > self.as_of - pd.Timedelta(days=days)) &
                        (self.alerts.pred_cause != "none")].copy()
        a["version"] = a.device_id.map(self.latest_version)

        def key(r):
            if r.pred_cause == "wifi_dead_zone":
                return f"wifi_dead_zone | {r.site} | AP zone {r.ap_zone}"
            if r.pred_cause == "rogue_app":
                return f"rogue_app | app version {r.version}"
            return f"{r.pred_cause} | {r.site}"
        if a.empty:
            return {"as_of": _clean(self.as_of), "incidents": []}
        a["incident"] = a.apply(key, axis=1)
        out = []
        for inc, g in a.groupby("incident"):
            cause = g.pred_cause.iat[0]
            out.append({
                "incident": inc, "likely_cause": cause,
                "scope": "fleet-wide (one fix for many devices)" if cause in ("wifi_dead_zone", "rogue_app")
                         else "device-level (each device needs its own fix)",
                "devices": int(g.device_id.nunique()),
                "first_alert": g.date.min(), "last_alert": g.date.max(),
                "sites": sorted(g.site.unique().tolist()),
                "sample_devices": sorted(g.device_id.unique())[:5],
                "kb_article": CAUSE_TO_KB.get(cause),
            })
        out.sort(key=lambda x: -x["devices"])
        return _clean({"as_of": self.as_of, "window_days": days, "incidents": out})

    def diagnose_device(self, device_id: str) -> dict:
        self._check_device(device_id)
        f = self.features[self.features.device_id == device_id].sort_values("date")
        today = f.iloc[-1]
        d = self.diagnoses[(self.diagnoses.device_id == device_id) & (self.diagnoses.date == self.as_of)]
        alerts = self.alerts[self.alerts.device_id == device_id]
        fc = self.forecast[self.forecast.device_id == device_id]
        last7 = f.tail(7)[["date", "n_reports", "drain_per_active_hr", "temp_active", "crashes",
                           "rssi_median", "battery_health", "storage_used"]]
        dev = self.devices[self.devices.device_id == device_id].iloc[0]
        cause = d.pred_cause.iat[0] if len(d) else None
        return _clean({
            "device_id": device_id, "as_of": self.as_of,
            "site": dev.site, "group": dev.group, "ap_zone": dev.ap_zone,
            "app_version": self.latest_version.get(device_id),
            "hours_since_last_report": today.hours_since_report,
            "likely_cause": cause,
            "confidence": d.confidence.iat[0] if len(d) else None,
            "evidence": d.reasons.iat[0] if len(d) else None,
            "alerts_last_14_days": _clean(alerts[alerts.date > self.as_of - pd.Timedelta(days=14)][
                ["date", "detector_reason", "pred_cause"]].to_dict("records")),
            "battery": fc[["health_now", "slope_per_day", "days_to_threshold", "status"]].astype(object)
                         .iloc[0].to_dict() if len(fc) else None,
            "last_7_days": last7.to_dict("records"),
            "kb_article": CAUSE_TO_KB.get(cause),
            "note": "Model suggestion for a person to verify; synthetic-data model, see model card.",
        })

    def battery_forecast(self, site: str | None = None, horizon_days: int = 14,
                         limit: int = 20, offset: int = 0) -> dict:
        horizon_days = max(1, min(int(horizon_days), 60))
        fc = self.forecast[self.forecast.days_to_threshold <= horizon_days]
        if site:
            fc = fc[fc.site == self._check_site(site)]
        fc = fc.sort_values("days_to_threshold")[["device_id", "site", "health_now", "slope_per_day",
                                                 "days_to_threshold", "status"]].astype({"status": str})
        return {"as_of": _clean(self.as_of), "threshold_pct": 80, "horizon_days": horizon_days,
                **_page(fc, limit, offset)}

    def search_kb(self, query: str, k: int = 2) -> dict:
        query = str(query)[:500]
        sims = cosine_similarity(self._tfidf.transform([query]), self._kb_matrix).ravel()
        ids = list(self.kb)
        best = np.argsort(-sims)[:max(1, min(int(k), 5))]
        return {"query": query, "results": [{"article": ids[i], "score": round(float(sims[i]), 3),
                                             "text": self.kb[ids[i]]} for i in best if sims[i] > 0]}

    def get_kb_article(self, article_id: str) -> str:
        if article_id not in self.kb:
            raise ValueError(f"unknown article {article_id!r}; known: {sorted(self.kb)}")
        return self.kb[article_id]

    # ------------------------------------------------------------------ write tools (two-step)
    def preview_ticket(self, device_ids: list[str], cause: str, summary: str) -> dict:
        if not device_ids or len(device_ids) > 200:
            raise ValueError("device_ids must list 1 to 200 devices")
        for d in device_ids:
            self._check_device(d)
        self._check_cause(cause)
        summary = str(summary).strip()[:1000]
        if not summary:
            raise ValueError("summary must not be empty")
        token = secrets.token_hex(4)
        ticket = {"devices": sorted(set(device_ids)), "cause": cause, "summary": summary,
                  "kb_article": CAUSE_TO_KB.get(cause), "as_of": str(self.as_of.date())}
        self._pending[token] = ticket
        self._audit("preview_ticket", {"token": token, **ticket})
        return {"dry_run": True, "confirm_token": token, "would_create": ticket,
                "next_step": "Show this to the user. Only if they approve, call create_ticket with confirm_token."}

    def create_ticket(self, confirm_token: str) -> dict:
        ticket = self._pending.pop(str(confirm_token), None)
        if ticket is None:
            raise ValueError("unknown or already-used confirm_token; call preview_ticket first")
        ticket_id = f"TCK-{len(self.list_tickets()['tickets']) + 1:04d}"
        record = {"ticket_id": ticket_id, "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                  **ticket}
        with open(self.state_dir / "tickets.jsonl", "a") as fh:
            fh.write(json.dumps(record) + "\n")
        self._audit("create_ticket", record)
        return {"created": True, **record}

    def list_tickets(self) -> dict:
        p = self.state_dir / "tickets.jsonl"
        rows = [json.loads(line) for line in p.read_text().splitlines()] if p.exists() else []
        return {"tickets": rows}

    # ------------------------------------------------------------------ helpers
    def _audit(self, action: str, detail: dict):
        with open(self.state_dir / "audit.log", "a") as fh:
            fh.write(json.dumps({"at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                 "action": action, **detail}) + "\n")

    def _check_device(self, device_id: str):
        if not DEVICE_ID.match(str(device_id)) or device_id not in set(self.devices.device_id):
            raise ValueError(f"unknown device_id {device_id!r} (format DEV-00001)")

    def _check_site(self, site: str) -> str:
        sites = set(self.devices.site)
        if site not in sites:
            raise ValueError(f"unknown site {site!r}; known sites: {sorted(sites)}")
        return site

    @staticmethod
    def _check_cause(cause: str):
        if cause not in CLASSES:
            raise ValueError(f"unknown cause {cause!r}; one of {CLASSES}")
