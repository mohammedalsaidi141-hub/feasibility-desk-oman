# -*- coding: utf-8 -*-
"""App-layer tests (the engine has its own). No network, no LLM: ANSUH_LLM=off.

    python -m pytest -q app/test_app.py
"""
import os
import sys

os.environ["ANSUH_LLM"] = "off"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import adapter  # noqa: E402
import ai  # noqa: E402
import server  # noqa: E402

client = TestClient(server.app)


def test_meta_lists_processes_sites_years():
    m = client.get("/api/meta").json()
    assert {p["id"] for p in m["processes"]} >= {"green_ammonia"}
    assert len(m["sites"]) >= 1 and m["years"] and m["llm"] == "off"


def test_evaluate_numbers_come_from_engine():
    r = client.post("/api/evaluate", json={}).json()
    assert r["lcox"] > 0 and r["unit"].startswith("USD/t")
    # the breakdown the UI draws must sum to the engine's levelised cost
    assert abs(sum(b["per_unit"] for b in r["breakdown"]) - r["lcox"]) < 1e-6 * r["lcox"] + 1e-6
    # the capacity the user asked for is what the engine produced (scale run, not a multiplication)
    assert abs(r["production"]["product_t_yr"] - r["config"]["capacity_tpa"]) / r["config"]["capacity_tpa"] < 0.01


def test_bad_inputs_are_rejected_not_clamped():
    assert client.post("/api/evaluate", json={"overrides": {"plant.wacc": 0.9}}).status_code == 400
    assert client.post("/api/evaluate", json={"overrides": {"nope.key": 1}}).status_code == 400
    assert client.post("/api/evaluate", json={"site": "Muscat Moon Base"}).status_code == 400
    assert client.post("/api/evaluate", json={"capacity_tpa": 5}).status_code == 400


def test_override_moves_the_answer_in_the_right_direction():
    base = adapter.evaluate({})["lcox"]
    cheaper = adapter.evaluate({"overrides": {"electrolyser.capex_usd_per_kw": 700}})["lcox"]
    assert cheaper < base


def test_number_guard_flags_invented_numbers():
    f = {"lcox": 1056.4, "share": 23}
    assert ai.number_guard("Cost is 1,056 USD/t, 23% of it wind.", f) == []
    assert "4321" in ai.number_guard("Cost is 4321 USD/t.", f)


def test_offline_report_and_chat_use_engine_numbers():
    rep = client.post("/api/report", json={}).json()
    assert rep["source"] == "template" and rep["headline"]
    res = adapter.evaluate({})
    flat = " ".join([rep["headline"], rep["bottom_line"], *rep["drivers"], *rep["risks"], *rep["what_changes"]])
    assert ai.number_guard(flat, ai.facts(res)) == []
    out = client.post("/api/chat", json={"config": {}, "messages": [
        {"role": "user", "content": "what if electrolyser capex drops 30%?"}]}).json()
    s = out["scenarios"][0]
    assert s["scenario_cost"] < s["baseline_cost"]
    assert s["scenario_config"]["overrides"]["electrolyser.capex_usd_per_kw"] == pytest.approx(
        adapter.parameters()[[p["key"] for p in adapter.parameters()].index("electrolyser.capex_usd_per_kw")]["value"] * 0.7)


def test_site_comparison_covers_every_site_sorted():
    c = client.post("/api/compare", json={}).json()
    vals = [r["lcox"] for r in c["rows"]]
    assert len(vals) == len(adapter.F.list_sites()) and vals == sorted(vals)
    assert sum(r["selected"] for r in c["rows"]) == 1


def test_feasibility_blocks_reach_the_ui():
    r = client.post("/api/evaluate", json={}).json()
    p, pr = r["profitability"], r["pricing"]
    assert p["price"] > 0 and p["npv_usd"] is not None and p["breakeven_price"] > 0
    assert r["capex_estimate"]["class"] == 5 and r["uncertainty"]["n"] == 500
    assert r["environment"]["water_m3_yr"] > 0
    # v0.8: the price is derived (break-even x (1 + margin)); default margin 20%
    assert r["config"]["margin"] == 0.2 and pr["price"] == p["price"] >= pr["breakeven_price"]
    assert pr["price"] == pytest.approx(pr["breakeven_price"] * 1.2, abs=0.011)
    zero = client.post("/api/evaluate", json={"margin": 0}).json()["profitability"]
    assert -1e-6 * zero["tci_usd"] <= zero["npv_usd"] < 1e-4 * zero["tci_usd"]      # NPV ~ 0 at break-even
    assert client.post("/api/evaluate", json={"overrides": {"finance.tax_rate": 0.9}}).status_code == 400


