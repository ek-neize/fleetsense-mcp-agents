"""Battery replacement forecast: which batteries will fall below 80% health, and when?

The business question: "Which batteries should we order replacements for in the next 14 days?"
80% is Zebra's typical default decommission threshold (see config.DECOMMISSION_HEALTH).

Method: per device, fit a trend line to the last 14 days of battery health and extend it.
We use the Theil-Sen slope (the median of all pairwise slopes) rather than least squares, so
a few odd readings can't swing the line.

Backtest: stand at a cutoff date, forecast using ONLY data up to the cutoff, then check what
actually happened afterwards. No information from after the cutoff is used to forecast.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import theilslopes

from fleetsense.config import DECOMMISSION_HEALTH

LOOKBACK_DAYS = 14
MIN_POINTS = 7


def forecast(f: pd.DataFrame, cutoff, lookback: int = LOOKBACK_DAYS,
             threshold: float = DECOMMISSION_HEALTH) -> pd.DataFrame:
    """Per device: health at cutoff, slope (points/day), days until below threshold."""
    cutoff = pd.Timestamp(cutoff)
    w = f[(f.date > cutoff - pd.Timedelta(days=lookback)) & (f.date <= cutoff)]
    rows = []
    for dev, g in w.dropna(subset=["battery_health"]).groupby("device_id"):
        if len(g) < MIN_POINTS:
            rows.append({"device_id": dev, "health_now": np.nan, "slope_per_day": np.nan})
            continue
        x = (g.date - cutoff).dt.days.to_numpy(dtype=float)
        slope, intercept, *_ = theilslopes(g.battery_health.to_numpy(), x)
        rows.append({"device_id": dev, "health_now": g.battery_health.iat[-1], "slope_per_day": slope})
    out = pd.DataFrame(rows)
    gap = out.health_now - threshold
    out["days_to_threshold"] = np.where(out.health_now < threshold, 0.0,
                                        np.where(out.slope_per_day < 0, gap / -out.slope_per_day, np.inf))
    out["status"] = pd.cut(out.days_to_threshold, [-0.1, 0, 14, 30, np.inf],
                           labels=["replace now", "within 14 days", "within 30 days", "later"])
    return out


def fleet_rate_forecast(f: pd.DataFrame, cutoff, **kw) -> pd.DataFrame:
    """Naive baseline: every battery ages at the fleet's median rate."""
    out = forecast(f, cutoff, **kw)
    out["slope_per_day"] = out.slope_per_day.median()
    gap = out.health_now - DECOMMISSION_HEALTH
    out["days_to_threshold"] = np.where(out.health_now < DECOMMISSION_HEALTH, 0.0,
                                        np.where(out.slope_per_day < 0, gap / -out.slope_per_day, np.inf))
    return out


def backtest(f: pd.DataFrame, fc: pd.DataFrame, cutoff, horizon: int = 14) -> dict:
    """Of batteries still >= 80% at the cutoff, which actually crossed within `horizon` days?

    Truth comes from observed telemetry after the cutoff (not the answer key): the first day
    battery health was seen below the threshold.
    """
    cutoff = pd.Timestamp(cutoff)
    after = f[(f.date > cutoff) & (f.date <= cutoff + pd.Timedelta(days=horizon))]
    below = after[after.battery_health < DECOMMISSION_HEALTH]
    crossed = below.groupby("device_id").date.min()
    seen = set(after.dropna(subset=["battery_health"]).device_id)

    pop = fc[(fc.health_now >= DECOMMISSION_HEALTH) & fc.device_id.isin(seen)].copy()
    pop["actual"] = pop.device_id.isin(crossed.index)
    pop["predicted"] = pop.days_to_threshold <= horizon
    tp = (pop.actual & pop.predicted).sum()
    both = pop[pop.actual & pop.predicted]
    actual_days = ((crossed[both.device_id] - cutoff) / pd.Timedelta(days=1)).to_numpy()
    return {
        "batteries_at_or_above_80": len(pop),
        "actually_crossed": int(pop.actual.sum()),
        "predicted_to_cross": int(pop.predicted.sum()),
        "precision": float(tp / max(pop.predicted.sum(), 1)),
        "recall": float(tp / max(pop.actual.sum(), 1)),
        "mae_days_when_caught": float(np.mean(np.abs(both.days_to_threshold.to_numpy() - actual_days)))
        if len(both) else np.nan,
        "already_below_80_at_cutoff": int((fc.health_now < DECOMMISSION_HEALTH).sum()),
    }
