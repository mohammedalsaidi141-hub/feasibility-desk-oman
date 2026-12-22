# -*- coding: utf-8 -*-
"""v0.8 tests: general product, break-even + margin pricing, taxes and VAT (PRD-v0.8-general.md section 5).

    python -m pytest -q test_v08.py
"""
import math
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "app"))

import feasibility as F  # noqa: E402

# ------------------------------------------------------------------ regression pin (v0.7, before any v0.8 change)
# Values read from the v0.7 code on 2026-11-24 (engine default config and the app's default plant).
V07_LCOA_ENGINE_DEFAULT = 1291.948806717532     # F.evaluate(F.default_config()) -> lcox, USD/t NH3
V07_LCOA_APP_DEFAULT = 1291.9488069459212       # adapter.evaluate({}) -> lcox (175,200 t/yr, Duqm, 2023)
V07_LCOH_APP_DEFAULT = 4880.783463574798        # adapter.evaluate({"process": "green_hydrogen"}) -> lcox, USD/t H2


def test_green_ammonia_lcoa_identical_to_v07():
    r = F.evaluate(F.default_config())
    assert r["ok"], r.get("error")
    assert math.isclose(r["lcox"]["value"], V07_LCOA_ENGINE_DEFAULT, rel_tol=1e-12)


def test_app_default_lcoa_and_lcoh_identical_to_v07():
    import adapter
    assert math.isclose(adapter.evaluate({})["lcox"], V07_LCOA_APP_DEFAULT, rel_tol=1e-12)
    assert math.isclose(adapter.evaluate({"process": "green_hydrogen"})["lcox"], V07_LCOH_APP_DEFAULT, rel_tol=1e-12)


# ------------------------------------------------------------------ helpers
import factored  # noqa: E402
import finance  # noqa: E402

FIX = {"site": "Duqm (Al Wusta)", "sensitivity": False, "uncertainty": False, "mech_design": False,
       "design": {"el_mw": 1000, "pv_mw": 1800, "wind_mw": 600}}
NO_FRICTION = {"finance.tax_rate": 0, "finance.construction_yr": 0, "finance.first_year_capacity_frac": 1,
               "finance.working_capital_frac": 0, "finance.salvage_frac": 0}
PRESETS = ["green_ammonia", "green_hydrogen", "methanol", "urea", "custom"]


def _cfg(pid, margin=0.2, taxes=None, overrides=None, **kw):
    if factored.load_products()[pid]["engine"] == "ptx":
        c = dict(FIX, process=pid)
    else:
        c = {"process": pid, "site": "Duqm (Al Wusta)", "sensitivity": False,
             "design": {"capacity_tpa": factored.load_products()[pid]["default_capacity"]}}
    c["finance"] = {"margin": margin, "taxes": taxes or {}}
    c["overrides"] = overrides or {}
    c.update(kw)
    return c


_CACHE = {}


def _ev(pid, **kw):
    key = (pid, repr(sorted(kw.items())))
    if key not in _CACHE:
        r = F.evaluate(_cfg(pid, **kw))
        assert r["ok"], r.get("error")
        _CACHE[key] = r
    return _CACHE[key]


# ------------------------------------------------------------------ break-even and margin
@pytest.mark.parametrize("pid", PRESETS)
def test_npv_at_breakeven_is_zero_for_every_preset(pid):
    r = _ev(pid, margin=0.0)
    pr, p = r["pricing"], r["profitability"]
    # margin 0 -> the selling price is the break-even rounded UP to the cent, so NPV is ~0 and never negative
    assert pr["price"] >= pr["breakeven_price"] and pr["price"] - pr["breakeven_price"] <= 0.0100001
    tci = p["tci_usd"]
    assert -1e-6 * tci <= p["npv_usd"] <= 0.011 * r["production"]["product_t_yr"] * 20
    # profitability is on the same full basis as the break-even
    assert p["basis"] == "full" and math.isclose(p["breakeven_price"], pr["breakeven_price"], rel_tol=1e-9)


