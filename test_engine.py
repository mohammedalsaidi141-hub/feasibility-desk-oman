# -*- coding: utf-8 -*-
"""Engine checks. Run: python -m pytest -q   (uses the cached NASA POWER data; no network)."""
import json
import math

import numpy as np
import pytest

import engine
import feasibility as F
import nasa_power
from processes import PROCESSES

A = engine.load_assumptions()
NH3 = PROCESSES["green_ammonia"]
H2 = PROCESSES["green_hydrogen"]
SITES = F.list_sites()
DUQM = SITES["Duqm (Al Wusta)"]


def _profile(site=DUQM, a=A):
    res = nasa_power.load(site["lat"], site["lon"], 2023, allow_fetch=False)
    return {"pv": engine.pv_output(res, site["lat"], site["lon"], a),
            "wind": engine.wind_output(res["WS50M"], a), "month": res["month"]}, res


PROF, RES = _profile()


# ---------------------------------------------------------------- finance
def test_crf_known_value():
    assert math.isclose(engine.crf(0.07, 25), 0.0858, abs_tol=1e-4)     # textbook table
    assert math.isclose(engine.crf(0.0, 20), 0.05)


def test_crf_annuity_identity():
    # PV of n annual CRF payments on 1 USD at rate i is exactly 1
    i, n = 0.06, 25
    assert math.isclose(sum(engine.crf(i, n) / (1 + i) ** t for t in range(1, n + 1)), 1.0, rel_tol=1e-12)


# ---------------------------------------------------------------- resource
def test_hourly_data_is_a_full_year():
    assert RES["ALLSKY_SFC_SW_DWN"].size == 8760
    assert (RES["ALLSKY_SFC_SW_DWN"] >= 0).all()
    assert set(RES["month"].tolist()) == set(range(12))


def test_solar_timing_matches_irradiance():
    # hours with sun below the horizon carry (almost) no measured irradiance
    cosz, *_ = engine.solar_geometry(RES["doy"], RES["hour_utc"], DUQM["lat"], DUQM["lon"])
    night = cosz < -0.1
    assert RES["ALLSKY_SFC_SW_DWN"][night].max() < 5.0


def test_pv_output_bounds_and_plausible_cf():
    assert PROF["pv"].min() >= 0 and PROF["pv"].max() <= 1.0
    assert 0.18 < PROF["pv"].mean() < 0.32          # tracked PV in Oman, AC per kWp


def test_tracking_beats_fixed_horizontal():
    fixed = engine.pv_output(RES, DUQM["lat"], DUQM["lon"], dict(A, **{"pv.tracking": 0}))
    gain = PROF["pv"].sum() / fixed.sum()
    assert 1.05 < gain < 1.40


def test_wind_curve_bounds_and_monotonic():
    v = np.linspace(0, 30, 301)
    p = engine.wind_output(v / (A["plant.hub_height_m"] / 50.0) ** A["plant.wind_shear_alpha"], A)
    assert p.min() >= 0 and p.max() <= 1 - A["wind.losses"] + 1e-12
    ramp = p[(v >= A["wind.cut_in_ms"]) & (v < A["wind.rated_ms"])]
    assert np.all(np.diff(ramp) >= -1e-12)
    assert p[v >= A["wind.cut_out_ms"] + 0.1].max() == 0


def test_rayleigh_cf_monotonic():
    cfs = [engine.wind_cf_rayleigh(v, A) for v in (4, 6, 8, 10)]
    assert cfs == sorted(cfs)


# ---------------------------------------------------------------- balances
@pytest.mark.parametrize("mode", ["ideal", "battery", "grid"])
def test_mass_balance(mode):
    sim, eco = engine.evaluate_design(PROF, 1800, 600, 1000, A, NH3, mode)
    assert math.isclose(sim["h2"].sum(), sim["r"].sum(), rel_tol=1e-9)        # all H2 converted
    assert math.isclose(eco["h2_t"] / eco["product_t"], 3 * 2.016 / (2 * 17.031), rel_tol=1e-3)
    # buffer never negative if started at its minimum, and never exceeds its size
    level = np.cumsum(sim["h2"] - sim["r"])
    level -= level.min()
    assert level.max() <= sim["buffer_t"] + 1e-6


@pytest.mark.parametrize("mode", ["battery", "grid"])
def test_energy_balance(mode):
    sim, _ = engine.evaluate_design(PROF, 2000, 1000, 1000, A, NH3, mode)
    e_syn = A["synthesis.kwh_per_t_nh3"] / (A["synthesis.h2_t_per_t_nh3"] * 1000)
    loop = sim["r"] * e_syn
    assert (sim["el"] <= 1000 + 1e-9).all()
    assert (sim["el"] <= sim["supply"] + 1e-9).all()
    # annual: electrolyser + loop <= renewable supply + grid (battery only loses energy)
    assert sim["el"].sum() + loop.sum() <= sim["supply"].sum() + sim["grid_mwh"] + 1e-6
    # electrolyser H2 matches its energy
    assert math.isclose(sim["h2"].sum() * A["electrolyser.kwh_per_kg_h2"], sim["el"].sum(), rel_tol=1e-9)


def test_battery_sized_to_leave_nothing_unmet():
    sim, _ = engine.evaluate_design(PROF, 1800, 600, 1000, A, NH3, "battery")
    assert sim["unmet_mwh"] < 1e-3
    assert sim["battery_mwh"] > 0


def test_loop_respects_min_load():
    sim, _ = engine.evaluate_design(PROF, 1800, 600, 1000, A, NH3, "grid")
    m = A["synthesis.min_load_frac"]
    assert sim["r"].min() >= m * sim["S"] * (1 - 1e-6)
    assert sim["r"].max() <= sim["S"] * (1 + 1e-6)


def test_ideal_matches_v01_energy_accounting():
    sim, _ = engine.evaluate_design(PROF, 1800, 600, 1000, A, NH3, "ideal")
    e_syn = A["synthesis.kwh_per_t_nh3"] / (A["synthesis.h2_t_per_t_nh3"] * 1000)
    assert math.isclose(sim["h2"].sum() * (A["electrolyser.kwh_per_kg_h2"] + e_syn), sim["el"].sum(), rel_tol=1e-9)


