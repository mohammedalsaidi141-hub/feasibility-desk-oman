# -*- coding: utf-8 -*-
"""v0.9 gaps 1 + 2: location-specific conditions (tariffs, land, infrastructure, incentives) and the final tax method."""
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "app"))

import adapter  # noqa: E402
import feasibility as F  # noqa: E402
import finance  # noqa: E402
import location  # noqa: E402

DB = location.load()
FX = DB["fx"]["usd_per_omr"]["v"]
DUQM, SUR, RUSAYL = "Duqm (Al Wusta)", "Sur (South Ash Sharqiyah)", "Muscat (Rusayl Industrial City)"


def _walk_specs():
    for grp in ("tariffs", "land"):
        for k, v in DB[grp].items():
            yield f"{grp}.{k}", v
    for rid, r in DB["regimes"].items():
        for k in ("cit_holiday_yr", "customs_exempt", "vat_special_zone"):
            yield f"regimes.{rid}.{k}", r[k]
    for sn, s in DB["sites"].items():
        if isinstance(s.get("infrastructure"), dict):
            yield f"sites.{sn}.infrastructure", s["infrastructure"]
    yield "fx", DB["fx"]["usd_per_omr"]


def test_every_location_value_has_source_status_and_date():
    for key, spec in _walk_specs():
        assert spec.get("status") in ("verified", "indicative", "flagged", "missing"), key
        assert str(spec.get("src", "")).strip(), key
        if spec["status"] in ("verified", "indicative"):
            assert spec.get("v") is not None, key
            assert str(spec.get("url", "")).startswith("https://"), key
            assert spec.get("accessed") == "2026-12-06", key


def test_cit_is_15_percent_and_tax_method_is_final():
    a = F.engine.load_assumptions()
    assert a["finance.tax_rate"] == 0.15 and "PwC2026Oman" in a["_meta"]["finance.tax_rate"]["src"]
    m = adapter.meta()
    assert m["tax_method"]["status"] == "final" and "provisional" not in m["tax_method"]["banner"].lower()


def test_unverified_tariffs_are_never_used():
    loc = location.resolve(DUQM, {}, 1000)
    assert "electricity" not in loc["tariffs"] and "Electricity tariff" in loc["flagged"]
    r = adapter.evaluate({})
    assert r["config"]["location"]["apply"] is True
    a = F.engine.load_assumptions()
    # Duqm: the flagged 2019 SEZAD tariff is not applied, the engine keeps its sourced Nama CRT value
    assert r["location"]["tariffs"].get("electricity") is None
    assert "Electricity tariff" in r["location"]["flagged"]
    assert a["grid.price_usd_per_mwh"] == 54.6


def test_verified_tariff_converted_at_the_peg():
    loc = location.resolve(SUR, {}, 1000)
    assert loc["tariffs"]["electricity"]["usd"] == pytest.approx(0.021 * FX)
    assert loc["tariffs"]["water"]["usd"] == pytest.approx(1.320 * FX)
    assert location.ptx_grid_override(loc) == pytest.approx(0.021 * FX * 1000)


def test_gas_price_flows_into_a_factored_product_and_stays_flagged():
    r = adapter.evaluate({"process": "methanol", "site": SUR})
    gas = r["variable_items"]["raw_materials"][0]
    assert gas["price"] == pytest.approx(5.41 / 1.055056)
    assert gas["price_src"].startswith("FLAGGED (indicative)")
    assert "product:raw:Natural gas (feed + fuel):price" in r["flagged_inputs"]
    off = adapter.evaluate({"process": "methanol", "site": SUR, "location": {"apply": False}})
    assert off["variable_items"]["raw_materials"][0]["price"] == pytest.approx(2.076)
    assert off["location"] is None


def test_land_lease_is_a_tpc_rent_line_not_capex():
    r = adapter.evaluate({"process": "methanol", "site": RUSAYL, "location": {"land_m2": 100000}})
    items = {i["key"]: i for i in r["economics"]["total_product_cost"]["items"]}
    assert items["land_lease"]["usd_yr"] == pytest.approx(100000 * 1.0 * FX)
    assert items["land_lease"]["group"] == "fixed" and not items["land_lease"]["in_engine_lcox"]
    off = adapter.evaluate({"process": "methanol", "site": RUSAYL, "location": {"apply": False}})
    assert off["capex_total_usd"] == r["capex_total_usd"]           # never inside the FCI
    assert r["lcox"] == pytest.approx(adapter.evaluate({"process": "methanol", "site": RUSAYL,
                                                        "location": {"land_m2": 0}})["lcox"])  # nor inside the LCOx