@pytest.mark.parametrize("m", [0.0, 0.001, 0.137, 0.2, 0.5, 1.0, 2.0])
def test_price_never_below_breakeven(m):
    for pid in ("methanol", "green_ammonia"):
        pr = _ev(pid, margin=m)["pricing"]
        assert pr["price"] >= pr["breakeven_price"]
        assert pr["price"] == pytest.approx(pr["breakeven_price"] * (1 + m), abs=0.0100001)


def test_selling_price_rounds_up_and_rejects_negative_margin():
    assert finance.selling_price(100.001, 0.0) == 100.01
    assert finance.selling_price(100.0, 0.2) == 120.0
    for be in (0.0, 1e-9, 123.456789, 9999.99999):
        for m in (0.0, 0.05, 0.333):
            assert finance.selling_price(be, m) >= be
    with pytest.raises(ValueError):
        finance.selling_price(100.0, -0.01)
    c = _cfg("methanol", margin=-0.1)
    assert F.evaluate(c)["ok"] is False


@pytest.mark.parametrize("pid", PRESETS)
def test_full_tpc_breakeven_above_engine_breakeven(pid):
    pr = _ev(pid)["pricing"]
    assert pr["breakeven_price"] > pr["breakeven_price_engine"] > 0
    assert pr["tpc_added_usd_yr"] > 0


def test_engine_breakeven_unchanged_from_v07():
    # the v0.7 engine-basis break-even (engine running costs only) is still reported and still solves NPV = 0
    c = dict(FIX, process="green_ammonia", finance={"price": None})
    old = F.evaluate(c)["profitability"]["breakeven_price"]
    new = _ev("green_ammonia")["pricing"]["breakeven_price_engine"]
    assert math.isclose(old, new, rel_tol=1e-9)


def test_marr_breakeven_option():
    w = _ev("methanol")["pricing"]
    assert w["breakeven_rate"] == "wacc"
    c = _cfg("methanol")
    c["finance"]["breakeven_rate"] = "marr"
    r = F.evaluate(c)
    assert r["ok"] and r["pricing"]["breakeven_rate"] == "marr"
    assert r["pricing"]["breakeven_price"] > w["breakeven_price"]          # MARR 16% > WACC 7.5%
    assert math.isclose(r["pricing"]["breakeven_price_wacc"], w["breakeven_price"], rel_tol=1e-9)


# ------------------------------------------------------------------ by-product credits (fixes the O2 credit bug)
def test_byproduct_credit_lowers_the_breakeven_factored():
    base = factored.validate_custom({"name": "Test", "raw_materials": [{"name": "Feed", "qty": 1.2, "price": 200}],
                                     "capex": {"method": "fci", "fci_usd": 2e8}, "n_np": 6})
    with_byp = dict(base, byproducts=[{"name": "Steam", "qty": 2.0, "unit": "t", "price": 15, "price_unit": "USD/t",
                                       "qty_src": "user input", "price_src": "user input"}])
    r0 = F.evaluate(dict(_cfg("custom"), product=base))
    r1 = F.evaluate(dict(_cfg("custom"), product=with_byp))
    assert r0["ok"] and r1["ok"]
    assert r1["pricing"]["byproduct_credit_usd_per_t"] == pytest.approx(30.0)
    assert r1["pricing"]["breakeven_price"] < r0["pricing"]["breakeven_price"]
    # the credit is revenue in the cash flows: the break-even falls by about the credit (tax-neutral at the margin)
    assert r0["pricing"]["breakeven_price"] - r1["pricing"]["breakeven_price"] == pytest.approx(30.0, rel=0.05)


def test_o2_credit_enters_the_breakeven():
    off = _ev("green_ammonia", economics={"o2_credit": False}, overrides={"economics.o2_price_usd_per_t": 50.0})
    on = _ev("green_ammonia", economics={"o2_credit": True}, overrides={"economics.o2_price_usd_per_t": 50.0})
    assert on["pricing"]["byproduct_credit_usd_yr"] > 0
    assert on["pricing"]["breakeven_price"] < off["pricing"]["breakeven_price"]
    # LCOx itself never includes the credit (unchanged definition)
    assert on["lcox"]["value"] == off["lcox"]["value"]


# ------------------------------------------------------------------ taxes and VAT
def test_recoverable_input_vat_leaves_breakeven_unchanged():
    a = _ev("methanol")["pricing"]
    b = _ev("methanol", taxes={"input_vat_recoverable": True})["pricing"]
    assert a["breakeven_price"] == b["breakeven_price"]