# ---------------------------------------------------------------- economics
def test_breakdown_sums_to_lcox():
    _, eco = engine.evaluate_design(PROF, 1800, 600, 1000, A, NH3, "battery")
    assert math.isclose(sum(eco["breakdown_per_unit"].values()), eco["lcox"], rel_tol=1e-9)


def test_hydrogen_process_is_cheaper_per_h2_than_ammonia():
    _, e1 = engine.evaluate_design(PROF, 1800, 600, 1000, A, NH3, "battery")
    _, e2 = engine.evaluate_design(PROF, 1800, 600, 1000, A, H2, "battery")
    assert e2["lcox"] < e1["lcox"] / A["synthesis.h2_t_per_t_nh3"]


# ---------------------------------------------------------------- public API
def test_api_contract_keys_and_json():
    r = F.evaluate({"site": "Duqm (Al Wusta)", "design": {"el_mw": 1000, "pv_mw": 1800, "wind_mw": 600}})
    assert r["ok"], r
    for k in ("lcox", "design", "production", "capex_usd", "annual_usd", "breakdown_per_unit", "monthly",
              "sensitivity", "benchmark", "assumptions_used", "flagged_inputs", "data_source", "warnings"):
        assert k in r
    assert len(r["monthly"]) == 12
    assert r["benchmark"]["verdict"] in ("pass", "below_band", "above_band")
    json.dumps(r)                                   # strictly serialisable


def test_api_bad_input_never_raises():
    assert F.evaluate({"site": "Atlantis"})["ok"] is False
    assert F.evaluate({"process": "cold_fusion"})["ok"] is False
    r = F.evaluate({"site": "Duqm (Al Wusta)", "overrides": {"nope.x": 1}, "sensitivity": False,
                    "design": {"pv_mw": 1500, "wind_mw": 0}})
    assert r["ok"] and any("nope.x" in w for w in r["warnings"])


def test_override_moves_result_in_the_right_direction():
    base = {"site": "Duqm (Al Wusta)", "sensitivity": False, "design": {"pv_mw": 1800, "wind_mw": 600}}
    lo = F.evaluate(base)["lcox"]["value"]
    hi = F.evaluate(dict(base, overrides={"electrolyser.capex_usd_per_kw": A["electrolyser.capex_usd_per_kw"] * 1.5}))["lcox"]["value"]
    assert hi > lo


def test_best_site_inside_published_band_and_verdicts_consistent():
    # With sourced 2023 costs, a weak-wind site may legitimately fail the band (that is the
    # tool's job). The best Oman site must land inside IRENA/AEA's 720-1400 USD/t range, and
    # every verdict must agree with its own number.
    band = A["_benchmarks"]["green_ammonia"]
    rs = [F.evaluate({"site": name, "sensitivity": False}) for name in SITES]
    assert all(r["ok"] for r in rs), rs
    best = min(r["lcox"]["value"] for r in rs)
    assert band["low"] <= best <= band["high"], best
    for r in rs:
        v = r["lcox"]["value"]
        expect = "pass" if band["low"] <= v <= band["high"] else ("below_band" if v < band["low"] else "above_band")
        assert r["benchmark"]["verdict"] == expect


# ---------------------------------------------------------------- v0.3 feasibility blocks
FIX = {"site": "Duqm (Al Wusta)", "sensitivity": False, "design": {"el_mw": 1000, "pv_mw": 1800, "wind_mw": 600}}
NO_FRICTION = {"finance.tax_rate": 0, "finance.construction_yr": 0, "finance.first_year_capacity_frac": 1,
               "finance.working_capital_frac": 0, "finance.salvage_frac": 0}


def test_breakeven_price_equals_lcox_without_tax_delay_or_working_capital():
    # same costs, same discounting: the NPV = 0 price must BE the levelised cost
    r = F.evaluate(dict(FIX, overrides=NO_FRICTION, uncertainty=False))
    assert r["ok"], r
    assert math.isclose(r["profitability"]["breakeven_price"], r["lcox"]["value"], rel_tol=1e-6)


def test_npv_irr_payback_consistent():
    r = F.evaluate(dict(FIX, uncertainty=False))
    be = r["profitability"]["breakeven_price"]
    assert be > r["lcox"]["value"]                  # tax, construction delay and WC all cost money
    hi = F.evaluate(dict(FIX, uncertainty=False, finance={"price": be * 1.3}))["profitability"]
    at = F.evaluate(dict(FIX, uncertainty=False, finance={"price": be}))["profitability"]
    lo = F.evaluate(dict(FIX, uncertainty=False, finance={"price": be * 0.7}))["profitability"]
    assert lo["npv_usd"] < 0 < hi["npv_usd"]
    assert abs(at["npv_usd"]) < 1e-6 * at["tci_usd"]
    assert math.isclose(at["irr"], A["plant.wacc"], abs_tol=1e-6)   # IRR = WACC exactly where NPV = 0
    assert hi["irr"] > A["plant.wacc"] and hi["payback_yr"] <= hi["discounted_payback_yr"]
    rows = hi["cash_flows"]
    assert len(rows) == A["finance.construction_yr"] + 1 + A["plant.life_yr"]
    assert math.isclose(sum(x.get("wc", 0) for x in rows), 0.0, abs_tol=1e-3)   # WC invested then recovered
    assert math.isclose(sum(x["capex"] for x in rows), r["capex_total_usd"], rel_tol=1e-12)


def test_named_price_options_are_sourced():
    po = F.price_options("green_ammonia")
    assert po["default"] in {o["id"] for o in po["options"]}
    for o in po["options"]:
        assert o["src"] and not o["src"].upper().startswith(("TODO", "FLAG")) and o["v"] > 0
    assert F.price_options("green_hydrogen")["default"] is None
    h = F.evaluate(dict(FIX, process="green_hydrogen", uncertainty=False))
    assert h["ok"] and h["profitability"]["price"] is None and h["profitability"]["breakeven_price"] > 0
    assert F.evaluate(dict(FIX, finance={"price": "no_such_price"}))["ok"] is False


