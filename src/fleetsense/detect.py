"""Three ways to score how suspicious each device-day is, plus a hybrid.

    rule_scores      - fixed thresholds an IT admin would write (the baseline to beat)
    robust_z_scores  - "is today unusual FOR THIS DEVICE?" vs its own previous 7 days
    isolation_forest - "is this device-day unusual FOR THE FLEET?" (fit on the first week)
    hybrid           - rules first, then robust-z

Every detector only looks BACKWARDS in time (no peeking at future days), and none of
them reads the answer key. Higher score = more suspicious.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view
from sklearn.ensemble import IsolationForest

# feature -> (direction that is bad, measurement resolution used as the minimum noise floor)
FEATURES = {
    "n_reports":           (-1, 1.0),   # fewer reports = bad
    "hours_since_report":  (+1, 1.0),
    "drain_per_active_hr": (+1, 0.1),
    "temp_active":         (+1, 0.1),
    "crashes":             (+1, 1.0),
    "rssi_median":         (-1, 1.0),   # weaker Wi-Fi = bad
    "health_drop_1d":      (+1, 0.1),
    "storage_growth_1d":   (+1, 0.1),
    "min_battery":         (-1, 1.0),
}
# On a known closed day (holiday, maintenance) nobody uses the device, so these say nothing.
ACTIVITY = ["drain_per_active_hr", "temp_active", "crashes", "min_battery"]

WINDOW = 7          # days of each device's own history used as its baseline
MIN_HISTORY = 4     # need at least 4 of those 7 days to judge
WARMUP_END = pd.Timestamp("2026-10-08")   # first week = history only, never scored


def _matrix(f: pd.DataFrame, col: str) -> np.ndarray:
    """[device, day] array. Relies on f being the complete device x day grid."""
    return f.pivot(index="device_id", columns="date", values=col).to_numpy(dtype=float)


def noise_floors(f: pd.DataFrame) -> dict:
    """Typical day-to-day wobble of each feature, from the warm-up week only (label-free)."""
    w = f[f.date < WARMUP_END]
    return {c: max(w.groupby("device_id")[c].std().median(), res)
            for c, (_, res) in FEATURES.items()}


def robust_z_matrix(f: pd.DataFrame) -> pd.DataFrame:
    """One column z_<feature> per feature, one row per device-day (Step 3 uses all of them)."""
    zs = _robust_z_arrays(f)
    devices, dates = np.sort(f.device_id.unique()), np.sort(f.date.unique())
    out = pd.DataFrame({"device_id": np.repeat(devices, len(dates)), "date": np.tile(dates, len(devices))})
    for c in FEATURES:
        out[f"z_{c}"] = zs[c].ravel()
    return out


def robust_z_scores(f: pd.DataFrame) -> pd.DataFrame:
    """Signed robust z-score of each feature vs the device's previous WINDOW days.

    robust z = (today - median of history) / (1.4826 * MAD of history)
    Median and MAD instead of mean and std, so one bad day in the history can't hide the next.
    Returns score (max over features) and reason (the feature that drove it).
    """
    zs = _robust_z_arrays(f)
    devices = np.sort(f.device_id.unique())
    dates = np.sort(f.date.unique())
    stack = np.stack([zs[c] for c in FEATURES])                 # [feature, device, day]
    filled = np.nan_to_num(stack, nan=-1.0)
    score = np.where(np.isnan(stack).all(axis=0), np.nan, filled.max(axis=0))
    reason = np.array(list(FEATURES))[filled.argmax(axis=0)]
    return pd.DataFrame({
        "device_id": np.repeat(devices, len(dates)),
        "date": np.tile(dates, len(devices)),
        "score": score.ravel(),
        "reason": reason.ravel(),
    })


def _robust_z_arrays(f: pd.DataFrame) -> dict:
    """{feature: [device, day] array of signed, clipped robust z-scores}."""
    floors = noise_floors(f)
    zs = {}
    for c, (sign, _) in FEATURES.items():
        x = _matrix(f, c)
        if c in ACTIVITY:
            x = np.where(_matrix(f.assign(k=f.known_event.astype(float)), "k") == 1, np.nan, x)
        # history[d, j, :] = values on days j-WINDOW .. j-1
        pad = np.full((x.shape[0], WINDOW), np.nan)
        hist = sliding_window_view(np.hstack([pad, x]), WINDOW, axis=1)[:, :-1, :]
        enough = np.sum(~np.isnan(hist), axis=2) >= MIN_HISTORY
        # Windows with no data at all (a device's first days) would make nanmedian warn.
        # Fill them with a placeholder; their result is discarded by `enough` below anyway.
        all_nan = np.isnan(hist).all(axis=2, keepdims=True)
        hist = np.where(all_nan, 0.0, hist)
        med = np.nanmedian(hist, axis=2)
        mad = np.nanmedian(np.abs(hist - med[..., None]), axis=2)
        scale = np.maximum(1.4826 * mad, floors[c])
        z = sign * (x - med) / scale
        zs[c] = np.where(enough, np.clip(z, 0, None), np.nan)
    return zs


def rule_scores(f: pd.DataFrame) -> pd.DataFrame:
    """Fixed IT rules. Scores are priorities: higher rules claim alert slots first."""
    score = np.zeros(len(f))
    reason = np.full(len(f), "", dtype=object)
    rules = [  # (condition, priority, reason) - checked lowest priority first so highest wins
        (f.rssi_median < -75, 30, "wifi_below_-75dBm"),    # between 'reliable' -70 and 'basic only' -80
        (f.storage_used >= 95, 50, "storage_95pct"),
        (f.hours_since_report >= 24, 100, "silent_24h"),
    ]
    for cond, pri, why in rules:
        hit = cond.fillna(False).to_numpy()
        score = np.where(hit, pri, score)
        reason = np.where(hit, why, reason)
    return pd.DataFrame({"device_id": f.device_id, "date": f.date, "score": score, "reason": reason})


def hybrid_scores(f: pd.DataFrame) -> pd.DataFrame:
    """Rules get first claim on alert capacity (near-certain); robust-z ranks the rest."""
    r, z = rule_scores(f), robust_z_scores(f)
    m = r.merge(z, on=["device_id", "date"], suffixes=("_r", "_z"))
    use_rule = m.score_r > 0
    return pd.DataFrame({"device_id": m.device_id, "date": m.date,
                         "score": np.where(use_rule, m.score_r, m.score_z.fillna(0).clip(upper=29)),
                         "reason": np.where(use_rule, m.reason_r, m.reason_z)})


def isolation_forest_scores(f: pd.DataFrame, seed: int = 42) -> pd.DataFrame:
    """Fleet-level outlier score. Features are standardised within each business group
    (warehouse, retail, hospital use devices differently), using warm-up week statistics.
    The forest is fit on the warm-up week and then scores every later day."""
    cols = list(FEATURES)
    x = f[cols].astype(float)              # some columns are int counts; we write floats back
    warm = f.date < WARMUP_END
    for g in f.group.unique():
        rows = f.group == g
        mu = x[rows & warm].mean()
        sd = x[rows & warm].std().replace(0, 1)
        x.loc[rows] = (x[rows] - mu) / sd
    x = x.fillna(0.0)                       # missing = the group's typical value
    model = IsolationForest(n_estimators=300, random_state=seed).fit(x[warm])
    return pd.DataFrame({"device_id": f.device_id, "date": f.date,
                         "score": -model.score_samples(x), "reason": "fleet_outlier"})


MIN_SCORE = {"rules": 0.0, "robust_z": 5.0, "hybrid": 5.0, "isolation_forest": 0.0}
COOLDOWN_DAYS = 7


def top_k_alerts(scores: pd.DataFrame, k: int, min_score: float = 0.0,
                 cooldown: int = COOLDOWN_DAYS, start=WARMUP_END) -> pd.DataFrame:
    """IT can review k alerts a day.

    Each day: drop devices already alerted in the last `cooldown` days (an open ticket
    exists), drop scores below `min_score` (capacity is a ceiling, not a quota), then
    alert on the k highest scores. v1 had no cooldown or minimum - see the journal.
    """
    s = scores[(scores.date >= start) & (scores.score > 0) & (scores.score >= min_score)]
    s = s.dropna(subset=["score"]).sort_values(["date", "score"], ascending=[True, False])
    last_alert: dict[str, pd.Timestamp] = {}
    picked = []
    for day, today in s.groupby("date", sort=True):
        cool = pd.Timedelta(days=cooldown)
        fresh = today[[d not in last_alert or day - last_alert[d] >= cool
                       for d in today.device_id]].head(k)
        last_alert.update(dict.fromkeys(fresh.device_id, day))
        picked.append(fresh)
    return pd.concat(picked, ignore_index=True) if picked else s.head(0)