def test_non_recoverable_input_vat_raises_breakeven():
    a = _ev("methanol")["pricing"]
    b = _ev("methanol", taxes={"input_vat_recoverable": False})["pricing"]
    assert b["breakeven_price"] > a["breakeven_price"]
    row = {t["key"]: t for t in b["taxes"]}["vat_input"]
    assert row["usd_yr"] > 0 and row["usd_once"] > 0


def test_export_is_zero_rated_and_domestic_vat_is_pass_through():
    ex = _ev("urea", taxes={"sales": "export"})["pricing"]
    do = _ev("urea", taxes={"sales": "domestic"})["pricing"]
    assert ex["output_vat_rate"] == 0 and ex["price_incl_vat"] == ex["price"]
    assert {t["key"]: t for t in ex["taxes"]}["vat_output"]["usd_yr"] == 0
    assert do["output_vat_rate"] == pytest.approx(0.05)
    assert do["price_incl_vat"] == pytest.approx(do["price"] * 1.05)
    assert do["breakeven_price"] == ex["breakeven_price"]        # pass-through: no effect on the break-even


def test_customs_duty_and_loss_carry_forward():
    base = _ev("green_ammonia")["pricing"]["breakeven_price"]
    duty = _ev("green_ammonia", taxes={"customs_duty": True})["pricing"]
    assert duty["breakeven_price"] > base
    assert {t["key"]: t for t in duty["taxes"]}["customs_duty"]["usd_once"] > 0
    lcf = _ev("green_ammonia", taxes={"loss_carry_forward": True})["pricing"]["breakeven_price"]
    assert lcf <= base + 1e-9        # carrying the year-1 loss forward can only lower the tax bill


def test_loss_carry_forward_cash_flow_mechanics():
    eco = {"capex_total_usd": 100.0, "fixed_om_usd": {"x": 0.0}, "variable_usd": {"y": 0.0}, "replacements": [],
           "product_t": 1.0, "lcox": 10.0}
    a = dict(F.engine.load_assumptions())
    a.update({"finance.construction_yr": 0, "plant.life_yr": 3, "finance.working_capital_frac": 0, "finance.depreciation_yr": 1,
              "finance.first_year_capacity_frac": 1, "finance.salvage_frac": 0, "finance.tax_rate": 0.5})
    rows, _, _ = finance.cash_flows(eco, a, 60.0, extras={"loss_cf_years": 5})
    ops = [r for r in rows if r["phase"] == "operation"]
    # year 1: 60 - 100 depreciation = -40 loss; year 2: 60 - 40 carried = 20 taxable; year 3: 60
    assert [round(r["tax"], 9) for r in ops] == [0.0, 10.0, 30.0]
    rows, _, _ = finance.cash_flows(eco, a, 60.0)
    assert [round(r["tax"], 9) for r in rows if r["phase"] == "operation"] == [0.0, 30.0, 30.0]


def test_tax_method_is_final_and_cites_the_course_slides():
    # v0.9 (gap 2): the provisional placeholder is replaced by the CHPE5412 ch.6 method (slides 2, 53, 14)
    pr = _ev("methanol")["pricing"]
    assert pr["tax_method"]["status"] == "final" and "slides 2 and 53" in pr["tax_method"]["banner"]
    assert "provisional" not in pr["tax_method"]["banner"].lower()
    keys = [t["key"] for t in pr["taxes"]]
    assert keys == ["cit", "vat_output", "vat_input", "customs_duty", "cit_holiday", "local_taxes"]


# ------------------------------------------------------------------ factored engine
def test_factored_identity_breakeven_equals_lcox_without_friction():
    for pid in ("methanol", "urea"):
        r = _ev(pid, overrides=NO_FRICTION)
        assert math.isclose(r["pricing"]["breakeven_price_engine"], r["lcox"]["value"], rel_tol=1e-6), pid