def test_opex_view_reconciles_with_annual_cost():
    r = F.evaluate(dict(FIX, uncertainty=False))
    o = r["opex"]
    total = o["total_usd_yr"] + o["capital_charge_usd_yr"] + o["replacements_annualised_usd_yr"]
    assert math.isclose(total, sum(r["annual_usd"].values()), rel_tol=1e-9)
    assert o["replacements_annualised_usd_yr"] > 0          # stacks are replaced inside 25 years


def test_capex_estimate_class_band():
    ce = F.evaluate(dict(FIX, uncertainty=False))["capex_estimate"]
    assert ce["class"] == 5
    lo, hi = ce["range_worst_usd"]
    assert lo < ce["range_best_usd"][0] < ce["point_usd"] < ce["range_best_usd"][1] < hi


def test_monte_carlo_deterministic_and_ordered():
    a = F.evaluate(dict(FIX, uncertainty={"n": 200, "seed": 7}))
    b = F.evaluate(dict(FIX, uncertainty={"n": 200, "seed": 7}))
    ua = a["uncertainty"]
    assert ua == b["uncertainty"]
    q = ua["lcox"]
    assert q["min"] <= q["p10"] <= q["p50"] <= q["p90"] <= q["max"]
    assert q["min"] < a["lcox"]["value"] < q["max"]
    assert sum(ua["histogram"]["counts"]) == 200
    assert 0 <= ua["p_in_band"] <= 1 and 0 <= ua["p_npv_positive"] <= 1
    assert set(ua["flagged_ranges"]) <= set(a["flagged_inputs"]) | {"pv.capex_usd_per_kw", "wind.capex_usd_per_kw"}
    assert F.evaluate(dict(FIX, uncertainty={"n": 3}))["ok"] is False


def test_scenarios_move_the_right_way():
    s = F.scenarios(FIX)
    assert s["ok"], s
    row = {x["id"]: x for x in s["rows"]}
    assert row["pessimistic"]["lcox"] > row["base"]["lcox"] > row["outlook_2030"]["lcox"]
    assert row["grey_price"]["lcox"] == row["base"]["lcox"]           # same plant, lower price
    assert row["grey_price"]["npv_usd"] < row["base"]["npv_usd"]
    assert F.scenarios(FIX, ids=["nope"])["ok"] is False
    json.dumps(s)


def test_environment_screen():
    r = F.evaluate(dict(FIX, night_power={"mode": "grid"}, uncertainty=False))
    e = r["environment"]
    grid_t = r["production"]["grid_mwh_yr"] * A["grid.co2_kg_per_mwh"] / 1000
    assert math.isclose(e["co2_avoided_t_yr"], r["production"]["product_t_yr"] * 2.4 - grid_t, rel_tol=1e-9)
    assert math.isclose(e["water_m3_yr"], r["production"]["h2_t_yr"] * A["water.l_per_kg_h2"], rel_tol=1e-9)
    assert any(i["item"] == "H2 buffer inventory" for i in e["items"])


def test_v03_contract_keys():
    r = F.evaluate(dict(FIX, uncertainty={"n": 50}))
    for k in ("opex", "capex_estimate", "profitability", "uncertainty", "environment"):
        assert k in r
    assert r["engine_version"] == "0.3.0"
    json.dumps(r)


# ---------------------------------------------------------------- v0.4 plant-design checks (design_checks.py)
import design_checks as DC  # noqa: E402

_DC_CFG = {"design": {"el_mw": 1000.0, "pv_mw": 1900.0, "wind_mw": 0.0}, "sensitivity": False, "uncertainty": False}


@pytest.fixture(scope="module")
def dc_result():
    r = F.evaluate(_DC_CFG)
    assert r["ok"]
    return r


def test_design_checks_defaults_are_sourced():
    d = A["_design_checks"]
    cs = d["capex_scaling"]
    for k in ("exponent", "fixed_opex_frac", "cepci_reference", "max_capacity_ratio"):
        assert cs[k]["src"], k
    assert cs["reference"]["src"].startswith("NGHC2023") and cs["reference"]["cost_usd"] == 8.4e9
    assert cs["cepci_reference"]["v"] is None            # no CEPCI on file -> nothing invented
    for c in d["capacity_basis"]["references"]:
        assert c["src"]
    assert all(v["src"] for v in d["thermo"].values())
    assert {c["type"] for c in d["constraints"]} == {"internal", "external"}
    # the block must not leak into the engine's parameter list
    assert not any(k.startswith("design_checks.") for k in A["_meta"])


def test_capacity_factor_formula_and_cost_index(dc_result):
    a = engine.load_assumptions()
    x = DC.capex_scaling(dc_result, a, ref_cost_usd=1e9, ref_capacity=100.0, new_capacity=200.0, exponent=0.6)
    assert math.isclose(x["capex_usd"], 1e9 * 2 ** 0.6, rel_tol=1e-12)        # six-tenths rule
    y = DC.capex_scaling(dc_result, a, ref_cost_usd=1e9, ref_capacity=100.0, new_capacity=200.0, exponent=0.6,
                         cepci_ref=600.0, cepci_new=800.0)
    assert math.isclose(y["capex_usd"], x["capex_usd"] * 800 / 600, rel_tol=1e-12) and math.isclose(y["fe"], 800 / 600)
    assert not any("CEPCI" in w for w in y["warnings"])
    z = DC.capex_scaling(dc_result, a, ref_capacity=1.0, new_capacity=50.0)
    assert any("outside" in w for w in z["warnings"])         # ratio 50 > 10: rule not valid


def test_capacity_factor_economics_are_consistent(dc_result):
    a = engine.load_assumptions()
    x = DC.capex_scaling(dc_result, a)
    s, e = x["scaled"], x["engine"]
    assert x["ok"] and x["capacity_ratio"] > 0
    # default basis = the engine's own loop nameplate in t H2/d
    assert math.isclose(x["new_capacity"], dc_result["design"]["synth_capacity_tpa"] * a["synthesis.h2_t_per_t_nh3"] / 365)
    assert math.isclose(s["fixed_opex_usd_yr"], x["fixed_opex_frac"] * s["capex_usd"])
    assert math.isclose(s["variable_opex_usd_yr"], dc_result["opex"]["variable_usd_yr"])
    lc = (s["capex_usd"] * engine.crf(a["plant.wacc"], a["plant.life_yr"]) + s["opex_usd_yr"]) / dc_result["production"]["product_t_yr"]
    assert math.isclose(s["lcox"], lc, rel_tol=1e-12)
    assert e["capex_usd"] == dc_result["capex_total_usd"] and e["lcox"] == dc_result["lcox"]["value"]
    # a higher CAPEX can only lower NPV and raise the break-even price
    hi = DC.capex_scaling(dc_result, a, exponent=0.3)        # ratio < 1 -> smaller exponent = larger cost
    assert hi["capex_usd"] > x["capex_usd"] if x["capacity_ratio"] < 1 else hi["capex_usd"] < x["capex_usd"]
    if s["npv_usd"] is not None:
        assert (hi["scaled"]["npv_usd"] < s["npv_usd"]) == (hi["capex_usd"] > x["capex_usd"])