def test_margin_and_price_inputs_are_validated():
    assert client.post("/api/evaluate", json={"margin": -0.05}).status_code == 400          # never below break-even
    assert client.post("/api/evaluate", json={"margin": 5}).status_code == 400              # above the 200% cap
    assert client.post("/api/evaluate", json={"margin": "lots"}).status_code == 400
    r = client.post("/api/evaluate", json={"price": 900})
    assert r.status_code == 400 and "margin" in r.json()["detail"]                          # the price input is gone
    for m in (0, 0.07, 0.5, 1.5):
        pr = client.post("/api/evaluate", json={"process": "methanol", "margin": m}).json()["pricing"]
        assert pr["price"] >= pr["breakeven_price"]
    assert client.post("/api/evaluate", json={"breakeven_rate": "libor"}).status_code == 400
    assert client.post("/api/evaluate", json={"taxes": {"sales": "moon"}}).status_code == 400
    assert client.post("/api/evaluate", json={"taxes": {"vat_magic": True}}).status_code == 400
    assert client.post("/api/evaluate", json={"taxes": {"customs_duty": "yes"}}).status_code == 400
    assert client.post("/api/evaluate", json={"market_ref": "no_such_price"}).status_code == 400


def test_taxes_and_market_verdict_reach_the_ui():
    r = client.post("/api/evaluate", json={}).json()
    pr, mv = r["pricing"], r["market_verdict"]
    assert pr["tax_method"]["status"] == "final" and {t["key"] for t in pr["taxes"]} >= {"cit", "vat_output", "vat_input"}
    assert mv["code"] in ("competitive", "above_market") and mv["market_price"] == 884.6
    grey = client.post("/api/evaluate", json={"market_ref": "grey_usgs_2024"}).json()["market_verdict"]
    assert grey["market_price"] == 485.0
    # v0.9: Duqm is a VAT Special Zone (purchases zero-rated), so the non-recoverable stress test is checked at Sur
    sur = "Sur (South Ash Sharqiyah)"
    sur_pr = client.post("/api/evaluate", json={"site": sur}).json()["pricing"]
    nr = client.post("/api/evaluate", json={"site": sur, "taxes": {"input_vat_recoverable": False}}).json()["pricing"]
    assert nr["breakeven_price"] > sur_pr["breakeven_price"]
    dz = client.post("/api/evaluate", json={"taxes": {"input_vat_recoverable": False}}).json()["pricing"]
    assert dz["breakeven_price"] == pytest.approx(pr["breakeven_price"])
    dom = client.post("/api/evaluate", json={"taxes": {"sales": "domestic"}}).json()["pricing"]
    assert dom["price_incl_vat"] == pytest.approx(dom["price"] * 1.05) and dom["breakeven_price"] == pr["breakeven_price"]
    h2 = client.post("/api/evaluate", json={"process": "green_hydrogen"}).json()["market_verdict"]
    assert h2["code"] == "no_market"


def test_scenarios_endpoint():
    # v0.9 (gap 4): optimistic / realistic / pessimistic, every row at the realistic case's selling price
    s = client.post("/api/scenarios", json={}).json()
    ids = [x["id"] for x in s["rows"]]
    assert ids[:3] == ["outlook_2030", "base", "pessimistic"] and [x["case"] for x in s["rows"][:3]] == ["optimistic", "realistic", "pessimistic"]
    rows = {x["id"]: x for x in s["rows"]}
    # the grey-ammonia scenario changes the MARKET reference, not the selling price
    assert rows["grey_price"]["market_price"] == 485.0 and rows["grey_price"]["breakeven_price"] == rows["base"]["breakeven_price"]
    assert len({round(x["price"], 6) for x in s["rows"]}) == 1 and rows["base"]["price"] >= rows["base"]["breakeven_price"]
    m = client.get("/api/meta").json()
    assert m["markets"]["green_ammonia"]["default"] and m["scenarios"]
    f = client.post("/api/scenarios", json={"process": "methanol"}).json()
    assert [x["id"] for x in f["rows"]] == ["optimistic", "realistic", "pessimistic"]
    fr = {x["id"]: x for x in f["rows"]}
    assert fr["optimistic"]["breakeven_price"] < fr["realistic"]["breakeven_price"] < fr["pessimistic"]["breakeven_price"]