def test_factored_lcox_is_the_textbook_sum():
    r = _ev("methanol")
    a = F.engine.load_assumptions()
    spec = factored.spec_for("methanol")
    cb = r["capex_basis"]
    fci = spec["capex"]["ref_cost_usd"] * (797.9 / 607.5) * (1e6 / 1.8e6) ** 0.6
    assert math.isclose(cb["fci_usd"], fci, rel_tol=1e-12)
    crf = F.engine.crf(a["plant.wacc"], a["plant.life_yr"])
    var = sum(i["qty"] * i["price"] for i in spec["raw_materials"]) * 1e6
    lcox = (fci * crf + a["factored.maintenance_frac"] * fci + var) / 1e6
    assert math.isclose(r["lcox"]["value"], lcox, rel_tol=1e-12)


def test_factored_tpc_uses_generic_raw_materials_and_labour_with_solids():
    r = _ev("urea")
    t = r["economics"]["total_product_cost"]
    items = {i["key"]: i for i in t["items"]}
    rm = sum(i["usd_yr"] for i in r["variable_items"]["raw_materials"])
    assert math.isclose(items["raw_materials"]["usd_yr"], rm, rel_tol=1e-12)
    assert t["labour"]["n_p"] == 1 and "31.7" in items["operating_labour"]["basis"]
    assert "om_power_blocks" not in items


def test_ptx_tpc_items_unchanged_by_the_generic_sum():
    r = F.evaluate(dict(FIX, process="green_ammonia", finance={"price": None}))
    t = r["economics"]["total_product_cost"]
    items = {i["key"]: i for i in t["items"]}
    assert items["raw_materials"]["label"] == "Raw materials (process water)"
    assert items["utilities"]["label"] == "Utilities (grid power bought)"
    assert "om_power_blocks" in items and t["labour"]["n_p"] == 0


# ------------------------------------------------------------------ data honesty: every preset value sourced or flagged
def _flagged(s):
    s = str(s or "").strip().upper()
    return (not s) or s.startswith("FLAG") or s.startswith("TODO")


def test_every_factored_preset_value_is_sourced_or_flagged():
    prods = factored.load_products()
    for pid, p in prods.items():
        if p["engine"] != "factored" or pid == "custom":
            continue
        r = _ev(pid)
        flagged_keys = {f["key"] for f in r["product_flags"]}
        for grp, code in (("raw_materials", "raw"), ("utilities", "util"), ("byproducts", "byp")):
            for it in p.get(grp) or []:
                for part in ("qty", "price"):
                    src = it.get(part + "_src")
                    assert src and len(src) > 20, (pid, it["name"], part)      # a real explanation, not a stub
                    if _flagged(src):
                        assert f"product:{code}:{it['name']}:{part}" in flagged_keys
                        assert f"product:{code}:{it['name']}:{part}" in r["flagged_inputs"]
        assert p["capex"]["src"] and len(p["capex"]["src"]) > 40
        if _flagged(p["capex"]["src"]):
            assert "product:capex" in flagged_keys
        assert p.get("n_np_src") and (not _flagged(p["n_np_src"]) or "product:n_np" in flagged_keys)
        assert p.get("capacity_src")


def test_market_prices_and_benchmarks_are_sourced():
    a = F.engine.load_assumptions()
    for pid in ("methanol", "urea", "green_ammonia"):
        mk = a["_market"][pid]
        assert mk["default"] in mk["prices"]
        for o in mk["prices"].values():
            assert o["v"] > 0 and o["src"] and not _flagged(o["src"]) and o.get("year")
    assert not _flagged(a["_benchmarks"]["methanol"]["src"])
    for k in ("taxes.vat_rate", "taxes.customs_duty_rate", "taxes.loss_cf_years", "factored.maintenance_frac"):
        assert a["_meta"][k]["status"] == "sourced", k


def test_urea_capex_placeholder_is_flagged_and_visible():
    r = _ev("urea")
    keys = {f["key"] for f in r["product_flags"]}
    assert "product:capex" in keys and "product:raw:Carbon dioxide:price" in keys
    assert "PLACEHOLDER" in factored.load_products()["urea"]["capex"]["src"]


