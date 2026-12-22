# -*- coding: utf-8 -*-
"""v0.7 mechanical-design checks (mech_design.py). Run: python -m pytest -q"""
import json
import math

import pytest

import engine
import feasibility as F
import mech_design as M

A = engine.load_assumptions()
FIX = {"site": "Duqm (Al Wusta)", "sensitivity": False, "uncertainty": False,
       "design": {"el_mw": 1000, "pv_mw": 1800, "wind_mw": 600}}


@pytest.fixture(scope="module")
def r():
    out = F.evaluate(FIX)
    assert out["ok"], out.get("error")
    return out


# ---------------------------------------------------------------- hand-worked formulas
def test_design_pressure_rule():
    assert M.design_pressure(1.5) == pytest.approx(1.65)          # +10% governs
    assert M.design_pressure(0.5) == pytest.approx(0.6)           # +0.1 MPa floor governs
    assert M.design_pressure(20.0) == pytest.approx(22.0)


def test_ug27_hand_example():
    # P = 1.5 MPa, Di = 2000 mm (R = 1000), S = 137.9 MPa, E = 1
    # circ: 1.5 x 1000 / (137.9 - 0.9) = 10.9489 mm ; long: 1500 / (275.8 + 0.6) = 5.4269 mm
    assert M.ug27_circ(1.5, 1000, 137.9, 1.0) == pytest.approx(10.9489, abs=1e-4)
    assert M.ug27_long(1.5, 1000, 137.9, 1.0) == pytest.approx(5.4269, abs=1e-4)
    sh = M.shell_thickness(1.5, 1000, 137.9, 1.0)
    assert sh["ug27_valid"] and sh["t_required"] == pytest.approx(10.9489, abs=1e-4)
    assert sh["governing"].startswith("UG-27(c)(1)")
    # joint efficiency 0.85 (spot RT): 1500 / (117.215 - 0.9) = 12.896 mm
    assert M.ug27_circ(1.5, 1000, 137.9, 0.85) == pytest.approx(12.8960, abs=1e-3)


def test_ug32_ellipsoidal_hand_example_and_sinnott_form():
    # 1.5 x 2000 / (2 x 137.9 - 0.3) = 10.8893 mm ; identical to Sinnott eq 13.43 e = PD/(2Jf - 0.2P)
    assert M.ug32_ellipsoidal(1.5, 2000, 137.9, 1.0) == pytest.approx(10.8893, abs=1e-4)


def test_thick_shell_switch():
    # P = 0.5 SE > 0.385 SE -> Appendix 1-2: t = R (sqrt(3) - 1)
    sh = M.shell_thickness(50.0, 1000, 100.0, 1.0)
    assert not sh["ug27_valid"]
    assert sh["t_required"] == pytest.approx(1000 * (math.sqrt(3) - 1), rel=1e-9)


def test_b313_hand_example():
    # P = 10 MPa, D = 273.1 mm, S = 137.9, E = W = 1, Y = 0.4: 2731 / (2 x 141.9) = 9.6230 mm
    assert M.b313_thickness(10.0, 273.1, 137.9, 1.0, 1.0, 0.4) == pytest.approx(9.6230, abs=1e-4)


def test_head_geometry():
    assert M.ellipsoid_head_volume(2.0) == pytest.approx(math.pi * 8 / 24)
    assert M.ellipsoid_head_area(1.0) == pytest.approx(1.0840, abs=5e-4)     # textbook 1.084 D^2
    assert M.vessel_volume(2.0, 10.0) == pytest.approx(math.pi * 10 + 2 * math.pi / 3)


def test_weight_units():
    # 1 m ID, 10 mm wall, 1 m long, 7850 kg/m3: pi x 1.01 x 0.01 x 7850 = 249.08 kg
    assert M.shell_mass(1.0, 0.010, 1.0, 7850) == pytest.approx(249.08, abs=0.01)


def test_cepci_escalation_and_correlation():
    assert M.escalate(100.0, 532.9, 797.9) == pytest.approx(149.7279, abs=1e-4)
    assert M.towler_cost(10000, 11600, 34, 0.85) == pytest.approx(11600 + 34 * 10000 ** 0.85)


def test_sinnott_settling_velocity_example_10_5():
    # Sinnott 2005 Example 10.5 (printed p.462): rho_L 926.4, rho_v 2.16 -> u_t = 1.45 m/s
    assert M.settling_velocity(926.4, 2.16) == pytest.approx(1.45, abs=0.005)


def test_h2_density_matches_nist_points():
    k = A["_mech_design"]["h2_z_slope_per_mpa"]["v"]
    assert M.h2_density(10.8, 40.0, k) == pytest.approx(7.8677, rel=0.005)
    assert M.h2_density(0.8, 40.0, k) == pytest.approx(0.61658, rel=0.005)