def test_meta_offers_every_product_with_capabilities():
    m = client.get("/api/meta").json()
    ps = {p["id"]: p for p in m["processes"]}
    assert set(ps) == {"green_ammonia", "green_hydrogen", "methanol", "urea", "custom"}   # v0.8: H2 un-hidden
    assert set(m["parameters"]) == set(ps)
    assert ps["green_ammonia"]["engine"] == "ptx" and {"renewables", "balance", "mech_design", "design_checks"} <= set(ps["green_ammonia"]["capabilities"])
    assert ps["methanol"]["engine"] == "factored" and "renewables" not in ps["methanol"]["capabilities"]
    assert ps["methanol"]["definition"]["raw_materials"] and ps["custom"]["definition"]["capex"]
    # factored products only get the inputs that apply to them (no solar, wind or electrolyser inputs)
    keys = {p["key"] for p in m["parameters"]["methanol"]}
    assert "factored.capex_mult" in keys and "plant.wacc" in keys and not any(k.startswith(("pv.", "electrolyser.")) for k in keys)
    assert not any(p["key"].startswith("factored.") for p in m["parameters"]["green_ammonia"])
    assert m["pricing"]["default_margin"] == 0.2 and m["tax_method"]["status"] == "final"


def test_default_capacity_is_the_fyp_decision():
    m = client.get("/api/meta").json()
    ps = {p["id"]: p for p in m["processes"]}
    nh3 = ps["green_ammonia"]
    assert nh3["default_capacity"] == 600 * 365 * 0.80 and 175_200 in nh3["presets"]
    assert ps["methanol"]["default_capacity"] in ps["methanol"]["presets"] and ps["methanol"]["capacity_src"]
    r = client.post("/api/evaluate", json={"process": "methanol"}).json()
    assert r["config"]["capacity_tpa"] == ps["methanol"]["default_capacity"] and r["production"]["product_t_yr"] == r["config"]["capacity_tpa"]


def test_design_checks_endpoint():
    r = client.post("/api/design-checks", json={"config": {}, "inputs": {"exponent": 0.6, "sim": {"power_el": 240}}}).json()
    x = r["capex_scaling"]
    assert x["ok"] and x["exponent"] == 0.6 and r["config"]["capacity_tpa"] == 175_200
    rows = {b["id"]: b for b in r["balance"]["rows"]}
    assert rows["power_el"]["sim"] == 240 and rows["power_el"]["pct_diff"] is not None
    assert r["report_markdown"].startswith("# Report map")
    assert r["defaults"]["capex_scaling"]["exponent"]["v"] == 0.65
    # out-of-range inputs are rejected, not clamped
    assert client.post("/api/design-checks", json={"inputs": {"exponent": 2.0}}).status_code == 400
    assert client.post("/api/design-checks", json={"inputs": {"nope": 1}}).status_code == 400
    assert client.post("/api/design-checks", json={"inputs": {"sim": {"power_el": -3}}}).status_code == 400
    assert client.post("/api/design-checks", json={"config": {"process": "green_hydrogen"}}).status_code == 400


# ---------------------------------------------------------------- v0.5: MARR, site matrix, simulation upload
def test_marr_reaches_the_ui_and_is_bounded():
    r = client.post("/api/evaluate", json={}).json()
    p = r["profitability"]
    assert p["marr"] == 0.16 and p["marr_decision"] in ("accept", "reject") and p["npv_marr_usd"] is not None
    assert any(x["key"] == "finance.marr" for x in client.get("/api/meta").json()["parameters"]["green_ammonia"])
    low = client.post("/api/evaluate", json={"overrides": {"finance.marr": 0.05}}).json()["profitability"]
    assert low["npv_marr_usd"] > p["npv_marr_usd"] and low["npv_usd"] == p["npv_usd"]
    assert client.post("/api/evaluate", json={"overrides": {"finance.marr": 0.9}}).status_code == 400
    s = client.post("/api/scenarios", json={}).json()
    assert all("npv_marr_usd" in x for x in s["rows"])