def test_hand_balance_closes_and_matches_fyp_numbers():
    a = engine.load_assumptions()
    b = DC.balance_check(a, basis_tpd=600)
    st = b["streams_kg_h"]
    assert math.isclose(st["NH3"], 25000.0)
    assert math.isclose(st["H2"], 4440.0)                    # 0.1776 t/t
    assert b["closure_pct"] < 0.01                           # stoichiometric: in = out (MW rounding only)
    rows = {r["id"]: r for r in b["rows"]}
    assert abs(rows["power_el"]["calc"] - 235) < 0.5         # FYP capacity-research: 235 MW at 600 t/d
    assert math.isclose(rows["power_loop"]["calc"], 15.0)    # 0.6 MWh/t x 25 t/h
    assert math.isclose(rows["loop_heat"]["calc"], 25000 / 17.031 * 45.94 / 3600, rel_tol=1e-12)


def test_percentage_difference_against_simulation():
    assert math.isclose(DC.pct_diff(19.90, 19.98), abs(19.90 - 19.98) / 19.98 * 100)   # G10 slide 16 style
    assert DC.pct_diff(1.0, None) is None and DC.pct_diff(1.0, 0) is None
    a = engine.load_assumptions()
    b = DC.balance_check(a, basis_tpd=600, sim={"mass_in": 61000.0, "power_el": 240.0})
    rows = {r["id"]: r for r in b["rows"]}
    assert math.isclose(rows["mass_in"]["pct_diff"], abs(rows["mass_in"]["calc"] - 61000) / 61000 * 100)
    assert rows["mass_out"]["pct_diff"] is None
    assert b["largest_diff"]["id"] in ("mass_in", "power_el")


def test_design_checks_api_and_report_map(dc_result):
    d = F.design_checks(result=dc_result, inputs={"basis_tpd": 600})
    assert d["ok"]
    md = d["report_markdown"]
    for h in ("## 2. Literature review", "## 5. Material and energy balances", "## 6. Preliminary economic",
              "## 10. Cost estimation", "OUT OF TOOL SCOPE"):
        assert h in md
    # numbers in the map are the check outputs, not new ones
    assert f"{d['capacity']['target_t_yr']:,.0f}" in md
    assert len(d["constraints"]["rows"]) == len(A["_design_checks"]["constraints"])
    assert F.design_checks(config={"site": "Nowhere"})["ok"] is False      # never raises


# ---------------------------------------------------------------- v0.5: MARR, sourced H2 buffer, site matrix, simulation import
def test_marr_is_a_sourced_input_and_leaves_lcox_alone():
    m = A["_meta"]["finance.marr"]
    assert m["status"] == "sourced" and "Peters2003 Table 8-1" in m["src"] and m["v"] == 0.16
    base = F.evaluate(dict(FIX, uncertainty=False))
    alt = F.evaluate(dict(FIX, uncertainty=False, overrides={"finance.marr": 0.25}))
    assert alt["lcox"]["value"] == base["lcox"]["value"]                    # WACC sets the LCOx, not MARR
    assert alt["profitability"]["npv_usd"] == base["profitability"]["npv_usd"]


def test_marr_npv_and_decision_rule():
    r = F.evaluate(dict(FIX, uncertainty=False))
    p = r["profitability"]
    assert p["marr"] == A["finance.marr"] and p["marr_decision"] in ("accept", "reject")
    # same cash flows, higher rate -> lower NPV (marr > wacc)
    assert p["marr"] > A["plant.wacc"] and p["npv_marr_usd"] < p["npv_usd"]
    # with MARR = WACC the two NPVs are identical
    same = F.evaluate(dict(FIX, uncertainty=False, overrides={"finance.marr": A["plant.wacc"]}))["profitability"]
    assert math.isclose(same["npv_marr_usd"], same["npv_usd"], rel_tol=1e-12)
    # at the MARR break-even price NPV at MARR ~ 0 and IRR ~ MARR; above it -> accept, below -> reject
    be = p["breakeven_price_marr"]
    assert be > p["breakeven_price"]
    at = F.evaluate(dict(FIX, uncertainty=False, finance={"price": be}))["profitability"]
    assert abs(at["npv_marr_usd"]) < 1e-6 * at["tci_usd"] and math.isclose(at["irr"], p["marr"], abs_tol=1e-6)
    hi = F.evaluate(dict(FIX, uncertainty=False, finance={"price": be * 1.05}))["profitability"]
    lo = F.evaluate(dict(FIX, uncertainty=False, finance={"price": be * 0.95}))["profitability"]
    assert hi["marr_decision"] == "accept" and hi["irr"] >= hi["marr"] and hi["npv_marr_usd"] > 0
    assert lo["marr_decision"] == "reject" and lo["npv_marr_usd"] < 0
    s = F.scenarios(FIX)
    assert all(x["marr"] == A["finance.marr"] and x["marr_decision"] in ("accept", "reject") for x in s["rows"])


