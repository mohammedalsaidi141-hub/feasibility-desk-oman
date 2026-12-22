# -*- coding: utf-8 -*-
"""Deterministic techno-economic core for renewable Power-to-X feasibility (v0.2).

Internal module. Callers (UI, AI layer, run.py) should use `feasibility.py`, whose
contract is in ENGINE.md. Everything here is plain arithmetic on numpy arrays.

Chain, at HOURLY resolution over one real year (8760 h, NASA POWER):
    GHI + T2M -> single-axis-tracked PV output per kWp
    WS50M -> hub height (power law) -> [optional Global Wind Atlas scaling]
          -> reference power curve -> wind output per kW
    renewable supply -> [synthesis-loop load first, served direct / battery / grid]
          -> electrolyser (min load, clipping) -> H2
    H2 -> flexible synthesis loop (min-load band) with an H2 buffer -> product
    -> annualised cost (CRF) -> levelised cost of product (LCOx)

Key modelling choices (say these in the report):
* The synthesis loop is sized so that, running inside its [min_load, 1] band and
  following H2 production as closely as the band allows, it converts ALL the H2 made
  in the year (bisection on loop capacity). The H2 buffer is whatever that dispatch
  needs (max - min of the cumulative in/out). No ramp limits.
* Night power for the loop (ASU + compressors) is a switch: "battery" (Li-ion, sized
  to the largest continuous deficit in the year), "grid" (bought at a tariff), or
  "ideal" (v0.1 behaviour: charged per kg H2 as if perfectly buffered - optimistic).
* Solar geometry: Cooper declination, Spencer equation of time, Erbs diffuse split,
  isotropic sky, horizontal N-S single-axis tracker with a rotation limit
  (Duffie & Beckman, Solar Engineering of Thermal Processes, 4th ed., 2013, ch. 1-2).
"""
import json
import math
import os

import numpy as np

VERSION = "0.3.0"
HERE = os.path.dirname(os.path.abspath(__file__))
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
NON_PARAM_GROUPS = {"benchmarks", "scenario_sets", "market", "estimate_class", "uncertainty", "scenarios", "hse", "design_checks",
                    "site_factors", "econ_tables", "mech_design", "tax_method"}
# groups starting with "_" (e.g. _sources) are skipped too; the non-parameter groups are reference data


# ================================================================ assumptions
def load_assumptions(path=os.path.join(HERE, "assumptions.json")):
    """Flat dict {"group.key": value} plus "_meta" {key: spec} and "_benchmarks"."""
    with open(path, encoding="utf-8") as f:
        raw = json.load(f)
    a, meta = {}, {}
    for grp, items in raw.items():
        if grp.startswith("_") or grp in NON_PARAM_GROUPS:
            continue
        for k, spec in items.items():
            key = f"{grp}.{k}"
            a[key] = spec["v"]
            meta[key] = {"v": spec["v"], "unit": spec.get("unit", ""), "src": spec.get("src", ""),
                         "year": spec.get("year"), "status": source_status(spec)}
    a["_meta"] = meta
    a["_benchmarks"] = raw.get("benchmarks", {})
    for g in ("market", "estimate_class", "uncertainty", "scenarios", "scenario_sets", "hse", "design_checks", "site_factors", "econ_tables", "mech_design", "tax_method"):
        a["_" + g] = raw.get(g, {})
    return a


def source_status(spec):
    s = str(spec.get("src", "")).strip().upper()
    if not s or s.startswith("TODO") or s.startswith("FLAG"):
        return "flagged"
    return "sourced"


def flagged(a):
    return sorted(k for k, m in a["_meta"].items() if m["status"] == "flagged")


def crf(wacc, n):
    """Capital recovery factor."""
    if wacc == 0:
        return 1.0 / n
    return wacc * (1 + wacc) ** n / ((1 + wacc) ** n - 1)


# ================================================================ resource -> power
def solar_geometry(doy, hour_utc, lat, lon):
    """cos(zenith), declination (rad), hour angle (rad), extraterrestrial horizontal W/m2.
    Timestamps are hour-beginning (NASA POWER), so the sun is evaluated at mid-hour."""
    doy = np.asarray(doy, float)
    B = np.radians((doy - 1) * 360.0 / 365.0)
    eot_min = 229.18 * (0.000075 + 0.001868 * np.cos(B) - 0.032077 * np.sin(B)
                        - 0.014615 * np.cos(2 * B) - 0.04089 * np.sin(2 * B))
    solar_time = (np.asarray(hour_utc, float) + 0.5) + lon / 15.0 + eot_min / 60.0
    omega = np.radians(15.0 * (solar_time - 12.0))
    decl = np.radians(23.45 * np.sin(np.radians(360.0 * (284 + doy) / 365.0)))
    phi = math.radians(lat)
    cosz = np.sin(phi) * np.sin(decl) + np.cos(phi) * np.cos(decl) * np.cos(omega)
    g0 = 1367.0 * (1 + 0.033 * np.cos(np.radians(360.0 * doy / 365.0))) * np.clip(cosz, 0, None)
    return cosz, decl, omega, g0