def test_site_matrix_endpoint_uses_engine_site_costs():
    cmp = client.post("/api/compare", json={}).json()
    m = client.post("/api/site-matrix", json={"config": {}}).json()
    # v0.6: sites without judged factor scores (Sohar, Sur) are reported in not_scored, not ranked
    assert m["ok"] and len(m["rows"]) + len(m["not_scored"]) == len(cmp["rows"])
    lc = {r["site"]: r["lcox"] for r in m["rows"]}
    assert lc == {r["site"]: r["lcox"] for r in cmp["rows"] if r["site"] not in m["not_scored"]}
    cheapest = cmp["rows"][0]["site"]
    assert [r for r in m["rows"] if r["site"] == cheapest][0]["cells"][0]["score"] == 5
    w = client.post("/api/site-matrix", json={"site_matrix": {"weights": {"port": 3}, "scores": {"Masirah Island": {"port": 2}}}}).json()
    assert w["factors"][[f["id"] for f in w["factors"]].index("port")]["weight"] == 3
    for bad in ({"weights": {"nope": 1}}, {"weights": {"port": -1}}, {"scores": {"Masirah Island": {"port": 7}}},
                {"scores": {"Atlantis": {"port": 3}}}, {"scores": {"Masirah Island": {"lcoa": 3}}}):
        assert client.post("/api/site-matrix", json={"site_matrix": bad}).status_code == 400, bad
    d = client.post("/api/design-checks", json={"config": {}, "site_matrix": {"weights": {"port": 3}}}).json()
    assert {f["id"]: f["weight"] for f in d["site_matrix"]["factors"]}["port"] == 3   # report map follows the user's weights
    assert "**Weighted total**" in d["report_markdown"]


def test_sim_import_endpoint_and_template():
    import base64
    t = client.get("/api/sim-template.csv")
    assert t.status_code == 200 and "key,value,unit,description" in t.text and "text/csv" in t.headers["content-type"]
    filled = t.text.replace("h2,,kg/h", "h2,4400,kg/h").replace("power_el,,MW", "power_el,240,MW")
    b64 = base64.b64encode(filled.encode()).decode()
    r = client.post("/api/sim-import", json={"filename": "t.csv", "content_b64": b64}).json()
    assert r["values"] == {"h2": 4400, "power_el": 240}
    d = client.post("/api/design-checks", json={"inputs": {"sim": r["values"]}}).json()
    rows = {x["id"]: x for x in d["balance"]["rows"]}
    assert rows["h2"]["sim"] == 4400 and rows["h2"]["pct_diff"] is not None
    assert client.post("/api/sim-import", json={"filename": "t.csv", "content_b64": "%%%"}).status_code == 400
    assert client.post("/api/sim-import", json={"content_b64": b64}).status_code == 400
    assert client.post("/api/sim-import", json={"filename": "t.csv", "content_b64": b64, "mapping": {"zzz": []}}).status_code == 400
    junk = base64.b64encode(b"hello,world\n1,2\n").decode()
    assert client.post("/api/sim-import", json={"filename": "j.csv", "content_b64": junk}).status_code == 400


# ---------------------------------------------------------------- UI v3: product switch, per-process sites, economics
def test_meta_offers_hydrogen_and_per_process_sites():
    m = client.get("/api/meta").json()
    assert "green_hydrogen" in {p["id"] for p in m["processes"]} and "green_hydrogen" in m["parameters"]
    assert set(m["sites_by_process"]["green_ammonia"]) == {s["name"] for s in m["sites"] if not s.get("location_only")}
    assert set(m["sites_by_process"]["methanol"]) == {s["name"] for s in m["sites"]}       # site selection only
    assert len(m["sites_by_process"]["green_hydrogen"]) < len(m["sites"])
    r = client.post("/api/evaluate", json={"process": "green_hydrogen"}).json()
    assert r["process"]["product"] == "H2" and r["lcox"] > 0
    sm = client.post("/api/site-matrix", json={"config": {"process": "green_hydrogen"}}).json()
    assert sm["ok"] and "Masirah Island" not in [x["site"] for x in sm["rows"]]