def test_h2_buffer_cost_is_sourced_now():
    for k in ("storage.h2_buffer_usd_per_kg", "storage.h2_buffer_opex_frac"):
        assert A["_meta"][k]["status"] == "sourced", k
    assert A["storage.h2_buffer_usd_per_kg"] == 516 and "Papadias2021 Table 5" in A["_meta"]["storage.h2_buffer_usd_per_kg"]["src"]
    assert math.isclose(A["storage.h2_buffer_opex_frac"], 577285 / (516 * 500000), abs_tol=5e-5)   # Table 2 / Table 5
    u = A["_uncertainty"]["storage.h2_buffer_usd_per_kg"]
    assert u["low"] < A["storage.h2_buffer_usd_per_kg"] < u["high"] and not u["src"].upper().startswith("FLAG")
    r = F.evaluate(dict(FIX, uncertainty={"n": 20}))
    assert "storage.h2_buffer_usd_per_kg" not in r["flagged_inputs"]
    assert "storage.h2_buffer_usd_per_kg" not in r["uncertainty"]["flagged_ranges"]
    cs = A["_design_checks"]["capex_scaling"]["cepci_annual"]
    assert cs["v"]["2023"] == 797.9 and cs["v"]["2019"] == 607.5 and cs["src"].startswith("CE2024cepci")


SITE_LCOX = {"Duqm (Al Wusta)": 1326.0, "Thumrait (Dhofar, inland)": 1050.0, "Masirah Island": 1489.0, "Salalah (Dhofar)": 1753.0}


def test_site_matrix_defaults_formula_and_sources():
    m = F.site_matrix(SITE_LCOX)
    assert m["ok"], m
    assert set(m["ranking"]) == set(SITE_LCOX) and len(m["rows"]) == 4
    ids = [f["id"] for f in m["factors"]]
    assert ids[0] == "lcoa" and len(ids) == 8
    for r in m["rows"]:
        tot = sum(f["weight"] * c["score"] for f, c in zip(m["factors"], r["cells"])) / sum(f["weight"] for f in m["factors"])
        assert math.isclose(r["weighted_total"], tot, rel_tol=1e-12)
        lc = r["cells"][0]
        assert math.isclose(lc["score"], 5 - 4 * (SITE_LCOX[r["site"]] - 1050) / (1753 - 1050))
        assert all(1 <= c["score"] <= 5 for c in r["cells"])
    totals = [r["weighted_total"] for r in sorted(m["rows"], key=lambda r: r["rank"])]
    assert totals == sorted(totals, reverse=True)
    for f in m["facts"]:                                  # every fact carries a source, a year key and a verified flag
        assert f["src"] and "year" in f and isinstance(f["verified"], bool) and f["fact"]
    assert set(m["unverified_facts"]) == {f["id"] for f in m["facts"] if not f["verified"]}
    for r in m["rows"]:                                   # a 'sourced' cell has at least one verified fact behind it
        for c in r["cells"][1:]:
            fv = [f for f in m["facts"] if f["id"] in c["facts"] and f["verified"]]
            assert (c["status"] == "sourced") == bool(fv)
    assert not any(k.startswith("site_factors.") for k in A["_meta"])     # not an engine parameter


def test_site_matrix_user_weights_and_scores():
    only_cost = F.site_matrix(SITE_LCOX, weights={k: 0 for k in ("land", "port", "water", "grid", "industry", "climate", "community")})
    assert only_cost["ranking"] == sorted(SITE_LCOX, key=SITE_LCOX.get)          # weight on LCOA only = cost ranking
    up = F.site_matrix(SITE_LCOX, scores={"Masirah Island": {"port": 5}})
    row = {r["site"]: r for r in up["rows"]}["Masirah Island"]
    cell = [c for c in row["cells"] if c["factor"] == "port"][0]
    assert cell["score"] == 5 and cell["user"] and cell["default"] == 1
    assert F.site_matrix(SITE_LCOX, scores={"Masirah Island": {"port": 9}})["ok"] is False
    assert F.site_matrix(SITE_LCOX, weights={k["id"]: 0 for k in up["factors"]})["ok"] is False
    assert F.site_matrix({"Atlantis": 1.0})["ok"] is False
    no_cost = F.site_matrix(None)
    assert no_cost["ok"] and "lcoa" not in [f["id"] for f in no_cost["factors"]]
    json.dumps(up)


def _sim(csv_text, name="hysys.csv", mapping=None):
    return F.parse_simulation(csv_text.encode("utf-8"), name, mapping)


HYSYS_CSV = """Name,Water Feed,N2 Feed,H2 to loop,NH3 Product,O2 Vent,Recycle
Vapour Fraction,0,1,1,0,1,1
Temperature [C],25,25,40,-33,40,30
Mass Flow [kg/h],"39,960",20550,4440,25010,35500,90000
Heat Flow [kJ/h],-6.3e8,1e5,2e5,-1e8,1e5,3e5

Name,Q-Electrolyser,K-100,K-101,P-100,Q-Reactor
Power [kW],236000,9000,5500,120,
Heat Flow [kJ/h],,,,,-67000000
"""


def test_sim_import_handover_zip_key_results():
    """2026-11-11: the FYP HYSYS hand-over is a zip of CSVs; key_results.csv (result,value,unit) is the
    summary and must win over the stream table (no double counting); sub-totals, totals, duties and the
    electrolyser reaction enthalpy are never taken as power."""
    import io, zipfile
    import sim_import as S
    kr = ("result,value,unit\n"
          "Liquid ammonia made (stream NH3-MP),601.2,t/d\n"
          "of which direct to storage (NH3-PRODUCT),559.2,t/d\n"
          "Hydrogen feed,4560.2,kg/h\n"
          "Nitrogen feed (with 0.1 % Ar),21146.7,kg/h\n"
          "Water consumed by electrolysis,40750.2,kg/h\n"
          "Oxygen by-product,36190.0,kg/h\n"
          "Total electrical power,254.7,MW\n"
          "Electrolyser power,240.8,MW\n"
          "Loop + ASU + compression + refrigeration power,13.9,MW\n"
          "Electrolyser reaction enthalpy (Q-ELY-REACTION),178.6,MW\n"
          "Chiller duty (Q-CHILLER),9.9,MW\n")
    st = "stream,T_C,P_kPa,kg_h\nDM-WATER,80,3000,40750.2\nN2-ASU,25,100,21146.7\nH2-MAKEUP,40,2990,4560.2\n"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("Case/data/stream_table_all.csv", st)
        z.writestr("Case/data/key_results.csv", kr)
    v = S.parse(buf.getvalue(), "case.zip")["values"]
    assert math.isclose(v["mass_in"], 40750.2 + 21146.7)
    assert math.isclose(v["mass_out"], 601.2 * 1000 / 24 + 36190.0)
    assert math.isclose(v["h2"], 4560.2)
    assert math.isclose(v["power_el"], 240.8) and math.isclose(v["power_loop"], 13.9)
    # the column layout alone (stream table with a kg_h header) is also readable
    s = S.parse(st.encode(), "stream_table_all.csv")
    assert any(i["stream"] == "DM-WATER" and math.isclose(i["value"], 40750.2) for i in s["items"])