def erbs_diffuse_fraction(kt):
    kt = np.clip(kt, 0, 1)
    return np.where(kt <= 0.22, 1 - 0.09 * kt,
                    np.where(kt <= 0.80,
                             0.9511 - 0.1604 * kt + 4.388 * kt**2 - 16.638 * kt**3 + 12.336 * kt**4,
                             0.165))


def pv_output(res, lat, lon, a):
    """AC output per kWp (kW/kWp) for each hour, single-axis tracked (or fixed-horizontal
    if pv.tracking is 0). Includes temperature derate, system losses, inverter efficiency."""
    ghi = np.asarray(res["ALLSKY_SFC_SW_DWN"], float)          # W/m2 hour mean
    cosz, decl, omega, g0 = solar_geometry(res["doy"], res["hour_utc"], lat, lon)
    up = (cosz > 0.035) & (ghi > 0)                             # sun above ~88 deg
    kt = np.where(g0 > 0, ghi / np.maximum(g0, 1e-9), 0.0)
    dhi = np.where(up, ghi * erbs_diffuse_fraction(kt), ghi)
    dni = np.where(up, (ghi - dhi) / np.maximum(cosz, 0.035), 0.0)
    if a.get("pv.tracking", 1):
        # Horizontal N-S axis tracker (Duffie & Beckman eq. 1.7.5): ideal tilt
        # tan(beta) = cos(decl)|sin(omega)| / cos(z), limited to the rotation range.
        lateral = np.cos(decl) * np.abs(np.sin(omega))
        beta = np.arctan2(lateral, np.clip(cosz, 1e-6, None))
        beta = np.minimum(beta, math.radians(a["pv.tracker_max_deg"]))
        cos_aoi = np.clip(np.clip(cosz, 0, None) * np.cos(beta) + np.sin(beta) * lateral, 0, 1)
    else:
        beta = np.zeros_like(ghi)
        cos_aoi = np.clip(cosz, 0, None)
    poa = dni * cos_aoi + dhi * (1 + np.cos(beta)) / 2 + ghi * a["pv.albedo"] * (1 - np.cos(beta)) / 2
    poa = np.where(up | (ghi > 0), np.clip(poa, 0, None), 0.0)
    t_cell = res["T2M"] + (a["pv.noct_c"] - 20.0) / 800.0 * poa
    dc = poa / 1000.0 * (1 + a["pv.temp_coeff_per_c"] * (t_cell - 25.0)) * (1 - a["pv.system_losses"])
    return np.clip(dc * a["pv.inverter_eff"], 0, 1.0)


def hub_speed(ws50, a, scale=1.0):
    return np.asarray(ws50, float) * (a["plant.hub_height_m"] / 50.0) ** a["plant.wind_shear_alpha"] * scale


def wind_output(ws50, a, scale=1.0):
    """Net output per kW installed, from the reference power curve (cubic between cut-in
    and rated, flat to cut-out), after farm losses."""
    v = hub_speed(ws50, a, scale)
    vci, vr, vco = a["wind.cut_in_ms"], a["wind.rated_ms"], a["wind.cut_out_ms"]
    p = np.where((v >= vci) & (v < vr), (v**3 - vci**3) / (vr**3 - vci**3), 0.0)
    p = np.where((v >= vr) & (v < vco), 1.0, p)
    return p * (1 - a["wind.losses"])


def wind_cf_rayleigh(v_mean_hub, a):
    """Gross-of-nothing helper kept for tests: CF for a Rayleigh distribution with the given
    mean hub-height speed, same curve and losses as wind_output()."""
    v = np.arange(0.025, 35, 0.05)
    pdf = (math.pi * v / (2 * v_mean_hub**2)) * np.exp(-math.pi * v**2 / (4 * v_mean_hub**2))
    vci, vr, vco = a["wind.cut_in_ms"], a["wind.rated_ms"], a["wind.cut_out_ms"]
    p = np.where((v >= vci) & (v < vr), (v**3 - vci**3) / (vr**3 - vci**3), 0.0)
    p = np.where((v >= vr) & (v < vco), 1.0, p)
    return float((p * pdf).sum() * 0.05 * (1 - a["wind.losses"]))