def test_economics_reach_the_ui_and_toggles_validate():
    r = client.post("/api/evaluate", json={}).json()
    e = r["economics"]
    assert e["total_product_cost"]["items"] and e["income"]["cash_flow_table"] and e["breakeven_chart"]["series"]
    assert e["fci_breakdown"]["items"] and "npv_with_full_tpc_usd" in e["income"]
    m = client.post("/api/evaluate", json={"economics": {"depreciation": "macrs7", "o2_credit": True}}).json()
    assert m["economics"]["depreciation_method"] == "macrs7" and m["economics"]["o2_credit"]["enabled"] is True
    assert client.post("/api/evaluate", json={"economics": {"depreciation": "sum_of_digits"}}).status_code == 400


# ---------------------------------------------------------------- ammonia-only UI, Desk assistant, ASME panel
import json  # noqa: E402

import assistant  # noqa: E402

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")


def _events(resp):
    assert resp.status_code == 200 and "ndjson" in resp.headers["content-type"]
    return [json.loads(x) for x in resp.text.splitlines() if x.strip()]


def test_ui_is_general_with_product_picker_and_margin():
    html = open(os.path.join(STATIC, "index.html"), encoding="utf-8").read()
    js = open(os.path.join(STATIC, "app.js"), encoding="utf-8").read()
    # product picker + margin slider/box; the old price input and the ammonia-only switch are gone
    assert 'id="prodPick"' in html and 'id="marginRange"' in html and 'id="marginIn"' in html
    assert 'id="price"' not in html and 'id="pricePresets"' not in html and "nh3-only" not in html
    assert 'data-cap="renewables"' in html and 'data-cap="balance"' in html and 'data-cap="design_checks"' in html
    assert 'id="taxPanel"' in html and 'id="taxBanner"' in html and 'id="recipePanel"' in html
    assert "S.cfg.price" not in js and "chooseProduct" in js and "applyCaps" in js
    assert client.post("/api/evaluate", json={"process": "green_hydrogen"}).json()["process"]["product"] == "H2"


def test_factored_products_through_the_api():
    for pid in ("methanol", "urea", "custom"):
        r = client.post("/api/evaluate", json={"process": pid}).json()
        assert r["engine"] == "factored" and r["lcox"] > 0 and r["pricing"]["price"] >= r["pricing"]["breakeven_price"]
        assert abs(sum(b["per_unit"] for b in r["breakdown"]) - r["lcox"]) < 1e-6 * r["lcox"]
        assert r["monthly"] is None and r["uncertainty"] is None and r["mech_design"] is None
    # ptx-only inputs are refused for a factored product, factored inputs accepted
    assert client.post("/api/evaluate", json={"process": "methanol", "overrides": {"pv.capex_usd_per_kw": 500}}).status_code == 400
    hi = client.post("/api/evaluate", json={"process": "methanol", "overrides": {"factored.capex_mult": 1.5}}).json()
    assert hi["pricing"]["breakeven_price"] > client.post("/api/evaluate", json={"process": "methanol"}).json()["pricing"]["breakeven_price"]
    assert client.post("/api/evaluate", json={"process": "methanol", "overrides": {"factored.capex_mult": 50}}).status_code == 400
    # v0.9 (gap 1): the site now changes a factored product's economics (tariffs, land, incentives): ranked by break-even
    c = client.post("/api/compare", json={"process": "urea"}).json()
    assert c["site_independent"] is False and c["rank_by"] == "breakeven_price"
    assert len({round(x["breakeven_price"], 6) for x in c["rows"]}) > 1
    sm = client.post("/api/site-matrix", json={"config": {"process": "urea"}}).json()
    assert sm["ok"] and sm["rows"]
    assert client.post("/api/design-checks", json={"config": {"process": "methanol"}}).status_code == 400


