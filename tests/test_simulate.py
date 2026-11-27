"""Tests for the synthetic data generator.

These are not about the numbers being 'right' (they are synthetic). They protect the
properties every later step relies on: reproducibility, physical bounds, and a clean
separation between what models may see and the answer key.
"""
import json

import pandas as pd
import pytest

from fleetsense.simulate import FAULT_TYPES, generate


@pytest.fixture(scope="module")
def data(tmp_path_factory):
    out = tmp_path_factory.mktemp("data")
    card = generate(out, seed=42)
    load = lambda name: pd.read_parquet(out / f"{name}.parquet")
    return card, load


def test_same_seed_same_data(data, tmp_path):
    card, _ = data
    again = generate(tmp_path, seed=42)
    assert again["telemetry_sha256"] == card["telemetry_sha256"]


def test_different_seed_different_data(data, tmp_path):
    card, _ = data
    assert generate(tmp_path, seed=7)["telemetry_sha256"] != card["telemetry_sha256"]


def test_physical_bounds(data):
    _, load = data
    tel = load("telemetry")
    real = tel[tel.battery_pct >= 0]          # -1 is the documented sensor-failure sentinel
    assert real.battery_pct.between(0, 100).all()
    assert set(tel.battery_pct[tel.battery_pct < 0].unique()) <= {-1.0}
    assert tel.battery_health_pct.between(40, 100).all()
    assert tel.storage_used_pct.between(0, 100).all()
    assert tel.wifi_rssi_dbm.between(-110, -20).all()
    assert (tel.app_crashes >= 0).all()


def test_no_answer_key_in_telemetry(data):
    """Leakage guard: models read telemetry; it must not carry any label column."""
    _, load = data
    cols = set(load("telemetry").columns)
    assert not cols & set(FAULT_TYPES + ["any_fault", "fault_type", "incident_id"])


def test_every_fault_type_planted(data):
    _, load = data
    gt = load("faults_ground_truth")
    assert set(gt.fault_type) == set(FAULT_TYPES)
    assert (gt.start_ts < gt.end_ts).all()


def test_offline_devices_go_silent(data):
    _, load = data
    tel, gt = load("telemetry"), load("faults_ground_truth")
    off = gt[gt.fault_type == "device_offline"]
    w = tel.merge(off[["device_id", "start_ts"]], on="device_id")
    assert (w.ts < w.start_ts).all()


def test_labels_match_ground_truth(data):
    _, load = data
    labels, gt = load("labels_device_day"), load("faults_ground_truth")
    assert labels.groupby("device_id").size().eq(30).all()
    for f in FAULT_TYPES:
        assert set(labels.device_id[labels[f]]) == set(gt.device_id[gt.fault_type == f])


def test_data_card_written(data):
    card, _ = data
    assert card["devices"] == 2000 and card["telemetry_rows"] > 1_000_000
    json.dumps(card, default=str)