# ================================================================ dispatch
def _bisect(f, lo, hi, n=40):
    """Root of increasing f on [lo, hi]."""
    for _ in range(n):
        mid = 0.5 * (lo + hi)
        if f(mid) > 0:
            hi = mid
        else:
            lo = mid
    return 0.5 * (lo + hi)


def synth_dispatch(p, a, n_flex=6):
    """Flexible-loop dispatch. p = H2 made per hour (t/h).

    The loop runs at r = clip(p, L, S): it follows production between a floor L and its
    capacity S, and the H2 buffer absorbs the rest. Every candidate must convert ALL the
    H2 of the year (sum r = sum p) and respect the technical minimum load (L >= m*S).
    The family runs from a flat loop (S = L = mean p; smallest loop, biggest buffer) to
    the most flexible one (L = m*S; biggest loop, smallest buffer). The candidate with the
    lowest annualised loop + buffer cost is chosen.
    Returns S (t H2/h), r (per hour), buffer (t H2)."""
    total = float(p.sum())
    if total <= 0:
        return 0.0, np.zeros_like(p), 0.0
    m = a["synthesis.min_load_frac"]
    mean = total / p.size
    if m > 0:
        s_max = _bisect(lambda S: np.clip(p, m * S, S).sum() - total, mean, max(float(p.max()), mean / m))
    else:
        s_max = float(p.max())
    f = crf(a["plant.wacc"], a["plant.life_yr"])
    c_S = 8760.0 / a["synthesis.h2_t_per_t_nh3"] * a["synthesis.capex_usd_per_tpa"] * (f + a["synthesis.opex_frac"])
    c_B = 1000.0 * a["storage.h2_buffer_usd_per_kg"] * (f + a["storage.h2_buffer_opex_frac"])
    best = None
    for phi in np.linspace(0.0, 1.0, n_flex):
        S = mean + phi * (s_max - mean)
        if phi >= 1.0:
            L = m * S
        elif phi <= 0.0:
            L = S
        else:
            L = _bisect(lambda x: np.clip(p, x, S).sum() - total, m * S, S, 30)
        r = np.clip(p, L, S)
        r = r * (total / r.sum())
        level = np.cumsum(p - r)
        buf = float(max(level.max(), 0.0) - min(level.min(), 0.0))
        cost = S * c_S + buf * c_B
        if best is None or cost < best[0]:
            best = (cost, S, r, buf)
    return best[1], best[2], best[3]


def _battery_pass(supply, demand, el_mw, min_mw, e_cap, p_cap, rte):
    """Sequential battery dispatch. Priority: loop demand <- direct supply, then battery;
    surplus -> battery charge -> electrolyser (>= min load) -> curtailed.
    Returns electrolyser power, unmet loop energy (MWh/h), throughput."""
    n = supply.size
    el = np.zeros(n)
    unmet = np.zeros(n)
    eta = math.sqrt(rte)
    soc = e_cap                                           # start full (cyclic check below)
    sup, dem = supply.tolist(), demand.tolist()
    for _pass in range(2):                                # 2nd pass starts from year-end SoC
        for t in range(n):
            s, d = sup[t], dem[t]
            if s >= d:
                surplus = s - d
                ch = min(p_cap, surplus, (e_cap - soc) / eta) if e_cap > 0 else 0.0
                soc += ch * eta
                rest = surplus - ch
                el[t] = min(rest, el_mw) if rest >= min_mw else 0.0
                unmet[t] = 0.0
            else:
                need = d - s
                dis = min(p_cap, need, soc * eta) if e_cap > 0 else 0.0
                soc -= dis / eta if eta > 0 else 0.0
                unmet[t] = need - dis
                el[t] = 0.0
    return el, unmet