def test_sim_import_hysys_style_csv_auto_mapping():
    s = _sim(HYSYS_CSV)
    assert s["ok"], s
    v = s["values"]
    assert math.isclose(v["mass_in"], 39960 + 20550) and math.isclose(v["mass_out"], 25010 + 35500)
    assert v["h2"] == 4440 and math.isclose(v["power_el"], 236.0)
    assert math.isclose(v["power_loop"], (9000 + 5500 + 120) / 1000)
    assert math.isclose(v["loop_heat"], 67000000 / 3.6e6)                     # kJ/h -> MW, sign ignored
    m = {r["key"]: r for r in s["mapping"]}
    assert not any("Recycle" in x for x in m["mass_in"]["items"] + m["mass_out"]["items"])
    assert all(r["status"] in ("auto", "check") for r in s["mapping"])
    # material-stream enthalpy ("Heat Flow" of Water Feed) is never mapped as a duty
    assert not any("Water Feed|energy" in x for r in s["mapping"] for x in r["items"])
    # the user corrects one mapping: power_loop = only the two compressors
    k = [i["id"] for i in s["items"] if i["stream"] in ("K-100", "K-101") and i["kind"] == "energy"]
    s2 = _sim(HYSYS_CSV, mapping={"power_loop": k})
    m2 = {r["key"]: r for r in s2["mapping"]}
    assert math.isclose(m2["power_loop"]["value"], 14.5) and m2["power_loop"]["status"] == "user"
    assert m2["mass_in"]["status"] == m["mass_in"]["status"]                  # the others stay automatic
    # mapping a mass stream to an energy value is refused
    bad = [i["id"] for i in s["items"] if i["kind"] == "mass"][:1]
    assert _sim(HYSYS_CSV, mapping={"power_el": bad})["ok"] is False
    assert _sim(HYSYS_CSV, mapping={"power_el": ["nope"]})["ok"] is False


def test_sim_import_template_units_and_roundtrip():
    t = F.simulation_template()
    assert t.splitlines()[3] == "key,value,unit,description" and all(k in t for k in ("mass_in", "loop_heat"))
    filled = t.replace("mass_in,,kg/h", "mass_in,1453.7,t/d").replace("power_el,,MW", "power_el,236000,kW") \
              .replace("loop_heat,,MW", "loop_heat,6.7e7,kJ/h")
    s = _sim(filled, "template.csv")
    assert s["ok"] and s["format"] == "template", s
    assert math.isclose(s["values"]["mass_in"], 1453.7 * 1000 / 24) and math.isclose(s["values"]["power_el"], 236.0)
    assert math.isclose(s["values"]["loop_heat"], 6.7e7 / 3.6e6)
    assert "h2" not in s["values"] and {r["key"]: r for r in s["mapping"]}["h2"]["status"] == "missing"
    assert _sim(t.replace("mass_in,,kg/h", "mass_in,5,furlongs"), "t.csv")["ok"] is False
    # values feed the hand-calculation check unchanged
    b = DC.balance_check(engine.load_assumptions(), basis_tpd=600, sim=s["values"])
    assert {r["id"]: r for r in b["rows"]}["power_el"]["sim"] == s["values"]["power_el"]


def test_sim_import_xlsx_units_in_own_column_and_transposed_table():
    import io
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Material Streams"
    for row in [["", "", "Feed water", "Nitrogen", "Hydrogen to synthesis", "Ammonia product", "Oxygen"],
                ["Mass Flow", "kg/s", 11.1, 5.708, 1.2333, 6.944, 9.861]]:
        ws.append(row)
    es = wb.create_sheet("Energy Streams")
    for row in [["Stream", "Power (MW)", "Duty (GJ/h)"],
                ["Electrolyser stack power", 235.0, None], ["Syngas compressor K-1", 12.0, None],
                ["ASU", 3.0, None], ["Converter R-100", None, 67.0]]:
        es.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    s = F.parse_simulation(buf.getvalue(), "export.xlsx")
    assert s["ok"], s
    v = s["values"]
    assert math.isclose(v["mass_in"], (11.1 + 5.708) * 3600) and math.isclose(v["h2"], 1.2333 * 3600)
    assert math.isclose(v["power_el"], 235.0) and math.isclose(v["power_loop"], 15.0)
    assert math.isclose(v["loop_heat"], 67.0 / 3.6)
    assert set(s["sheets"]) == {"Material Streams", "Energy Streams"}


def test_sim_import_rejects_unreadable_files():
    assert _sim("just,some\nwords,here\n")["ok"] is False
    assert F.parse_simulation(b"", "x.csv")["ok"] is False
    assert F.parse_simulation(b"%PDF-1.4", "x.pdf")["ok"] is False
    s = _sim("Name,Water,N2\nMass Flow,100,50\n")                              # no unit -> assumed kg/h, warned
    assert s["ok"] and s["values"]["mass_in"] == 150 and any("assumed" in w for w in s["warnings"])


def test_design_checks_report_has_site_matrix_and_marr(dc_result):
    d = F.design_checks(result=dc_result, site_lcox=SITE_LCOX, site_inputs={"weights": {"lcoa": 2}})
    assert d["ok"], d
    md = d["report_markdown"]
    assert "site-factor matrix" in md and "**Weighted total**" in md and "Investment decision at MARR" in md
    assert d["site_matrix"]["factors"][0]["weight"] == 2
    assert "Decision (IRR vs MARR)" in md
    assert "site_matrix" not in F.design_checks(result=dc_result)                # optional, backward compatible


# ---------------------------------------------------------------- v0.6: textbook economics block (economics.py)
_EC = None


def _ec(**kw):
    global _EC
    if not kw and _EC is not None:
        return _EC
    r = F.evaluate(dict(FIX, uncertainty=False, **kw))
    assert r["ok"], r
    if not kw:
        _EC = r
    return r