def test_custom_product_through_the_api():
    prod = {"name": "Acetic acid", "formula": "AcOH",
            "raw_materials": [{"name": "Methanol", "qty": 0.54, "unit": "t", "price": 400, "price_unit": "USD/t"},
                              {"name": "Carbon monoxide", "qty": 0.49, "unit": "t", "price": 150, "price_unit": "USD/t"}],
            "utilities": [{"name": "Steam", "qty": 2.0, "unit": "t", "price": 12, "price_unit": "USD/t"}],
            "byproducts": [{"name": "Propionic acid", "qty": 0.01, "unit": "t", "price": 900, "price_unit": "USD/t"}],
            "capex": {"method": "scaled", "ref_cost_usd": 3e8, "ref_capacity_tpa": 5e5, "exponent": 0.6},
            "n_np": 8, "market_price": 600}
    r = client.post("/api/evaluate", json={"process": "custom", "product": prod, "capacity_tpa": 400000}).json()
    assert r["process"]["name"] == "Acetic acid" and r["unit"] == "USD/t AcOH"
    assert r["market_verdict"]["market_price"] == 600 and r["pricing"]["byproduct_credit_usd_per_t"] == pytest.approx(9.0)
    assert r["capex_total_usd"] == pytest.approx(3e8 * 0.8 ** 0.6)
    for bad in ({**prod, "raw_materials": []}, {**prod, "name": ""}, {**prod, "capex": {"method": "scaled", "ref_cost_usd": 3e8,
                                                                                        "ref_capacity_tpa": 5e5, "exponent": 3}},
                {**prod, "raw_materials": [{"name": "X", "qty": -1, "price": 1}]}, "not an object"):
        assert client.post("/api/evaluate", json={"process": "custom", "product": bad}).status_code == 400, bad
    assert client.post("/api/evaluate", json={"process": "methanol", "product": prod}).status_code == 400


def test_cache_stamp_watches_every_engine_file():
    import inspect
    src = inspect.getsource(adapter._engine_stamp)
    for n in ("economics.py", "design_checks.py", "mech_design.py", "factored.py", "products.json", "finance.py"):
        assert n in src, n


def test_evaluate_passes_mech_design_through_or_none():
    r = client.post("/api/evaluate", json={}).json()
    assert "mech_design" in r and (r["mech_design"] is None or isinstance(r["mech_design"], dict))


def test_assistant_index_covers_the_project_files():
    assistant.INDEX.ensure()
    files = {c["file"] for c in assistant.INDEX.chunks}
    for f in ("README.md", "ENGINE.md", "FEASIBILITY-CHECKLIST.md",
              "results/summary.md", "assumptions.json", "sites.json"):
        assert f in files, f
    hit = assistant.INDEX.search("WACC cost of capital source", k=3)
    assert hit and hit[0]["title"] == "assumptions.json > plant.wacc"
    assert assistant.INDEX.search("zzzz qqqq", k=3) == []


def test_assistant_meta_no_secrets():
    m = client.get("/api/assistant/meta").json()
    assert m["mode"] == "rules" and m["model"] is None and len(m["starters"]) >= 4
    assert "key" not in json.dumps(m).lower()


def test_assistant_offline_answers_from_files_and_engine():
    ev = _events(client.post("/api/assistant", json={"config": {}, "messages": [
        {"role": "user", "content": "Is the plant profitable at the default price?"}]}))
    assert ev[0]["t"] == "meta" and ev[0]["mode"] == "rules" and ev[0]["sources"]
    assert ev[-1]["t"] == "done" and ev[-1]["source"] == "rules" and ev[-1]["unverified"] == []
    text = "".join(e["text"] for e in ev if e["t"] == "delta")
    assert "[E]" in text and "[S1]" in text and "| Engine result [E] |" in text
    # offline what-if goes through the engine (same parser as /api/chat)
    ev = _events(client.post("/api/assistant", json={"config": {}, "messages": [
        {"role": "user", "content": "what if electrolyser capex drops 30%?"}]}))
    sc = [e["data"] for e in ev if e["t"] == "scenario"]
    assert sc and sc[0]["tag"] == "W1" and sc[0]["scenario_cost"] < sc[0]["baseline_cost"]


