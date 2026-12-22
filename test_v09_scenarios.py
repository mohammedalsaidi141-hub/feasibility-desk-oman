# -*- coding: utf-8 -*-
"""v0.9 gap 4: optimistic / realistic / pessimistic for every product at one selling price; NPV and IRR tornado;
capacity utilisation and the feed-price multiplier."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "app"))

import adapter  # noqa: E402


@pytest.mark.parametrize("pid", ["methanol", "urea", "custom", "green_ammonia", "green_hydrogen"])
def test_three_named_cases_ranked_by_npv_at_one_price(pid):
    s = adapter.scenarios({"process": pid})
    rows = {r["case"]: r for r in s["rows"] if r.get("case")}
    assert set(rows) == {"optimistic", "realistic", "pessimistic"}
    prices = {round(r["price"], 6) for r in rows.values()}
    assert len(prices) == 1 and abs(prices.pop() - s["price"]) < 1e-6
    o, r, p = rows["optimistic"], rows["realistic"], rows["pessimistic"]
    assert o["npv_usd"] > r["npv_usd"] > p["npv_usd"]
    assert o["breakeven_price"] < r["breakeven_price"] < p["breakeven_price"]
    if r["irr"] is not None and p["irr"] is not None:
        assert r["irr"] > p["irr"]
    assert all(x["src"] for x in rows.values())


def test_realistic_row_is_the_current_plant():
    e = adapter.evaluate({"process": "methanol"})
    s = adapter.scenarios({"process": "methanol"})
    real = next(r for r in s["rows"] if r["case"] == "realistic")
    assert real["npv_usd"] == pytest.approx(e["profitability"]["npv_usd"], rel=1e-9)
    assert real["at_market"]["price"] == e["market_verdict"]["market_price"]


@pytest.mark.parametrize("pid", ["methanol", "green_ammonia"])
def test_npv_irr_tornado(pid):
    r = adapter.evaluate({"process": pid})
    t = r["npv_tornado"]
    assert t["base_npv_usd"] == pytest.approx(r["profitability"]["npv_usd"], rel=1e-9)
    assert t["base_irr"] == pytest.approx(r["profitability"]["irr"], rel=1e-6)
    by = {x["key"]: x for x in t["rows"]}
    assert {"price", "plant.utilisation", "plant.wacc"} <= set(by)
    assert by["price"]["npv_high"] > t["base_npv_usd"] > by["price"]["npv_low"]
    assert by["plant.wacc"]["irr_low"] == pytest.approx(by["plant.wacc"]["irr_high"])     # IRR does not use the WACC
    assert by["plant.utilisation"]["npv_high"] == pytest.approx(t["base_npv_usd"])        # capped at 100%
    spans = [x["span"] for x in t["rows"]]
    assert spans == sorted(spans, reverse=True)


def test_utilisation_scales_output_not_capex():
    b = adapter.evaluate({"process": "methanol"})
    u = adapter.evaluate({"process": "methanol", "overrides": {"plant.utilisation": 0.8}})
    assert u["production"]["product_t_yr"] == pytest.approx(0.8 * b["production"]["product_t_yr"])
    assert u["capex_total_usd"] == pytest.approx(b["capex_total_usd"])
    assert u["lcox"] > b["lcox"] and u["pricing"]["breakeven_price"] > b["pricing"]["breakeven_price"]
    with pytest.raises(adapter.ConfigError):
        adapter.normalise({"process": "methanol", "overrides": {"plant.utilisation": 1.2}})


def test_feed_price_multiplier_moves_every_feed_price():
    b = adapter.evaluate({"process": "methanol"})
    d = adapter.evaluate({"process": "methanol", "overrides": {"factored.feed_price_mult": 2.0}})
    g0, g1 = b["variable_items"]["raw_materials"][0], d["variable_items"]["raw_materials"][0]
    assert g1["price"] == pytest.approx(2 * g0["price"]) and g1["usd_yr"] == pytest.approx(2 * g0["usd_yr"])


def test_fixed_price_keeps_break_even_and_reprices():
    import feasibility as F
    base = adapter.evaluate({"process": "methanol"})
    cfg = adapter._engine_cfg(adapter.normalise({"process": "methanol"}), {"capacity_tpa": 1e6}, False)
    cfg["finance"]["fixed_price"] = 700.0
    r = F.evaluate(cfg)
    assert r["pricing"]["price"] == 700.0 and r["profitability"]["price"] == 700.0
    assert r["pricing"]["breakeven_price"] == pytest.approx(base["pricing"]["breakeven_price"])


def test_ptx_utilisation_keeps_the_plant_and_monte_carlo_follows():
    # audit C2 / C3: utilisation must not upsize a Power-to-X plant, and the Monte Carlo must use it too
    b = adapter.evaluate({})
    u = adapter.evaluate({"overrides": {"plant.utilisation": 0.8}})
    assert u["capex_total_usd"] == pytest.approx(b["capex_total_usd"], rel=1e-9)
    assert u["production"]["product_t_yr"] == pytest.approx(0.8 * b["production"]["product_t_yr"], rel=1e-6)
    assert u["uncertainty"]["lcox"]["p50"] > b["uncertainty"]["lcox"]["p50"] * 1.15