def test_economics_block_present_and_existing_keys_unchanged():
    r = _ec()
    off = F.evaluate(dict(FIX, uncertainty=False, economics=False))
    assert off["ok"] and off["economics"] is None
    for k in ("lcox", "capex_total_usd", "annual_usd", "opex"):
        assert r[k] == off[k], k                                           # the block changes nothing else
    assert r["profitability"]["npv_usd"] == off["profitability"]["npv_usd"]
    e = r["economics"]
    for k in ("total_product_cost", "income", "breakeven_chart", "fci_breakdown", "o2_credit", "metrics"):
        assert k in e
    json.dumps(r)


def test_tpc_items_sum_to_total():
    t = _ec()["economics"]["total_product_cost"]
    keys = [i["key"] for i in t["items"]]
    for k in ("raw_materials", "utilities", "operating_labour", "supervision", "maintenance_process", "om_power_blocks",
              "replacements", "operating_supplies",
              "lab_charges", "royalties", "depreciation", "local_taxes", "insurance", "plant_overhead",
              "administration", "distribution_selling", "rnd"):
        assert k in keys, k
    assert math.isclose(sum(i["usd_yr"] for i in t["items"]), t["total"], rel_tol=1e-12)
    assert math.isclose(t["manufacturing_cost"] + t["general_expenses"], t["total"], rel_tol=1e-12)
    assert math.isclose(t["direct_production_usd_yr"] + t["fixed_charges_usd_yr"] + t["plant_overhead_usd_yr"],
                        t["manufacturing_cost"], rel_tol=1e-12)
    it = {i["key"]: i for i in t["items"]}
    assert all(i["src"] for i in t["items"])
    # chemical-plant factors only on the process FCI (no PV / wind / battery), and nothing is a % of TPC
    fs = t["fci_split"]
    cx = _ec()["capex_usd"]
    assert math.isclose(fs["process_fci_usd"], sum(v for k, v in cx.items() if k not in ("PV", "Wind", "Battery")))
    for k, fk in (("royalties", "economics.royalties_frac_fci"), ("insurance", "economics.insurance_frac_fci"),
                  ("local_taxes", "economics.local_tax_frac_fci")):
        # v0.8a: the H2 buffer is left out of the FCI factors (its sourced O&M already covers tax, insurance, labour)
        assert math.isclose(fs["factor_fci_usd"], fs["process_fci_usd"] - cx.get("H2 buffer", 0.0))
        assert math.isclose(it[k]["usd_yr"], A[fk] * fs["factor_fci_usd"], abs_tol=1e-6), k
    base = sum(i["usd_yr"] for i in t["items"] if i["group"] != "general" and i["key"] not in ("depreciation", "om_power_blocks"))
    assert math.isclose(it["distribution_selling"]["usd_yr"], A["economics.distribution_frac_tpc"] * base)
    assert math.isclose(it["om_power_blocks"]["usd_yr"], sum(v for k, v in _ec()["opex"]["items_usd_yr"].items()
                                                            if k in ("PV O&M", "Wind O&M", "Battery O&M")))
    lab = t["labour"]                                                     # Alkhayat-Gerrard correlation, rounded up
    assert math.isclose(lab["n_ol_per_shift"], math.sqrt(6.29 + 0.23 * A["economics.n_np_green_ammonia"]))
    assert lab["operators"] == math.ceil(lab["positions"] * 4.5)
    c = t["turton_com_d"]["inputs"]
    assert math.isclose(t["turton_com_d"]["value_usd_yr"], 0.18 * c["fci"] + 2.73 * c["c_ol"] + 1.23 * (c["c_ut"] + c["c_wt"] + c["c_rm"]))


@pytest.mark.parametrize("site", ["Duqm (Al Wusta)", "Thumrait (Dhofar, inland)", "Salalah (Dhofar)"])
def test_tpc_reconciles_with_lcox_and_sits_in_a_sane_band(site):
    r = F.evaluate({"site": site, "sensitivity": False, "uncertainty": False})       # optimised default plant
    assert r["ok"], r
    t = r["economics"]["total_product_cost"]
    rc = t["reconciliation"]
    P = r["production"]["product_t_yr"]
    # exact: TPC - LCOx x output = sum of the explained differences, line by line
    assert math.isclose(t["total"] - r["lcox"]["value"] * P, sum(l["diff_usd_yr"] for l in rc["lines"]), rel_tol=1e-9)
    assert math.isclose(rc["lcox_usd_per_t"], r["lcox"]["value"], rel_tol=1e-12)
    # capital-recovery basis: same costs as the LCOx + textbook items on the process section only. Sinnott 2005
    # p.261: general overheads, R&D and sales add ~20-30% to direct production cost -> allow up to +40%.
    assert 1.0 < rc["ratio_tpc_crf_to_lcox"] < 1.40, rc["ratio_tpc_crf_to_lcox"]
    # depreciation-year view: the capital term rises from CRF(7.5%, 25 yr) = 0.090 to 1/7 = 0.143 of FCI (x1.59) on a
    # capital share of ~3/4 of LCOx -> about +45%, plus the textbook items -> below 2x LCOx
    assert 1.0 < rc["ratio_tpc_to_lcox"] < 2.0, rc["ratio_tpc_to_lcox"]


def test_cash_flow_table_npv_equals_profitability():
    r = _ec()
    inc = r["economics"]["income"]
    p = r["profitability"]
    assert inc["npv_matches_profitability"] is True
    assert math.isclose(inc["npv_usd"], p["npv_usd"], rel_tol=1e-9)
    tab = inc["cash_flow_table"]
    assert len(tab) == len(p["cash_flows"])
    for a_, b_ in zip(tab, p["cash_flows"]):
        assert math.isclose(a_["cash_flow"], b_["cash_flow"], rel_tol=1e-12, abs_tol=1e-6)
    assert math.isclose(sum(x["discounted_cf"] for x in tab), p["npv_usd"], rel_tol=1e-9)
    for x in tab:
        if x["phase"] == "operation":
            assert math.isclose(x["net_profit"] + x["depreciation"] - x["cash_flow"] - x["wc"] + x["salvage"], 0.0, abs_tol=1e-3)
    assert math.isclose(inc["gross_profit"], inc["total_revenue"] - inc["total_product_cost"])
    assert math.isclose(inc["net_profit"], inc["gross_profit"] - inc["tax"])
    assert inc["npv_with_full_tpc_usd"] < inc["npv_usd"]                  # textbook items only add cost


