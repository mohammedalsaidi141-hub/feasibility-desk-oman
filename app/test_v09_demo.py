# -*- coding: utf-8 -*-
"""v0.9 gap 6 - demo robustness: disk cache, in-flight de-duplication, warm-up, AI time limit + fallback."""
import json
import os
import sys
import threading
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import adapter  # noqa: E402
import ai  # noqa: E402
import assistant  # noqa: E402


@pytest.fixture
def tmp_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(adapter, "CACHE_DIR", str(tmp_path))
    monkeypatch.setenv("FEAS_DISK_CACHE", "1")
    adapter._cache.clear()
    yield tmp_path
    adapter._cache.clear()


def test_disk_cache_survives_a_restart_and_returns_identical_numbers(tmp_cache):
    r1 = adapter.evaluate({"process": "methanol"})
    files = list(tmp_cache.glob("*.json"))
    assert files, "engine result was not written to the disk cache"
    adapter._cache.clear()                      # simulate a server restart
    before = dict(adapter.CACHE_STATS)
    r2 = adapter.evaluate({"process": "methanol"})
    assert adapter.CACHE_STATS["disk"] > before["disk"]
    assert adapter.CACHE_STATS["computed"] == before["computed"]
    assert json.dumps(r1, sort_keys=True) == json.dumps(r2, sort_keys=True)


def test_cache_key_changes_when_the_data_changes(tmp_cache, monkeypatch):
    adapter.evaluate({"process": "methanol"})
    n = len(list(tmp_cache.glob("*.json")))
    monkeypatch.setattr(adapter, "_engine_stamp", lambda: ["changed"])
    adapter._cache.clear()
    adapter.evaluate({"process": "methanol"})
    assert len(list(tmp_cache.glob("*.json"))) > n     # a new key, never the stale file


def test_simultaneous_requests_run_the_engine_once(tmp_cache, monkeypatch):
    calls = []
    real = adapter.F.evaluate

    def slow(cfg):
        calls.append(1)
        time.sleep(0.3)
        return real(cfg)
    monkeypatch.setattr(adapter.F, "evaluate", slow)
    cfg = {"process": "methanol", "capacity_tpa": 777000}
    out = []
    ts = [threading.Thread(target=lambda: out.append(adapter.evaluate(cfg)["lcox"])) for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(out) == 4 and len(set(out)) == 1
    assert len(calls) == 1


def test_warm_up_precomputes_the_demo_path(tmp_cache):
    t = adapter.warm([{"process": "methanol"}])
    assert set(t) == {"methanol:evaluate", "methanol:compare", "methanol:scenarios"}
    before = adapter.CACHE_STATS["computed"]
    adapter.compare_sites({"process": "methanol"})
    adapter.scenarios({"process": "methanol"})
    assert adapter.CACHE_STATS["computed"] == before          # all served from the cache


def test_bounded_call_gives_up_on_time():
    t0 = time.time()
    with pytest.raises(TimeoutError):
        ai._bounded(lambda: time.sleep(5), 0.3)
    assert time.time() - t0 < 2
    assert ai._bounded(lambda: 7, 1) == 7


def test_slow_ai_falls_back_to_the_rules_answer(monkeypatch):
    monkeypatch.setattr(ai, "llm_mode", lambda: "router")

    def hang(*a, **k):
        raise TimeoutError("AI did not answer within 20 s")
        yield  # pragma: no cover
    monkeypatch.setattr(assistant, "_stream_call", hang)
    evs = [json.loads(x) for x in assistant.stream({"process": "methanol"},
                                                   [{"role": "user", "content": "what is the break-even price?"}])]
    kinds = [e["t"] for e in evs]
    assert "reset" in kinds and kinds[-1] == "done"
    assert evs[-1].get("source") != "llm"
    text = "".join(e.get("text", "") for e in evs if e["t"] == "delta")
    assert "too slow" in json.dumps(evs) and text.strip()


def test_server_health_reports_cache_and_warm_up():
    from fastapi.testclient import TestClient
    import server
    c = TestClient(server.app)
    h = c.get("/healthz").json()
    assert h["ok"] and "cache" in h and "warm_up" in h


def test_cache_stamp_watches_every_engine_and_data_file():
    import glob
    watched = adapter._engine_stamp.__code__.co_consts
    names = {c for t in watched if isinstance(t, tuple) for c in t if isinstance(c, str)}
    proj = adapter.PROJECT_DIR
    engine_files = {os.path.basename(p) for p in glob.glob(os.path.join(proj, "*.py")) if not os.path.basename(p).startswith("test_")}
    data_files = {os.path.basename(p) for p in glob.glob(os.path.join(proj, "*.json"))}
    skip = {"run.py", "figures.py"}            # report scripts, not imported by the engine
    assert (engine_files - skip) <= names, sorted((engine_files - skip) - names)
    assert data_files <= names, sorted(data_files - names)
