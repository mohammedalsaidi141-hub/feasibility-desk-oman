# -*- coding: utf-8 -*-
"""v0.9 gap 3: project financing (debt / equity, interest, tenor, grace, repayment, tax shield, WACC consistency)."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "app"))

import adapter  # noqa: E402
import feasibility as F  # noqa: E402
import finance  # noqa: E402

ECO = {"capex_total_usd": 1000.0, "fixed_om_usd": {"x": 100.0}, "variable_usd": {"y": 0.0}, "replacements": [],
       "product_t": 1.0, "lcox": 300.0}


def _a(**kw):
    a = dict(F.engine.load_assumptions())
    a.update({"finance.construction_yr": 1, "plant.life_yr": 10, "finance.working_capital_frac": 0.0,
              "finance.depreciation_yr": 5, "finance.first_year_capacity_frac": 1.0, "finance.salvage_frac": 0.0,
              "finance.tax_rate": 0.2, "financing.debt_frac": 0.6, "financing.kd_nominal": 0.0605,
              "financing.inflation": 0.01, "financing.tenor_yr": 5, "financing.grace_yr": 1})
    a.update(kw)
    return a


def _run(a, cfg=None, extras=None):
    rows, cfs, _ = finance.cash_flows(ECO, a, 500.0, extras=extras)
    return rows, finance.financing(rows, a, extras or {}, cfg)


def test_zero_debt_equity_flows_equal_project_flows():
    a = _a(**{"financing.debt_frac": 0.0})
    rows, f = _run(a, extras={"loss_cf_years": 5})
    assert [s["equity_cf"] for s in f["schedule"]] == pytest.approx([r["cash_flow"] for r in rows])
    ops = [r for r in rows if r["phase"] == "operation"]
    assert [s["tax_levered"] for s in f["schedule"] if s["phase"] == "operation"] == pytest.approx([r["tax"] for r in ops])
    assert f["tax_shield_usd"] == pytest.approx(0.0)


def test_loan_is_fully_repaid_with_capitalised_idc():
    a = _a()
    rows, f = _run(a)
    kd = (1.0605 / 1.01) - 1
    assert f["kd_real"] == pytest.approx(kd)
    assert f["loan_usd"] == pytest.approx(0.6 * 1000)
    s = f["schedule"]
    assert s[-1]["closing"] == pytest.approx(0.0, abs=1e-6)
    assert sum(x["principal"] for x in s) == pytest.approx(f["loan_usd"] + f["idc_usd"])
    ops = [x for x in s if x["phase"] == "operation"]
    assert ops[0]["principal"] == 0 and ops[0]["interest_paid"] > 0            # 1 grace year: interest only
    ds = [x["interest_paid"] + x["principal"] for x in ops[1:6]]
    assert max(ds) - min(ds) == pytest.approx(0.0, abs=1e-6)                  # annuity: level debt service
    assert all(x["principal"] == 0 for x in ops[6:])


def test_equal_principal_repayment():
    rows, f = _run(_a(), {"repayment": "equal_principal"})
    pr = [x["principal"] for x in f["schedule"] if x["phase"] == "operation"][1:6]
    assert max(pr) - min(pr) == pytest.approx(0.0, abs=1e-6)
    with pytest.raises(ValueError):
        _run(_a(), {"repayment": "balloon"})


def test_interest_tax_shield_is_rate_times_interest_when_profitable():
    a = _a(**{"finance.tax_rate": 0.2})
    rows, f = _run(a)
    for x in f["schedule"]:
        if x["phase"] == "operation":
            assert x["tax_shield"] == pytest.approx(0.2 * x["interest_paid"])
            assert x["equity_cf"] == pytest.approx(x["project_cf"] - x["interest_paid"] - x["principal"] + x["tax_shield"])


def test_no_shield_inside_a_tax_holiday():
    rows, f = _run(_a(), extras={"cit_holiday_yr": 4})
    ops = [x for x in f["schedule"] if x["phase"] == "operation"]
    assert all(x["tax_shield"] == 0 for x in ops[:4]) and ops[4]["tax_shield"] > 0


def test_wacc_identity_and_from_components_mode():
    a = _a()
    p = finance.wacc_parts(a)
    assert p["mode"] == "implied" and p["check"] == pytest.approx(a["plant.wacc"])
    q = finance.wacc_parts(a, ke=0.14)
    assert q["wacc"] == pytest.approx(0.4 * 0.14 + 0.6 * q["kd_real"] * (1 - 0.2))
    base = adapter.evaluate({"process": "methanol"})
    built = adapter.evaluate({"process": "methanol", "financing": {"ke": 0.14}})
    w = built["profitability"]["financing"]["wacc"]
    assert built["profitability"]["assumptions"]["plant.wacc"] == pytest.approx(w)
    assert built["lcox"] != pytest.approx(base["lcox"])                       # the built WACC drives every rate


def test_debt_changes_the_equity_view_not_the_project_npv():
    r0 = adapter.evaluate({"process": "methanol", "overrides": {"financing.debt_frac": 0.0}})
    r1 = adapter.evaluate({"process": "methanol", "overrides": {"financing.debt_frac": 0.7}})
    p0, p1 = r0["profitability"], r1["profitability"]
    assert p0["npv_usd"] == pytest.approx(p1["npv_usd"]) and p0["breakeven_price"] == pytest.approx(p1["breakeven_price"])
    f0, f1 = p0["financing"], p1["financing"]
    assert f0["equity_irr"] == pytest.approx(p0["irr"]) and f1["equity_irr"] > f0["equity_irr"]   # leverage at kd < IRR
    assert f1["equity_invested_usd"] < f0["equity_invested_usd"]


def test_financing_inputs_are_sourced_or_flagged_and_validated():
    a = F.engine.load_assumptions()
    for k in ("financing.debt_frac", "financing.kd_nominal", "financing.inflation", "financing.tenor_yr", "financing.grace_yr"):
        assert a["_meta"][k]["src"]
    assert a["_meta"]["financing.debt_frac"]["status"] == "flagged"        # ambiguous source -> flagged, shown in the UI
    for bad in ({"financing": {"ke": 2}}, {"financing": {"repayment": "x"}}, {"financing": {"zzz": 1}},
                {"overrides": {"financing.debt_frac": 1.5}}):
        with pytest.raises(adapter.ConfigError):
            adapter.normalise(dict(bad, process="methanol"))


def test_loan_longer_than_the_plant_is_repaid_by_a_balloon():
    # audit M1
    r = adapter.evaluate({"process": "methanol", "overrides": {"financing.tenor_yr": 30}})
    f = r["profitability"]["financing"]
    assert f["schedule"][-1]["closing"] == pytest.approx(0.0, abs=1e-3)
    assert any("balloon" in w for w in f["warnings"]) and any("balloon" in w for w in r["warnings"])


def test_infrastructure_quote_reaches_the_income_statement():
    # audit M2
    b = adapter.evaluate({"process": "methanol", "site": "Sur (South Ash Sharqiyah)"})
    q = adapter.evaluate({"process": "methanol", "site": "Sur (South Ash Sharqiyah)", "location": {"infra_usd": 70e6}})
    d = q["economics"]["income"]["vat_duty_cost_usd_yr"] - b["economics"]["income"]["vat_duty_cost_usd_yr"]
    assert d == pytest.approx((70e6 - b["location"]["infra_usd"]) / 7, rel=1e-9)
    assert "Site infrastructure / electricity connection" in b["location"]["missing"]
