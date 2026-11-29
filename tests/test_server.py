"""Tests for FleetService and the MCP layer. Builds one small world once (~40 s)."""
import asyncio
import json

import pandas as pd
import pytest
from mcp import Client

import fleetsense.server as server
from fleetsense.evaluate import load_truth
from fleetsense.features import build_daily_features, load_clean
from fleetsense.rootcause import attach_labels, build_table, train
from fleetsense.service import ANSWER_KEY_FILES, MAX_LIMIT, FleetService
from fleetsense.simulate import generate

AS_OF = "2026-10-14"


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    root = tmp_path_factory.mktemp("world")
    data = root / "data"
    generate(data, seed=42)
    tel, dev, ev, _ = load_clean(data)
    f = build_daily_features(tel, dev, ev)
    model = train(attach_labels(build_table(f), load_truth(data)[0]))
    model.save_model(root / "model.json")
    return root


@pytest.fixture(scope="module")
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


def test_never_reads_answer_key(svc):
    assert svc.opened_files
    assert not any(p.endswith(tuple(ANSWER_KEY_FILES)) for p in svc.opened_files)


def test_cannot_see_the_future(svc):
    assert svc.features.date.max() == pd.Timestamp(AS_OF)
    with pytest.raises(ValueError, match="after the as-of date"):
        svc.list_alerts(date="2026-10-20")


def test_pagination_is_capped(svc):
    page = svc.battery_forecast(horizon_days=60, limit=10_000)
    assert len(page["items"]) <= MAX_LIMIT
    assert page["next_offset"] == MAX_LIMIT and page["total"] > MAX_LIMIT


def test_incidents_group_fleet_problems(svc):
    inc = {i["likely_cause"]: i for i in svc.list_incidents()["incidents"]}
    assert inc["rogue_app"]["devices"] > 50 and "app version" in inc["rogue_app"]["incident"]
    assert inc["wifi_dead_zone"]["incident"].endswith("AP zone 3")
    json.dumps(svc.list_incidents())                 # everything is JSON-serialisable


def test_validation(svc):
    for bad in ["DEV-99999", "../etc/passwd", "DEV-1"]:
        with pytest.raises(ValueError):
            svc.diagnose_device(bad)
    with pytest.raises(ValueError, match="known sites"):
        svc.battery_forecast(site="Nowhere")


def test_ticket_needs_preview_and_token_is_single_use(svc):
    with pytest.raises(ValueError):
        svc.create_ticket("not-a-token")
    p = svc.preview_ticket(["DEV-00019"], "rogue_app", "Roll back app 4.2.0")
    assert p["dry_run"] and svc.list_tickets()["tickets"] == []      # preview creates nothing
    t = svc.create_ticket(p["confirm_token"])
    assert t["ticket_id"] == "TCK-0001" and len(svc.list_tickets()["tickets"]) == 1
    with pytest.raises(ValueError):
        svc.create_ticket(p["confirm_token"])                           # token used up
    log = (svc.state_dir / "audit.log").read_text().splitlines()
    assert [json.loads(x)["action"] for x in log] == ["preview_ticket", "create_ticket"]


def test_kb_search_finds_the_right_article(svc):
    assert svc.search_kb("weak wifi signal in one zone", k=1)["results"][0]["article"] == "KB-005"


def test_mcp_layer(svc):
    original = server.svc
    server.svc = lambda: svc          # call() looks svc up at call time, so this swaps it in

    async def run():
        async with Client(server.mcp) as c:
            tools = {t.name: t for t in (await c.list_tools()).tools}
            assert len(tools) == 9
            assert tools["fleet_overview"].annotations.read_only_hint is True
            assert tools["create_ticket"].annotations.read_only_hint is False
            ok = await c.call_tool("fleet_overview", {})
            assert ok.structured_content["devices"] == 2000
            bad = await c.call_tool("diagnose_device", {"device_id": "DEV-99999"})
            assert bad.is_error and "unknown device_id" in bad.content[0].text
            prompts = [p.name for p in (await c.list_prompts()).prompts]
            assert "morning_triage" in prompts
    try:
        asyncio.run(run())
    finally:
        server.svc = original