def test_breakeven_chart_tr_equals_tc_at_bep():
    r = _ec(finance={"price": 2500.0})
    b = r["economics"]["breakeven_chart"]
    q = b["breakeven_output_t_yr"]
    assert math.isclose(q, r["profitability"]["breakeven_output_t_yr"], rel_tol=1e-12)
    assert math.isclose(b["revenue_usd_per_t"] * q, b["fixed_charges_usd_yr"] + b["variable_cost_usd_per_t"] * q, rel_tol=1e-12)
    assert math.isclose(b["breakeven_operating_rate"], q / b["capacity_t_yr"])
    s = b["series"]
    assert s[0]["output_t_yr"] == 0 and s[0]["tr_usd_yr"] == 0 and math.isclose(s[0]["tc_usd_yr"], b["fixed_charges_usd_yr"])
    assert math.isclose(s[-1]["output_t_yr"], b["capacity_t_yr"])
    assert math.isclose(sum(b["fixed_charges_parts"].values()), b["fixed_charges_usd_yr"], rel_tol=1e-12)


def test_fci_breakdown_sums_and_reconciles():
    r = _ec()
    f = r["economics"]["fci_breakdown"]
    fci = r["capex_total_usd"]
    assert math.isclose(sum(i["usd"] for i in f["items"]), fci, rel_tol=1e-12)
    assert math.isclose(f["direct_usd"] + f["indirect_usd"], fci, rel_tol=1e-12)
    assert math.isclose(f["isbl_usd"] + f["osbl_usd"], f["direct_usd"], rel_tol=1e-12)
    assert math.isclose(f["tci_usd"], r["profitability"]["tci_usd"], rel_tol=1e-12) and f["tci_matches_profitability"]
    c = f["contingency"]
    assert c["inside_capex"] and c["meets_minimum"] and c["frac_of_direct"] >= 0.10
    assert math.isclose(f["tci_with_startup_usd"], f["tci_usd"] + A["economics.startup_frac_fci"] * fci)


def test_o2_credit_default_off_and_flagged():
    r = _ec()
    o = r["economics"]["o2_credit"]
    assert o["enabled"] is False and o["credit_usd_yr"] == 0
    assert math.isclose(o["o2_t_yr"], r["production"]["h2_t_yr"] * 0.5 * 31.998 / 2.016, rel_tol=1e-3)
    assert "economics.o2_price_usd_per_t" in r["flagged_inputs"]
    on = _ec(economics={"o2_credit": True}, overrides={"economics.o2_price_usd_per_t": 50.0})
    o2 = on["economics"]["o2_credit"]
    assert o2["enabled"] and math.isclose(o2["credit_usd_yr"], o2["o2_t_yr"] * 50.0)
    assert on["economics"]["income"]["npv_usd"] > r["economics"]["income"]["npv_usd"]
    assert on["lcox"] == r["lcox"]                                        # revenue only, the cost is unchanged


def test_pvr_eaw_and_depreciation_methods():
    r = _ec(finance={"price": 2500.0})
    m = r["economics"]["metrics"]
    assert math.isclose(m["pv_inflows_usd"] - m["pv_investment_usd"], m["npv_usd"], rel_tol=1e-9)
    assert math.isclose(m["pvr"], m["pv_inflows_usd"] / m["pv_investment_usd"])
    assert math.isclose(m["eaw_usd_yr"], m["npv_usd"] * engine.crf(A["plant.wacc"], m["horizon_yr"]))
    d = m["depreciation"]["methods"]
    assert math.isclose(sum(d["macrs7"]["schedule"]), 1.0, abs_tol=1e-9)
    assert math.isclose(d["straight_line"]["npv_usd"], r["profitability"]["npv_usd"], rel_tol=1e-9)
    # MACRS front-loads the write-off; with no loss carry-forward the part falling in the year-1 ramp loss is
    # lost, so the sign of the NPV change depends on the case - only check that the methods differ
    assert d["macrs7"]["npv_usd"] != d["straight_line"]["npv_usd"]
    mac = _ec(finance={"price": 2500.0}, economics={"depreciation": "macrs7"})["economics"]
    assert math.isclose(mac["income"]["npv_usd"], d["macrs7"]["npv_usd"], rel_tol=1e-12)
    assert math.isclose(sum(x["depreciation"] for x in mac["income"]["cash_flow_table"]), r["capex_total_usd"], rel_tol=1e-9)
    assert F.evaluate(dict(FIX, uncertainty=False, economics={"depreciation": "sum_of_digits"}))["ok"] is False


def test_economics_without_price_hydrogen():
    h = F.evaluate(dict(FIX, process="green_hydrogen", uncertainty=False))
    e = h["economics"]
    assert e["total_product_cost"]["total"] > 0 and e["income"] is None and e["breakeven_chart"] is None


def test_new_sites_and_process_lists():
    s = F.list_sites()
    assert len(s) == 6
    for n in ("Sohar (Al Batinah North)", "Sur (South Ash Sharqiyah)"):
        assert s[n]["gwa_ws100_ms"] and nasa_power.load(s[n]["lat"], s[n]["lon"], 2023, allow_fetch=False)
    assert set(F.sites_for("green_ammonia")) == set(s)
    assert F.sites_for("green_hydrogen") == ["Duqm (Al Wusta)", "Sohar (Al Batinah North)",
                                             "Thumrait (Dhofar, inland)", "Salalah (Dhofar)"]
    with pytest.raises(ValueError):
        F.sites_for("methanol")


def test_site_matrix_skips_unscored_new_sites():
    lc = dict(SITE_LCOX, **{"Sohar (Al Batinah North)": 2000.0, "Sur (South Ash Sharqiyah)": 1300.0})
    m = F.site_matrix(lc)
    assert m["ok"], m
    assert set(m["not_scored"]) == {"Sohar (Al Batinah North)", "Sur (South Ash Sharqiyah)"}
    assert set(m["ranking"]) == set(SITE_LCOX)