# ---------------------------------------------------------------- integration
def test_block_present_and_json(r):
    md = r["mech_design"]
    json.dumps(md)
    for k in ("scope", "vessels", "piping", "cost", "comparison", "use_for_capex", "capex_hook", "inputs",
              "flagged_inputs"):
        assert k in md
    assert [v["key"] for v in md["vessels"]] == ["h2_buffer", "nh3_converter", "nh3_separator", "nh3_storage"]
    assert md["use_for_capex"] is False


def test_vessels_consistent(r):
    md = r["mech_design"]
    P = md["inputs"]
    for v in md["vessels"]:
        if v["key"] == "nh3_storage":
            assert "API 625" in v["code"] and v["cost"] is None
            continue
        assert v["p_design_mpa"] >= v["p_op_mpa"] * 1.1 - 1e-9
        assert v["shell"]["t_nominal_mm"] >= v["shell"]["t_required_mm"] + v["ca_mm"] - 1e-9
        assert v["head"]["t_nominal_mm"] >= v["head"]["t_required_mm"] + v["ca_mm"] - 1e-9
        assert v["weight"]["total_kg"] == pytest.approx(v["weight"]["each_kg"] * v["n_vessels"])
        c = v["cost"]
        esc = md["cost"]["cepci_to"] / md["cost"]["cepci_basis"]
        ce = M.towler_cost(v["weight"]["each_kg"], P["ce_a_usd"]["v"], P["ce_b_usd"]["v"], P["ce_n"]["v"])
        assert c["purchased_usd_each"] == pytest.approx(ce * esc * c["material_factor"])
        assert c["installed_hand_usd"] == pytest.approx(c["purchased_usd"] * P["hand_factor_vessel"]["v"])


def test_buffer_holds_the_engine_buffer(r):
    hb = r["mech_design"]["vessels"][0]
    s = hb["sizing"]
    stored = hb["n_vessels"] * hb["volume_m3_each"] * s["working_kg_per_m3"] / 1000.0
    assert stored == pytest.approx(r["design"]["h2_buffer_t"], rel=1e-6)
    assert hb["tt_length_m"] <= r["mech_design"]["inputs"]["max_tt_length_m"]["v"] + 1e-9


def test_pipes_meet_pressure_and_velocity(r):
    for ln in r["mech_design"]["piping"]:
        p = ln["pick"]
        assert p is not None
        assert p["wall_mm"] >= p["t_min_nominal_mm"] - 1e-9
        assert p["velocity_ms"] <= ln["velocity_limit_ms"] + 1e-9
        assert p["t_lt_d_over_6"]


def test_comparison_and_backward_compat(r):
    cmp_ = {c["item"]: c for c in r["mech_design"]["comparison"]}
    hb = cmp_["H2 buffer"]
    assert hb["engine_usd"] == pytest.approx(r["capex_usd"]["H2 buffer"])
    assert hb["diff_usd"] == pytest.approx(hb["mech_installed_usd"] - hb["engine_usd"])
    off = F.evaluate(dict(FIX, mech_design=False))
    assert off["mech_design"] is None
    assert off["lcox"]["value"] == r["lcox"]["value"]
    assert off["capex_total_usd"] == r["capex_total_usd"]
    assert off["flagged_inputs"] == r["flagged_inputs"]          # mech inputs do not enter the engine list


def test_use_for_capex_substitutes_buffer_cost(r):
    s = F.evaluate(dict(FIX, mech_design={"use_for_capex": True}))
    assert s["ok"], s.get("error")
    sub = s["mech_design"]["substituted"]
    assert sub["pass1_lcox"] == pytest.approx(r["lcox"]["value"])
    assert s["assumptions_used"]["storage.h2_buffer_usd_per_kg"]["status"] == "override"
    assert s["lcox"]["value"] > r["lcox"]["value"]                # vessels cost more than buried pipe
    assert any(k.startswith("mech_design.") for k in s["flagged_inputs"])


def test_overrides_and_hydrogen_process():
    a = F.evaluate(dict(FIX, mech_design={"overrides": {"loop_p_mpa": 15.0}}))
    b = F.evaluate(FIX)
    ta = a["mech_design"]["vessels"][1]["shell"]["t_required_mm"]
    tb = b["mech_design"]["vessels"][1]["shell"]["t_required_mm"]
    assert ta < tb and a["mech_design"]["inputs"]["loop_p_mpa"]["status"] == "override"
    h = F.evaluate(dict(FIX, process="green_hydrogen"))
    assert h["ok"] and h["mech_design"]["vessels"] == [] and h["mech_design"]["piping"][0]["key"] == "h2_header"