def dispatch(pv_cf, wind_cf, pv_mw, wind_mw, el_mw, a, process, night_mode="battery"):
    """Physical year simulation. Returns dict of arrays + scalars (no money)."""
    supply = pv_mw * pv_cf + wind_mw * wind_cf                     # MW, each hour
    e_el = a["electrolyser.kwh_per_kg_h2"]
    min_mw = a["electrolyser.min_load_frac"] * el_mw
    out = {"supply": supply, "battery_mwh": 0.0, "battery_mw": 0.0, "grid_mwh": 0.0,
           "unmet_mwh": 0.0, "S": 0.0, "buffer_t": 0.0}

    if not process["synthesis"]:
        el = np.where(supply >= min_mw, np.minimum(supply, el_mw), 0.0)
        out.update(el=el, h2=el / e_el, r=el / e_el)               # t H2/h
        return out

    e_syn = a["synthesis.kwh_per_t_nh3"] / (a["synthesis.h2_t_per_t_nh3"] * 1000.0)   # kWh per kg H2 converted

    # pass 0: "ideal" - loop power charged per kg H2, perfectly buffered (v0.1 logic)
    el = np.where(supply >= min_mw, np.minimum(supply, el_mw), 0.0)
    h2 = el / (e_el + e_syn)
    S, r, buf = synth_dispatch(h2, a)
    if night_mode == "ideal":
        out.update(el=el, h2=h2, r=r, S=S, buffer_t=buf)
        return out

    # explicit loop load, served first; iterate because loop draw depends on H2 made
    for _ in range(3):
        demand = r * e_syn                                        # MW (t/h * kWh/kg)
        if night_mode == "grid":
            direct = np.minimum(supply, demand)
            grid = demand - direct
            rest = supply - direct
            el = np.where(rest >= min_mw, np.minimum(rest, el_mw), 0.0)
            out["grid_mwh"] = float(grid.sum())
            out["battery_mwh"] = out["battery_mw"] = 0.0
        elif night_mode == "battery":
            e_cap, p_cap = _size_battery(supply, demand, a["battery.rte"])
            el, unmet = _battery_pass(supply, demand, el_mw, min_mw, e_cap, p_cap, a["battery.rte"])
            out["battery_mwh"], out["battery_mw"] = e_cap, p_cap
            out["unmet_mwh"] = float(unmet.sum())
            out["grid_mwh"] = out["unmet_mwh"]                   # backstop, costed at grid price
        else:
            raise ValueError(f"unknown night_power mode '{night_mode}'")
        h2 = el / e_el
        S, r, buf = synth_dispatch(h2, a)
    out.update(el=el, h2=h2, r=r, S=S, buffer_t=buf)
    return out


def _size_battery(supply, demand, rte):
    """Smallest battery that leaves no loop demand unmet under the dispatch rule of
    _battery_pass (charge from surplus first, discharge on deficit), over a cyclic year.
    Power = the largest hourly deficit (charge power limited to the same rating).
    Energy = the largest 'debt' below full charge: D_t = max(0, D_{t-1} + deficit/eta
    - min(surplus, P)*eta), run twice so the year wraps."""
    deficit = np.clip(demand - supply, 0, None)
    if deficit.max() <= 0:
        return 0.0, 0.0
    p_cap = float(deficit.max())
    eta = math.sqrt(rte)
    surplus = np.clip(supply - demand, 0, None)
    dl, sl = (deficit / eta).tolist(), (np.minimum(surplus, p_cap) * eta).tolist()
    D = best = 0.0
    for _pass in range(2):
        for t in range(len(dl)):
            D = D + dl[t] - sl[t]
            if D < 0:
                D = 0.0
            if D > best:
                best = D
    return best * 1.0001 + 1e-6, p_cap


# ================================================================ economics
def _pv_factor(wacc, years):
    return sum((1 + wacc) ** -y for y in years)