# ------------------------------------------------------------------ custom product validation
def test_custom_product_validation():
    ok = factored.validate_custom({"name": "Acetic acid", "formula": "AcOH",
                                   "raw_materials": [{"name": "Methanol", "qty": 0.54, "price": 400}],
                                   "capex": {"method": "scaled", "ref_cost_usd": 3e8, "ref_capacity_tpa": 5e5,
                                             "exponent": 0.6, "cepci_ref": 607.5, "cepci_new": 797.9}})
    assert ok["unit"] == "USD/t AcOH" and ok["raw_materials"][0]["qty_src"] == "user input"
    bad = [
        {},                                                                         # no name
        {"name": "X", "raw_materials": [], "capex": {"method": "fci", "fci_usd": 1e8}},        # no raw material
        {"name": "X", "raw_materials": [{"name": "A", "qty": -1, "price": 1}], "capex": {"method": "fci", "fci_usd": 1e8}},
        {"name": "X", "raw_materials": [{"name": "A", "qty": 1, "price": "abc"}], "capex": {"method": "fci", "fci_usd": 1e8}},
        {"name": "X", "raw_materials": [{"name": "", "qty": 1, "price": 1}], "capex": {"method": "fci", "fci_usd": 1e8}},
        {"name": "X", "raw_materials": [{"name": "A", "qty": 1, "price": 1}], "capex": {"method": "magic"}},
        {"name": "X", "raw_materials": [{"name": "A", "qty": 1, "price": 1}], "capex": {"method": "fci", "fci_usd": 10}},
        {"name": "X", "raw_materials": [{"name": "A", "qty": 1, "price": 1}],
         "capex": {"method": "scaled", "ref_cost_usd": 1e8, "ref_capacity_tpa": 1e5, "exponent": 2.0}},
        {"name": "X", "raw_materials": [{"name": "A", "qty": 1, "price": 1}],
         "capex": {"method": "scaled", "ref_cost_usd": 1e8, "ref_capacity_tpa": 1e5, "cepci_ref": 600}},   # one CEPCI only
        {"name": "X", "raw_materials": [{"name": "A", "qty": 1, "price": 1}] * 13, "capex": {"method": "fci", "fci_usd": 1e8}},
    ]
    for b in bad:
        with pytest.raises(ValueError):
            factored.validate_custom(b)
    # duplicate names are rejected by the engine (they would collide in the cost table)
    dup = factored.validate_custom({"name": "X", "raw_materials": [{"name": "A", "qty": 1, "price": 1}],
                                    "utilities": [{"name": "A", "qty": 1, "price": 1}], "capex": {"method": "fci", "fci_usd": 1e8}})
    assert F.evaluate(dict(_cfg("custom"), product=dup))["ok"] is False


def test_custom_typed_fci_does_not_scale_and_warns():
    spec = factored.validate_custom({"name": "X", "raw_materials": [{"name": "A", "qty": 1, "price": 100}],
                                     "capex": {"method": "fci", "fci_usd": 5e8, "fci_capacity_tpa": 2e5}, "n_np": 5})
    r = F.evaluate(dict(_cfg("custom"), product=spec))
    assert r["ok"] and r["capex_total_usd"] == 5e8
    assert any("NOT rescaled" in w for w in r["warnings"])

# ------------------------------------------------------------------ v0.8a audit fixes
def test_oman_has_no_property_tax_by_default():
    a = F.engine.load_assumptions()
    assert a["economics.local_tax_frac_fci"] == 0 and "no property taxes in Oman" in a["_meta"]["economics.local_tax_frac_fci"]["src"]
    items = {i["key"]: i for i in _ev("methanol")["economics"]["total_product_cost"]["items"]}
    assert items["local_taxes"]["usd_yr"] == 0
    on = {i["key"]: i for i in _ev("methanol", overrides={"economics.local_tax_frac_fci": 0.015})["economics"]["total_product_cost"]["items"]}
    assert on["local_taxes"]["usd_yr"] == pytest.approx(0.015 * _ev("methanol")["capex_total_usd"])
    assert _ev("methanol", overrides={"economics.local_tax_frac_fci": 0.015})["pricing"]["breakeven_price"] > _ev("methanol")["pricing"]["breakeven_price"]