def test_tax_holiday_zeroes_cit_for_the_holiday_years_only():
    eco = {"capex_total_usd": 100.0, "fixed_om_usd": {"x": 0.0}, "variable_usd": {"y": 0.0}, "replacements": [],
           "product_t": 1.0, "lcox": 10.0}
    a = dict(F.engine.load_assumptions())
    a.update({"finance.construction_yr": 0, "plant.life_yr": 6, "finance.working_capital_frac": 0, "finance.depreciation_yr": 1,
              "finance.first_year_capacity_frac": 1, "finance.salvage_frac": 0, "finance.tax_rate": 0.5})
    rows, _, _ = finance.cash_flows(eco, a, 60.0, extras={"cit_holiday_yr": 3, "loss_cf_years": 5})
    tax = [round(r["tax"], 9) for r in rows if r["phase"] == "operation"]
    # year 1 loss (-40) is inside the holiday: not carried forward (conservative); years 4-6 taxed in full
    assert tax == [0.0, 0.0, 0.0, 30.0, 30.0, 30.0]


def test_holiday_lowers_break_even_and_legacy_regime_beats_new_law():
    base = adapter.evaluate({"process": "methanol", "site": DUQM})
    nohol = adapter.evaluate({"process": "methanol", "site": DUQM, "location": {"holiday": False}})
    legacy = adapter.evaluate({"process": "methanol", "site": DUQM, "location": {"regime": "duqm_sez_legacy"}})
    assert base["location"]["incentives"]["cit_holiday_yr"] == 10 and legacy["location"]["incentives"]["cit_holiday_yr"] == 30
    assert legacy["pricing"]["breakeven_price"] < base["pricing"]["breakeven_price"] < nohol["pricing"]["breakeven_price"]
    hol_row = {t["key"]: t for t in base["pricing"]["taxes"]}["cit_holiday"]
    assert "1-10" in hol_row["treatment"] and hol_row["status"] == "verified"


def test_customs_duty_counted_once_charged_or_exempt():
    r = adapter.evaluate({"process": "methanol", "site": DUQM})
    cd = {t["key"]: t for t in r["pricing"]["taxes"]}["customs_duty"]
    assert cd["usd_assessed"] > 0 and cd["usd_once"] == 0 and "EXEMPT" in cd["treatment"]
    r2 = adapter.evaluate({"process": "methanol", "site": DUQM, "location": {"apply": False}})
    cd2 = {t["key"]: t for t in r2["pricing"]["taxes"]}["customs_duty"]
    assert cd2["usd_once"] == pytest.approx(cd["usd_assessed"])      # no location -> the same duty is charged
    assert r2["profitability"]["fci_usd"] == pytest.approx(r["profitability"]["fci_usd"] - r["location"]["infra_usd"]
                                                           + cd["usd_assessed"])


def test_special_zone_neutralises_non_recoverable_vat_but_mainland_does_not():
    z0 = adapter.evaluate({"process": "methanol", "site": DUQM})["pricing"]["breakeven_price"]
    z1 = adapter.evaluate({"process": "methanol", "site": DUQM, "taxes": {"input_vat_recoverable": False}})["pricing"]["breakeven_price"]
    m0 = adapter.evaluate({"process": "methanol", "site": SUR})["pricing"]["breakeven_price"]
    m1 = adapter.evaluate({"process": "methanol", "site": SUR, "taxes": {"input_vat_recoverable": False}})["pricing"]["breakeven_price"]
    assert z1 == pytest.approx(z0) and m1 > m0


def test_infrastructure_quote_is_capitalised():
    b = adapter.evaluate({"process": "methanol", "site": SUR})
    q = adapter.evaluate({"process": "methanol", "site": SUR, "location": {"infra_usd": 50e6}})
    assert q["profitability"]["fci_usd"] - b["profitability"]["fci_usd"] == pytest.approx(50e6 - b["location"]["infra_usd"])
    assert q["pricing"]["breakeven_price"] > b["pricing"]["breakeven_price"]


def test_every_product_differs_by_location():
    for pid in ("methanol", "urea", "custom", "green_ammonia"):
        c = adapter.compare_sites({"process": pid})
        assert c["site_independent"] is False
        assert len({round(r["breakeven_price"], 4) for r in c["rows"]}) > 1, pid


def test_location_config_validation():
    for bad in ({"regime": "no_such"}, {"land_m2": -5}, {"apply": "yes"}, {"foo": 1}, {"regime": "madayn"}):
        with pytest.raises(adapter.ConfigError):
            adapter.normalise({"process": "methanol", "site": DUQM, "location": bad})
    with pytest.raises(adapter.ConfigError):
        adapter.normalise({"process": "green_ammonia", "site": RUSAYL})      # no weather data for Power-to-X
    assert adapter.normalise({"process": "methanol", "site": RUSAYL})["site"] == RUSAYL


def test_custom_product_can_tag_tariffs():
    prod = {"name": "Test chem", "raw_materials": [{"name": "Power", "qty": 500, "unit": "kWh", "price": 0.1,
                                                     "price_unit": "USD/kWh", "tariff": "electricity"}],
            "capex": {"method": "fci", "fci_usd": 1e8}}
    r = adapter.evaluate({"process": "custom", "site": SUR, "product": prod})
    assert r["variable_items"]["raw_materials"][0]["price"] == pytest.approx(0.021 * FX)
    with pytest.raises(adapter.ConfigError):
        adapter.evaluate({"process": "custom", "site": SUR, "product": dict(prod, raw_materials=[
            dict(prod["raw_materials"][0], tariff="steam")])})