def economics(sim, pv_mw, wind_mw, el_mw, a, process):
    f = crf(a["plant.wacc"], a["plant.life_yr"])
    life = a["plant.life_yr"]
    h2_t = float(sim["h2"].sum())
    product_t = h2_t * process["product_per_t_h2"](a)
    capex = {
        "PV": pv_mw * 1000 * a["pv.capex_usd_per_kw"],
        "Wind": wind_mw * 1000 * a["wind.capex_usd_per_kw"],
        "Electrolyser": el_mw * 1000 * a["electrolyser.capex_usd_per_kw"],
    }
    if process["synthesis"]:
        synth_tpa = sim["S"] * 8760 / a["synthesis.h2_t_per_t_nh3"]
        capex["Synthesis"] = synth_tpa * a["synthesis.capex_usd_per_tpa"]
        capex["H2 buffer"] = sim["buffer_t"] * 1000 * a["storage.h2_buffer_usd_per_kg"]
        capex["Battery"] = sim["battery_mwh"] * 1000 * a["battery.capex_usd_per_kwh"]
    fixed_om = {
        "PV": pv_mw * 1000 * a["pv.opex_usd_per_kw_yr"],
        "Wind": wind_mw * 1000 * a["wind.opex_usd_per_kw_yr"],
        "Electrolyser": capex["Electrolyser"] * a["electrolyser.opex_frac"],
    }
    if process["synthesis"]:
        fixed_om["Synthesis"] = capex["Synthesis"] * a["synthesis.opex_frac"]
        fixed_om["H2 buffer"] = capex["H2 buffer"] * a["storage.h2_buffer_opex_frac"]
        fixed_om["Battery"] = capex["Battery"] * a["battery.opex_frac"]
    annual = {k: capex[k] * f + fixed_om[k] for k in capex}

    # electrolyser stack replacements, discounted then annualised
    el_hours = float(sim["el"].sum() / el_mw) if el_mw else 0.0   # full-load hours per year
    n_rep, years = 0, []
    if el_hours > 0:
        interval = a["electrolyser.stack_life_h"] / el_hours      # years between replacements
        y = interval
        while y < life - 1e-9:
            years.append(math.ceil(y))
            y += interval
        n_rep = len(years)
    stack = capex["Electrolyser"] * a["electrolyser.stack_replacement_frac"] * _pv_factor(a["plant.wacc"], years) * f
    annual["Electrolyser stacks"] = stack
    byears = []
    if process["synthesis"] and sim["battery_mwh"] > 0 and a["battery.life_yr"] < life:
        byears = list(range(int(a["battery.life_yr"]), int(life), int(a["battery.life_yr"])))
        annual["Battery"] += capex["Battery"] * _pv_factor(a["plant.wacc"], byears) * f
    annual["Water"] = h2_t * 1000 * a["water.l_per_kg_h2"] / 1000 * a["water.usd_per_m3"]
    annual["Grid power"] = sim["grid_mwh"] * a["grid.price_usd_per_mwh"]
    total = sum(annual.values())
    return {
        "capex_usd": capex, "capex_total_usd": sum(capex.values()),
        "annual_usd": annual, "annual_total_usd": total,
        # cash-flow view of the same costs (used by finance.py for the DCF; not part of LCOx)
        "fixed_om_usd": fixed_om,
        "variable_usd": {"Water": annual["Water"], "Grid power": annual["Grid power"]},
        "replacements": [{"item": "Electrolyser stacks", "year": y,
                          "usd": capex["Electrolyser"] * a["electrolyser.stack_replacement_frac"]} for y in years]
                        + [{"item": "Battery", "year": y, "usd": capex.get("Battery", 0.0)} for y in byears],
        "capital_charge_usd": {k: capex[k] * f for k in capex},
        "product_t": product_t, "h2_t": h2_t,
        "lcox": total / product_t if product_t > 0 else float("inf"),
        "breakdown_per_unit": {k: v / product_t for k, v in annual.items()} if product_t > 0 else {},
        "stack_replacements": n_rep,
        "synth_capacity_tpa": capex.get("Synthesis", 0.0) / a["synthesis.capex_usd_per_tpa"] if process["synthesis"] else 0.0,
    }


# ================================================================ one design
def evaluate_design(profile, pv_mw, wind_mw, el_mw, a, process, night_mode="battery"):
    sim = dispatch(profile["pv"], profile["wind"], pv_mw, wind_mw, el_mw, a, process, night_mode)
    eco = economics(sim, pv_mw, wind_mw, el_mw, a, process)
    return sim, eco


def optimise(profile, a, process, night_mode="battery", el_mw=1000.0, step=0.1, max_ratio=3.0):
    """Two-stage grid search on PV and wind MW per MW electrolyser.
    Stage 1: coarse (0.25) with the fast 'ideal' loop-power mode. Stage 2: refine at `step`
    within +/-0.25 of the stage-1 optimum using the requested night mode."""
    def lcox(i, j, mode):
        if i <= 0 and j <= 0:
            return float("inf")
        return evaluate_design(profile, i * el_mw, j * el_mw, el_mw, a, process, mode)[1]["lcox"]

    coarse = np.arange(0, max_ratio + 1e-9, 0.25)
    best = min(((lcox(i, j, "ideal"), i, j) for i in coarse for j in coarse), key=lambda t: t[0])
    _, bi, bj = best
    fine_i = np.arange(max(0, bi - 0.25), min(max_ratio, bi + 0.25) + 1e-9, step)
    fine_j = np.arange(max(0, bj - 0.25), min(max_ratio, bj + 0.25) + 1e-9, step)
    best = min(((lcox(i, j, night_mode), i, j) for i in fine_i for j in fine_j), key=lambda t: t[0])
    return round(best[1] * el_mw, 6), round(best[2] * el_mw, 6)