def test_h2_buffer_exempt_from_textbook_fci_factors():
    r = _ev("green_ammonia")
    a = F.engine.load_assumptions()
    cx = r["capex_usd"]
    fci_f = sum(v for k, v in cx.items() if k not in ("PV", "Wind", "Battery", "H2 buffer"))
    items = {i["key"]: i for i in r["economics"]["total_product_cost"]["items"]}
    assert cx["H2 buffer"] > 0
    assert items["insurance"]["usd_yr"] == pytest.approx(a["economics.insurance_frac_fci"] * fci_f)
    assert items["royalties"]["usd_yr"] == pytest.approx(a["economics.royalties_frac_fci"] * fci_f)
    assert "Papadias" in items["insurance"]["basis"]
    # LCOA is untouched by the TPC change (regression pin above still holds)
    assert r["lcox"]["value"] == F.evaluate(dict(FIX, process="green_ammonia", finance={"price": None}))["lcox"]["value"]


@pytest.mark.parametrize("pid", PRESETS)
def test_cost_to_breakeven_waterfall_adds_up(pid):
    r = _ev(pid)
    w = r["pricing"]["waterfall"]
    assert w["steps"][0]["key"] == "lcox" and w["steps"][0]["usd_per_t"] == pytest.approx(r["lcox"]["value"])
    assert sum(s["usd_per_t"] for s in w["steps"]) == pytest.approx(r["pricing"]["breakeven_price"], rel=1e-9)
    keys = [s["key"] for s in w["steps"]]
    assert "other_tpc" in keys and "construction" in keys and "tax" in keys


def test_waterfall_with_vat_duty_and_marr():
    c = _cfg("methanol", taxes={"input_vat_recoverable": False, "customs_duty": True})
    c["finance"]["breakeven_rate"] = "marr"
    r = F.evaluate(c)
    w = r["pricing"]["waterfall"]
    keys = [s["key"] for s in w["steps"]]
    assert "vat_duty" in keys and "marr" in keys
    assert sum(s["usd_per_t"] for s in w["steps"]) == pytest.approx(r["pricing"]["breakeven_price"], rel=1e-9)


def test_byproduct_larger_than_all_costs_warns_and_floors():
    spec = factored.validate_custom({"name": "X", "raw_materials": [{"name": "Feed", "qty": 1, "price": 10}],
                                     "byproducts": [{"name": "Gold", "qty": 1, "price": 100000}],
                                     "capex": {"method": "fci", "fci_usd": 1e8}, "n_np": 4})
    r = F.evaluate(dict(_cfg("custom"), product=spec))
    pr = r["pricing"]
    assert r["ok"] and pr["breakeven_price"] == 0 and pr["accounting_breakeven_price"] == 0 and pr["accounting_breakeven_raw"] < 0
    assert pr["price"] >= 0 and any("larger than all" in x for x in pr["warnings"]) and any("larger than all" in x for x in r["warnings"])


def test_export_with_non_recoverable_vat_is_flagged():
    pr = _ev("urea", taxes={"input_vat_recoverable": False})["pricing"]
    assert any("zero-rated" in x for x in pr["warnings"])
    assert not _ev("urea")["pricing"]["warnings"]


def test_loss_carry_forward_on_by_default():
    pr = _ev("methanol")["pricing"]
    assert pr["tax_options"]["loss_carry_forward"] is True
    assert "carried forward 5 yr" in {t["key"]: t for t in pr["taxes"]}["cit"]["treatment"]
    off = _ev("methanol", taxes={"loss_carry_forward": False})["pricing"]
    assert off["breakeven_price"] >= pr["breakeven_price"] - 1e-9


def test_factored_tpc_wording_is_generic():
    for pid in ("methanol", "urea"):
        t = _ev(pid)["economics"]["total_product_cost"]
        txt = " ".join(i["label"] + " " + i["basis"] for i in t["items"])
        assert "Grid power" not in txt and "process section" not in txt and "power-block" not in txt, pid
        u = {i["key"]: i for i in t["items"]}["utilities"]
        assert "none entered" in u["label"]


def test_breakeven_uses_straight_line_whatever_the_macrs_switch():
    sl = _ev("methanol")["pricing"]
    mac = _ev("methanol", economics={"depreciation": "macrs7"})["pricing"]
    assert sl["breakeven_price"] == mac["breakeven_price"] and "straight line" in sl["depreciation_basis"]