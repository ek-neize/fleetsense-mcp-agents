"""Shared test fixtures: one small synthetic world, built once per test session."""
import pandas as pd
import pytest

from fleetsense.evaluate import load_truth
from fleetsense.features import build_daily_features, load_clean
from fleetsense.rootcause import attach_labels, build_table, train
from fleetsense.service import FleetService
from fleetsense.simulate import generate

AS_OF = "2026-10-14"


@pytest.fixture(scope="session")
def world(tmp_path_factory):
    root = tmp_path_factory.mktemp("world")
    data = root / "data"
    generate(data, seed=42)
    tel, dev, ev, _ = load_clean(data)
    f = build_daily_features(tel, dev, ev)
    model = train(attach_labels(build_table(f), load_truth(data)[0]))
    model.save_model(root / "model.json")
    return root


@pytest.fixture(scope="session")
def svc(world, tmp_path_factory):
    opened = []
    real = pd.read_parquet

    def spy(path, *a, **k):                       # record every file the service opens
        opened.append(str(path))
        return real(path, *a, **k)

    pd.read_parquet = spy
    try:
        s = FleetService(world / "data", world / "model.json", AS_OF, kb_dir="kb",
                         state_dir=tmp_path_factory.mktemp("state"))
    finally:
        pd.read_parquet = real
    s.opened_files = opened
    return s