def test_assistant_rejects_bad_requests():
    assert client.post("/api/assistant", json={"messages": []}).status_code == 400
    assert client.post("/api/assistant", json={"messages": "hi"}).status_code == 400
    assert client.post("/api/assistant", json={"messages": [{"role": "assistant", "content": "x"}]}).status_code == 400
    assert client.post("/api/assistant", json={"config": {"site": "Atlantis"},
                                               "messages": [{"role": "user", "content": "hi"}]}).status_code == 400


def test_assistant_llm_path_tools_citations_and_guard(monkeypatch):
    """Fake transport: round 1 asks for a what-if, round 2 answers. Checks the event stream, the [W1] tag,
    and that an invented number is caught by the guard."""
    calls = []

    def fake(messages, tools=None):
        calls.append({"n_msgs": len(messages), "tools": bool(tools), "evidence": messages[1]["content"]})
        if len(calls) == 1:
            yield "final", {"content": "", "model": "gpt-4o-mini", "tool_calls": [{"id": "c1", "type": "function",
                            "function": {"name": "run_scenario", "arguments": json.dumps({"changes": [
                                {"key": "electrolyser.capex_usd_per_kw", "mode": "pct", "value": -30}], "label": "EL -30%"})}}]}
            return
        tool = json.loads(messages[-1]["content"])
        txt = f"The cost falls to {tool['scenario_cost']:,} {tool['unit']} [W1]. Something else costs 98765 USD [S1]."
        for i in range(0, len(txt), 10):
            yield "delta", txt[i:i + 10]
        yield "final", {"content": txt, "tool_calls": [], "model": "gpt-4o-mini"}

    monkeypatch.setattr(ai, "llm_mode", lambda: "direct")
    monkeypatch.setattr(assistant, "_stream_call", fake)
    ev = list(map(json.loads, assistant.stream({}, [{"role": "user", "content": "what if electrolysers get 30% cheaper?"}])))
    kinds = [e["t"] for e in ev]
    assert kinds[0] == "meta" and "scenario" in kinds and kinds[-1] == "done" and kinds.count("delta") > 3
    assert [e for e in ev if e["t"] == "scenario"][0]["data"]["tag"] == "W1"
    assert ev[-1]["source"] == "llm" and ev[-1]["unverified"] == ["98765"]
    assert calls[0]["tools"] and "[E] Live engine result" in calls[0]["evidence"]


def test_assistant_spend_cap_falls_back_to_rules(monkeypatch):
    monkeypatch.setattr(ai, "llm_mode", lambda: "direct")
    monkeypatch.setattr(assistant, "USD_PER_DAY", 0.0)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-used")
    ev = list(map(json.loads, assistant.stream({}, [{"role": "user", "content": "What drives the cost?"}])))
    assert ev[-1]["t"] == "done" and ev[-1]["source"] == "rules" and "spend limit" in ev[-1]["note"]
    assert "reset" in [e["t"] for e in ev]


def test_assistant_strict_guard_and_mech_evidence():
    ev = {"lcox": 1292.4, "ratio": 12.196, "capex": 5.1007e9, "share": 0.263}
    assert assistant.strict_guard("1,292 USD/t, 12.2x, USD 5.1 bn, 26%", ev) == []
    assert assistant.strict_guard("costs 1,310 or 12.9x or 61803", ev) == ["1,310", "12.9", "61803"]
    e = assistant.evidence(adapter.evaluate({}))
    md = e.get("mech_design")
    if md is not None:   # engine v0.7+: compact ASME summary, not the full block
        assert md["vessels"] and "shell_t_nominal_mm" in md["vessels"][0] and len(json.dumps(md)) < 8000


def test_assistant_verdict_post_check_catches_viability_claims():
    res = adapter.evaluate({})
    vf = assistant.verdict_facts(res)
    # v0.8: the price is break-even + margin, so the authoritative test is break-even vs market
    assert vf["profitable"] is False and any("NOT COMPETITIVE" in x for x in vf["lines"])
    assert any("BREAK-EVEN PRICE" in x for x in vf["lines"])
    assert "verdicts_authoritative" in assistant.evidence(res)
    bad = "The cost is in the lower half of the range. The overall feasibility of the project is maintained, and the project remains viable."
    assert assistant.contradictions(bad, res) == ["The overall feasibility of the project is maintained, and the project remains viable."]
    fix = assistant.post_check(bad, res)
    assert "not viable" in fix and "NOT COMPETITIVE" in fix
    assert assistant.guard(bad + fix, assistant.evidence(res), [], [], "") == []
    ok = "The cost is feasible: inside the published range. The break-even is above the market price, so it is not competitive."
    assert assistant.contradictions(ok, res) == [] and assistant.post_check(ok, res) == ""
    # methanol: break-even below the Methanex posted price, and priced at the MARR break-even so IRR >= MARR: claims allowed
    meoh = adapter.evaluate({"process": "methanol", "breakeven_rate": "marr"})
    assert meoh["profitability"]["marr_decision"] == "accept"
    assert assistant.verdict_facts(meoh)["profitable"] is True and assistant.contradictions(bad, meoh) == []
    h2 = adapter.evaluate({"process": "green_hydrogen"})   # no market price: no verdict either way
    assert assistant.verdict_facts(h2)["profitable"] is None


def test_assistant_explains_reoptimised_design():
    base, new = adapter.scenario({}, [{"key": "electrolyser.capex_usd_per_kw", "mode": "pct", "value": -30}])
    p = assistant._scenario_payload(base, new, "EL -30%", "W1")
    dc = p["design_change"]
    if not dc["changed"]:
        pytest.skip("optimiser kept the same mix for this case")
    assert dc["reoptimised"] and {c["part"] for c in dc["changed"]} & {"solar", "wind", "electrolysers"}
    note = assistant.post_check("The cost falls [W1].", base, [p])
    assert "re-optimised" in note and dc["changed"][0]["part"] in note
    assert assistant.post_check("The engine re-optimised the plant [W1].", base, [p]) == ""
    c0 = dc["changed"][0]
    listed = f"Design adjustments: {c0['part']} from {c0['from']:,} to {c0['to']:,} {c0['unit']}" + "".join(
        f", {c['part']} {c['from']} to {c['to']}" for c in dc["changed"][1:2])
    assert assistant.post_check(listed, base, [p]) == ""     # already explained: no duplicate note
    # a correct "would need a higher price to become viable" is not a viability claim
    assert assistant.contradictions("The project would still need a higher selling price to become viable.", base) == []
    fixed = adapter.scenario({"design": {"mode": "fixed", "pv_ratio": 1.6, "wind_ratio": 1.75}},
                             [{"key": "electrolyser.capex_usd_per_kw", "mode": "pct", "value": -30}])
    assert assistant.design_change(*fixed)["reoptimised"] is False


# ---------------------------------------------------------------- v0.8a audit fixes
def test_v08a_validation_capacity_and_boolean_margin():
    assert client.post("/api/evaluate", json={"margin": True}).status_code == 400
    assert client.post("/api/evaluate", json={"margin": False}).status_code == 400
    assert client.post("/api/evaluate", json={"capacity_tpa": 0}).status_code == 400
    assert client.post("/api/evaluate", json={"process": "methanol", "capacity_tpa": 0}).status_code == 400
    assert client.post("/api/evaluate", json={"capacity_tpa": True}).status_code == 400


def test_v08a_one_verdict_for_factored_and_illustrative_urea():
    meoh = client.post("/api/evaluate", json={"process": "methanol"}).json()
    assert meoh["verdict"]["code"] == "reference" and "Reference only" in meoh["verdict"]["label"]
    assert meoh["market_verdict"]["code"] == "competitive" and meoh["illustrative"] is False
    nh3 = client.post("/api/evaluate", json={}).json()
    assert nh3["verdict"]["code"] in ("feasible", "marginal", "not_feasible", "check")
    urea = client.post("/api/evaluate", json={"process": "urea"}).json()
    assert urea["illustrative"] is True
    assert any("location factor" in x for x in meoh["limitations"])
    assert nh3["pricing"]["waterfall"]["steps"][0]["key"] == "lcox"


def test_v08a_ui_labels_and_gating():
    html = open(os.path.join(STATIC, "index.html"), encoding="utf-8").read()
    js = open(os.path.join(STATIC, "app.js"), encoding="utf-8").read()
    assert "all costs included" not in html + js and ", all costs" not in js
    assert 'id="smPanel" data-cap="renewables"' in html and 'id="wfPanel"' in html
    assert "renderWaterfall" in js and "illustrative" in js