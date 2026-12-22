# -*- coding: utf-8 -*-
"""Plant-design project checks (v0.4), aligned to the G10 FYP case study and the CHPE5412 decks.

Internal module: callers use feasibility.design_checks(). Plain arithmetic on an engine result,
deterministic, no network, no LLM. Every default comes from assumptions.json "design_checks"
(each with a src); nothing here invents a number.

    capacity_basis()      the capacity decision checked against the engine's plant and Oman projects
    capex_scaling()       CAPEX by capacity-factor scaling from a reference plant (Cn = C fe R^x),
                          with fixed OPEX = % of CAPEX + the engine's variable OPEX, and the same
                          after-tax DCF as the engine, side by side with the engine's bottom-up numbers
    balance_check()       hand-calculated overall mass and energy balance at the nameplate rate,
                          with % difference against simulation (e.g. HYSYS) values the user types
    constraints()         internal / external design constraints and how the tool treats each
    report_markdown()     tool outputs mapped onto the report sections of the case study
"""
import copy
import math

import engine
import finance


def _dc(a):
    return a.get("_design_checks") or {}


def _v(spec):
    return spec.get("v") if isinstance(spec, dict) else spec


def pct_diff(calc, sim):
    """|calc - sim| / |sim| x 100, the case study's '% difference' (hand calc vs HYSYS)."""
    if calc is None or sim is None or sim == 0:
        return None
    return abs(calc - sim) / abs(sim) * 100.0


# ------------------------------------------------------------------ capacity
def capacity_basis(result, a, nameplate_tpd=None, load_factor=None):
    cb = _dc(a).get("capacity_basis") or {}
    tpd = float(nameplate_tpd if nameplate_tpd is not None else _v(cb["nameplate_tpd"]))
    lf = float(load_factor if load_factor is not None else _v(cb["load_factor"]))
    h2_per = a["synthesis.h2_t_per_t_nh3"]
    target = tpd * 365.0 * lf
    prod = result["production"]["product_t_yr"]
    loop_tpa = result["design"].get("synth_capacity_tpa") or 0.0
    el_need_mw = tpd / 24.0 * h2_per * 1000.0 * a["electrolyser.kwh_per_kg_h2"] / 1000.0
    loop_mw = tpd / 24.0 * a["synthesis.kwh_per_t_nh3"] / 1000.0
    refs = []
    for r in cb.get("references", []):
        t_yr = r.get("t_yr")
        if t_yr is None and r.get("h2_tpd"):
            t_yr = r["h2_tpd"] / h2_per * 365.0          # stoichiometric NH3 equivalent at 365 d
        refs.append({"label": r["label"], "t_yr": t_yr, "ratio_to_target": t_yr / target if t_yr else None,
                     "derived": r.get("t_yr") is None, "src": r.get("src", "")})
    return {
        "nameplate_tpd": tpd, "load_factor": lf, "target_t_yr": target,
        "src": {"nameplate_tpd": (cb.get("nameplate_tpd") or {}).get("src"), "load_factor": (cb.get("load_factor") or {}).get("src")},
        "engine_output_t_yr": prod, "engine_vs_target_pct": pct_diff(prod, target),
        "engine_loop_nameplate_tpd": loop_tpa / 365.0 if loop_tpa else None,
        "engine_loop_cf": result["production"].get("synth_cf"),
        "electrolyser_mw_at_nameplate": el_need_mw, "loop_asu_mw_at_nameplate": loop_mw,
        "engine_electrolyser_mw": result["design"]["el_mw"],
        "references": refs,
        "note": ("Nameplate x 365 x load factor is the decision's annual output. The engine sizes the loop for the "
                 "hourly renewable supply, so its loop nameplate and capacity factor differ from the fixed load factor: "
                 "quote both and say which one the economics use (the engine's)."),
    }


# ------------------------------------------------------------------ CAPEX by capacity-factor scaling
def capex_scaling(result, a, ref_cost_usd=None, ref_capacity=None, new_capacity=None, exponent=None,
                  cepci_ref=None, cepci_new=None, fixed_opex_frac=None, price=None):
    cs = _dc(a).get("capex_scaling") or {}
    ref = cs.get("reference") or {}
    h2_per = a["synthesis.h2_t_per_t_nh3"]
    loop_tpa = result["design"].get("synth_capacity_tpa") or 0.0
    if loop_tpa <= 0:
        return {"ok": False, "note": "Capacity-factor scaling needs the ammonia loop (green_ammonia process)."}
    C0 = float(ref_cost_usd if ref_cost_usd is not None else ref["cost_usd"])
    Q0 = float(ref_capacity if ref_capacity is not None else ref["capacity"])
    # new capacity on the reference basis (t H2/day nameplate): the engine's synthesis-loop nameplate
    Q1_engine = loop_tpa * h2_per / 365.0
    Q1 = float(new_capacity if new_capacity is not None else Q1_engine)
    x = float(exponent if exponent is not None else _v(cs["exponent"]))
    lo_x, hi_x = _v(cs.get("exponent_bounds") or {"v": [0.3, 1.2]})
    rmax = float(_v(cs.get("max_capacity_ratio") or {"v": 10}))
    c_ref = cepci_ref if cepci_ref is not None else _v(cs.get("cepci_reference") or {})
    c_new = cepci_new if cepci_new is not None else _v(cs.get("cepci_target") or {})
    fe = (float(c_new) / float(c_ref)) if (c_ref and c_new) else 1.0
    R = Q1 / Q0
    capex = C0 * fe * R ** x
    warnings = []
    if not (1.0 / rmax <= R <= rmax):
        warnings.append(f"Capacity ratio {R:.2f} is outside 1/{rmax:g}-{rmax:g}: the six-tenths rule is not valid there (course ch.6 slide 28).")
    if not (lo_x <= x <= hi_x):
        warnings.append(f"Exponent {x:g} is outside the course range {lo_x:g}-{hi_x:g}.")
    if fe == 1.0:
        warnings.append("No CEPCI entered: cost-index ratio fe = 1, so the estimate stays in the reference cost year "
                        f"({ref.get('cost_year', '?')} USD).")

    # economics with the scaled CAPEX: fixed OPEX = frac x CAPEX, variable = the engine's (water, grid)
    ff = float(fixed_opex_frac if fixed_opex_frac is not None else _v(cs["fixed_opex_frac"]))
    prod = result["production"]["product_t_yr"]
    var = result["opex"]["variable_usd_yr"]
    r = a["plant.wacc"]
    crf = engine.crf(r, a["plant.life_yr"])
    fixed = ff * capex
    lcox = (capex * crf + fixed + var) / prod if prod > 0 else float("nan")
    eco = {"capex_total_usd": capex, "fixed_om_usd": {"Fixed OPEX": fixed}, "variable_usd": {"Variable OPEX": var},
           "replacements": [], "product_t": prod, "lcox": lcox}
    pid = result.get("process", "green_ammonia")
    prof = finance.profitability(eco, a, pid, price)

    ep = result.get("profitability") or {}
    eng = {"capex_usd": result["capex_total_usd"], "fixed_opex_usd_yr": result["opex"]["fixed_usd_yr"],
           "variable_opex_usd_yr": var, "opex_usd_yr": result["opex"]["total_usd_yr"], "lcox": result["lcox"]["value"],
           "npv_usd": ep.get("npv_usd"), "irr": ep.get("irr"), "payback_yr": ep.get("payback_yr"),
           "discounted_payback_yr": ep.get("discounted_payback_yr"), "breakeven_price": ep.get("breakeven_price"),
           "npv_marr_usd": ep.get("npv_marr_usd"), "marr_decision": ep.get("marr_decision")}
    scl = {"capex_usd": capex, "fixed_opex_usd_yr": fixed, "variable_opex_usd_yr": var, "opex_usd_yr": fixed + var,
           "lcox": lcox, "npv_usd": prof.get("npv_usd"), "irr": prof.get("irr"), "payback_yr": prof.get("payback_yr"),
           "discounted_payback_yr": prof.get("discounted_payback_yr"), "breakeven_price": prof.get("breakeven_price"),
           "npv_marr_usd": prof.get("npv_marr_usd"), "marr_decision": prof.get("marr_decision")}
    gap = pct_diff(capex, result["capex_total_usd"])
    if gap is not None and gap > 30:
        warnings.append(f"The two CAPEX methods differ by {gap:.0f}%, beyond the +/-30% of a study estimate "
                        "(Towler printed p.242): explain the gap (scope, cost year, total investment vs installed cost) "
                        "before quoting either.")
    return {
        "ok": True, "method": "Cn = C0 x fe x (Q1/Q0)^x  (course ch.6 slide 45; G10 eq. 6.1)",
        "reference": {"label": ref.get("label"), "cost_usd": C0, "capacity": Q0, "capacity_unit": ref.get("capacity_unit"),
                      "cost_year": ref.get("cost_year"), "src": ref.get("src"),
                      "user_entered": ref_cost_usd is not None or ref_capacity is not None},
        "new_capacity": Q1, "new_capacity_engine": Q1_engine, "new_capacity_basis": "engine synthesis-loop nameplate x 0.1776 / 365",
        "capacity_ratio": R, "exponent": x, "exponent_src": (cs.get("exponent") or {}).get("src"),
        "cepci_ref": c_ref, "cepci_new": c_new, "fe": fe, "cepci_src": (cs.get("cepci_reference") or {}).get("src"),
        "fixed_opex_frac": ff, "fixed_opex_src": (cs.get("fixed_opex_frac") or {}).get("src"),
        "capex_usd": capex, "capex_gap_pct": gap,
        "price": prof.get("price"), "unit": result["lcox"]["unit"],
        "engine": eng, "scaled": scl,
        "warnings": warnings,
        "note": "Same cash-flow conventions as the engine DCF (course ch.6). The scaled case has no separate stack/battery replacements: they sit inside the fixed-OPEX percentage.",
    }


# ------------------------------------------------------------------ mass and energy balance
def balance_check(a, basis_tpd=None, sim=None):
    """Overall balance of the plant at the nameplate rate: water + N2 -> NH3 + O2 (electrolysis + HB)."""
    dc = _dc(a)
    th = dc.get("thermo") or {}
    M = _v(th["molar_mass_g_per_mol"])
    tpd = float(basis_tpd if basis_tpd is not None else _v(dc["capacity_basis"]["nameplate_tpd"]))
    nh3 = tpd * 1000.0 / 24.0                                   # kg/h
    h2 = nh3 * a["synthesis.h2_t_per_t_nh3"]                    # kg/h
    n2 = nh3 * M["N2"] / (2 * M["NH3"])                         # N2 + 3 H2 -> 2 NH3
    water = h2 * M["H2O"] / M["H2"]                             # H2O -> H2 + 1/2 O2
    o2 = h2 * 0.5 * M["O2"] / M["H2"]
    m_in, m_out = water + n2, nh3 + o2
    el_mw = h2 * a["electrolyser.kwh_per_kg_h2"] / 1000.0
    loop_mw = nh3 / 1000.0 * a["synthesis.kwh_per_t_nh3"] / 1000.0
    lhv_mw = h2 * _v(th["h2_lhv_kwh_per_kg"]) / 1000.0
    rxn_mw = nh3 / M["NH3"] * abs(_v(th["dhf_nh3_kj_per_mol"])) / 3600.0   # kmol/h x MJ/kmol -> MW
    water_used = h2 * a["water.l_per_kg_h2"]                    # kg/h at 1 kg/L
    sim = sim or {}
    rows = [
        {"id": "mass_in", "item": "Mass in (water + N2)", "unit": "kg/h", "calc": m_in},
        {"id": "mass_out", "item": "Mass out (NH3 + O2)", "unit": "kg/h", "calc": m_out},
        {"id": "h2", "item": "Hydrogen to the loop", "unit": "kg/h", "calc": h2},
        {"id": "power_el", "item": "Electrolyser power", "unit": "MW", "calc": el_mw},
        {"id": "power_loop", "item": "Synthesis loop + ASU power", "unit": "MW", "calc": loop_mw},
        {"id": "loop_heat", "item": "Heat released by NH3 synthesis", "unit": "MW", "calc": rxn_mw},
    ]
    for r in rows:
        s = sim.get(r["id"])
        r["sim"] = float(s) if s is not None else None
        r["pct_diff"] = pct_diff(r["calc"], r["sim"])
    entered = [r for r in rows if r["pct_diff"] is not None]
    return {
        "basis_tpd": tpd, "basis_nh3_kg_h": nh3,
        "streams_kg_h": {"water_stoich": water, "N2": n2, "H2": h2, "NH3": nh3, "O2": o2, "water_used": water_used},
        "closure_pct": pct_diff(m_out, m_in),
        "efficiency_lhv": lhv_mw / (el_mw + loop_mw) if (el_mw + loop_mw) > 0 else None,
        "rows": rows,
        "largest_diff": max(entered, key=lambda r: r["pct_diff"]) if entered else None,
        "method": ("Overall balance counts only external feeds and products (G10 workshop slide 9). "
                   "Stoichiometry N2 + 3H2 -> 2NH3 and H2O -> H2 + 1/2 O2; power from the engine's specific "
                   "consumptions; heat of reaction from NIST dHf(NH3, g). % difference = |calc - sim| / sim x 100 "
                   "(G10 sections 5.1.5, 5.2). Investigate any difference before using the numbers downstream."),
        "src": {"thermo": {k: (v or {}).get("src") for k, v in th.items()},
                "power": [a["_meta"]["electrolyser.kwh_per_kg_h2"]["src"], a["_meta"]["synthesis.kwh_per_t_nh3"]["src"]],
                "water_used": a["_meta"]["water.l_per_kg_h2"]["src"]},
        "note": (f"Water actually used ({water_used:,.0f} kg/h at {a['water.l_per_kg_h2']:g} L/kg) exceeds the "
                 f"stoichiometric {water:,.0f} kg/h; the difference is purification reject, outside the overall balance."),
    }


# ------------------------------------------------------------------ constraints
def constraints(result, a):
    dc = _dc(a)
    used = result.get("assumptions_used") or a["_meta"]
    out = []
    for c in dc.get("constraints", []):
        row = {k: c[k] for k in ("type", "constraint", "tool", "status")}
        row["values"] = [{"key": k, "v": (used.get(k) or {}).get("v"), "unit": (used.get(k) or {}).get("unit", "")}
                         for k in c.get("keys", []) if k in used]
        out.append(row)
    return {"rows": out, "src": dc.get("constraints_src", "")}


# ------------------------------------------------------------------ report map
def _m(v, d=2):
    return "-" if v is None else f"USD {v / 1e6:,.{0 if abs(v) >= 1e8 else 1}f} M" if abs(v) < 1e9 else f"USD {v / 1e9:,.{d}f} bn"


def _n(v, d=0):
    return "-" if v is None or (isinstance(v, float) and not math.isfinite(v)) else f"{v:,.{d}f}"


def _p(v, d=1):
    return "-" if v is None else f"{v * 100:.{d}f}%"


def report_markdown(result, cap, cx, bal, cons, sm=None):
    """The case study's report order, with what the tool supplies for each section.
    sm = feasibility.site_matrix() output (optional): the location factor table in section 4."""
    u = result["lcox"]["unit"]
    p = result.get("profitability") or {}
    env = result.get("environment") or {}
    L = []
    w = L.append
    w(f"# Report map - green ammonia, {result['site']['name']}")
    w("")
    w(f"Generated by the CHPE5412 feasibility tool, engine v{result['engine_version']}. Section order follows the "
      "G10 FYP I final report (2025). Every number below is an engine or design-check output; sources are in "
      "assumptions.json. **OUT OF TOOL SCOPE** marks sections the tool cannot produce (simulation, equipment design, "
      "control, HAZOP): do them by hand or in HYSYS.")
    w("")
    w("## 1. Introduction and problem definition")
    w("- Report text (market, Oman Vision 2040, SDG 13). Not a tool output.")
    w("")
    w("## 2. Literature review and preliminary capacity")
    w(f"- Capacity decision: {_n(cap['nameplate_tpd'])} t/d x 365 x load factor {cap['load_factor']:.2f} = "
      f"**{_n(cap['target_t_yr'])} t NH3/yr**. Engine plant output: {_n(cap['engine_output_t_yr'])} t/yr "
      f"({_n(cap['engine_vs_target_pct'], 1)}% from the target).")
    for r in cap["references"]:
        w(f"- {r['label']}: {_n(r['t_yr'])} t/yr{' (derived)' if r['derived'] else ''}, "
          f"{_n(r['ratio_to_target'], 2)} x this plant. Source: {r['src']}")
    w(f"- Power at nameplate: electrolysers {_n(cap['electrolyser_mw_at_nameplate'])} MW, loop + ASU "
      f"{_n(cap['loop_asu_mw_at_nameplate'])} MW. Engine electrolyser (sized for variable supply): "
      f"{_n(cap['engine_electrolyser_mw'])} MW.")
    w("")
    w("## 3. Route selection, design basis and constraints")
    w("- Trade-off matrix: report item (FYP Ch.3). The tool fixes the route: alkaline electrolysis + Haber-Bosch.")
    w(f"- Design-basis numbers from the engine: site {result['site']['name']} ({result['site']['lat']:.3f} N, "
      f"{result['site']['lon']:.3f} E), weather year {result['data_source']['year']}, {_n(result['data_source']['hours'])} h.")
    w("- Constraints (" + cons["src"] + "):")
    w("")
    w("| Type | Constraint | How the tool treats it | Status |")
    w("|---|---|---|---|")
    for c in cons["rows"]:
        w(f"| {c['type']} | {c['constraint']} | {c['tool']} | {c['status']} |")
    w("")
    w("## 4. Process simulation, PFD and location")
    w("- HYSYS simulation and PFD: **OUT OF TOOL SCOPE**.")
    d = result["design"]
    w(f"- Block-level plant from the engine: PV {_n(d['pv_mw'])} MW, wind {_n(d['wind_mw'])} MW, electrolyser "
      f"{_n(d['el_mw'])} MW, H2 buffer {_n(d['h2_buffer_t'])} t, battery {_n(d['battery_mwh'])} MWh, synthesis loop "
      f"{_n(d['synth_capacity_tpa'])} t/yr nameplate.")
    if sm and sm.get("ok"):
        fs = sm["factors"]
        w(f"- Location: weighted site-factor matrix (scores 1-5, 5 = best; {sm['method']}). Scores and weights are "
          "judgements from the cited facts; cells without a verified fact are marked *.")
        w("")
        w("| Factor (weight) | " + " | ".join(r["site"] for r in sm["rows"]) + " |")
        w("|---|" + "---|" * len(sm["rows"]))
        for i, f in enumerate(fs):
            cells = []
            for r in sm["rows"]:
                c = r["cells"][i]
                cells.append(f"{c['score']:.1f}{'*' if c['status'] == 'flagged' else ''}")
            w(f"| {f['label']} ({f['weight']:g}) | " + " | ".join(cells) + " |")
        w("| **Weighted total** | " + " | ".join(f"**{r['weighted_total']:.2f}**" for r in sm["rows"]) + " |")
        w("| **Rank** (LCOA rank) | " + " | ".join(
            f"**{r['rank']}**" + (f" ({r['lcoa_rank']})" if r.get("lcoa_rank") else "") for r in sm["rows"]) + " |")
        w("")
        w("- Facts behind the scores (verified on the source page unless marked unverified):")
        for f in sm["facts"]:
            w(f"  - {f['site']} / {f['factor']}: {f['fact']} Source: {f['src']}, {f.get('year') or 'n.d.'}"
              f"{', ' + f['url'] if f.get('url') else ''}{'' if f.get('verified') else ' (UNVERIFIED)'}")
        w(f"- Weights: {sm['weights_src']}")
    else:
        w("- Location: the app's site comparison (section 09) ranks the four Oman sites on levelised cost; the "
          "qualitative factor table (land, port, water, community) is in the app's site-factor matrix.")
    w("")
    w("## 5. Material and energy balances, heat integration")
    w(f"- Overall balance at {_n(bal['basis_tpd'])} t/d NH3 ({_n(bal['basis_nh3_kg_h'])} kg/h):")
    w("")
    w("| Item | Hand calc | Simulation | % difference |")
    w("|---|---|---|---|")
    for r in bal["rows"]:
        w(f"| {r['item']} ({r['unit']}) | {_n(r['calc'], 1)} | {_n(r['sim'], 1) if r['sim'] is not None else 'enter HYSYS value'} | "
          f"{_n(r['pct_diff'], 2) if r['pct_diff'] is not None else '-'} |")
    w("")
    w(f"- Mass closure of the hand calc: {_n(bal['closure_pct'], 3)}%. Power-to-LHV efficiency {_p(bal['efficiency_lhv'])}.")
    w("- Unit-by-unit balances, composite curves and Aspen Energy Analyzer: **OUT OF TOOL SCOPE**.")
    w("")
    w("## 6. Preliminary economic and feasibility evaluation")
    if cx.get("ok"):
        w(f"- CAPEX by capacity-factor scaling: {cx['method']}. Reference: {cx['reference']['label']}, "
          f"{_m(cx['reference']['cost_usd'])} for {_n(cx['reference']['capacity'])} {cx['reference']['capacity_unit']} "
          f"({cx['reference']['cost_year']}). New capacity {_n(cx['new_capacity'], 1)} t H2/d, ratio {cx['capacity_ratio']:.3f}, "
          f"x = {cx['exponent']:g}, fe = {cx['fe']:.3f} -> **{_m(cx['capex_usd'])}**.")
        w(f"- Bottom-up engine CAPEX (sourced unit costs per block): **{_m(result['capex_total_usd'])}**, "
          f"AACE Class {result['capex_estimate']['class']}. Gap between the methods: {_n(cx['capex_gap_pct'], 0)}%.")
        e, s = cx["engine"], cx["scaled"]
        w("")
        w(f"| | Engine (bottom-up) | Capacity-factored |")
        w("|---|---|---|")
        w(f"| CAPEX | {_m(e['capex_usd'])} | {_m(s['capex_usd'])} |")
        w(f"| Fixed OPEX per yr | {_m(e['fixed_opex_usd_yr'])} | {_m(s['fixed_opex_usd_yr'])} ({_p(cx['fixed_opex_frac'])} of CAPEX) |")
        w(f"| Variable OPEX per yr | {_m(e['variable_opex_usd_yr'])} | {_m(s['variable_opex_usd_yr'])} |")
        w(f"| Levelised cost ({u}) | {_n(e['lcox'])} | {_n(s['lcox'])} |")
        w(f"| NPV | {_m(e['npv_usd'])} | {_m(s['npv_usd'])} |")
        w(f"| IRR | {_p(e['irr'])} | {_p(s['irr'])} |")
        if p.get("marr") is not None and p.get("price") is not None:
            w(f"| NPV at MARR {_p(p['marr'])} | {_m(e.get('npv_marr_usd'))} | {_m(s.get('npv_marr_usd'))} |")
            w(f"| Decision (IRR vs MARR) | {(e.get('marr_decision') or '-')} | {(s.get('marr_decision') or '-')} |")
        w(f"| Payback (yr from start-up) | {_n(e['payback_yr'], 1)} | {_n(s['payback_yr'], 1)} |")
        w(f"| Break-even price ({u}) | {_n(e['breakeven_price'])} | {_n(s['breakeven_price'])} |")
        w("")
        for x in cx["warnings"]:
            w(f"- Check: {x}")
    w(f"- HSE screen: water {_n((env.get('water_m3_yr') or 0) / 1e6, 2)} Mm3/yr; CO2 avoided vs grey NH3 "
      f"{_n((env.get('co2_avoided_t_yr') or 0) / 1e3)} kt/yr; Seveso and NH3 exposure items in the app section 11.")
    w("")
    w("## 7. Design and sizing of units - **OUT OF TOOL SCOPE** (reactor, columns, exchangers, tanks, pipes).")
    w("## 8. Process control and P&ID - **OUT OF TOOL SCOPE**.")
    w("## 9. Safety, HAZOP, environmental impact")
    w("- HAZOP and relief design: **OUT OF TOOL SCOPE**. Screening-level hazards: app section 11.")
    w("")
    w("## 10. Cost estimation and economic analysis")
    if p.get("price") is not None:
        w(f"- Price {_n(p['price'])} {u} ({(p.get('price_option') or {}).get('label', '')}). NPV {_m(p.get('npv_usd'))}, "
          f"IRR {_p(p.get('irr'))}, payback {_n(p.get('payback_yr'), 1)} yr, discounted payback "
          f"{_n(p.get('discounted_payback_yr'), 1)} yr, ROI {_p(p.get('roi'))}, TCI {_m(p.get('tci_usd'))}.")
    if p.get("marr") is not None and p.get("price") is not None:
        dec = p.get("marr_decision")
        w(f"- Investment decision at MARR {_p(p['marr'])} (Peters Table 8-1; discounting for the levelised cost stays at "
          f"WACC {_p((p.get('assumptions') or {}).get('plant.wacc'))}): NPV at MARR {_m(p.get('npv_marr_usd'))}, "
          f"IRR {_p(p.get('irr'))} -> **{(dec or '-').upper()}** ({p.get('marr_rule', '')}). Price for NPV = 0 at MARR: "
          f"{_n(p.get('breakeven_price_marr'))} {u}.")
    w(f"- Break-even (minimum selling) price {_n(p.get('breakeven_price'))} {u}; levelised cost {_n(result['lcox']['value'])} {u}; "
      f"break-even operating rate {_p(p.get('breakeven_operating_rate'))}.")
    w("- Sensitivity: tornado (app section 06), scenarios (07), Monte Carlo (08).")
    w("- Equipment-by-equipment costing (Peters / Turton correlations): **OUT OF TOOL SCOPE** - needs Ch.7 sizes.")
    w("")
    w("## 11. Utilities, layout, start-up")
    w(f"- Electricity and water from the engine; steam / cooling water / layout: **OUT OF TOOL SCOPE**.")
    w("")
    w("## Flagged inputs (say so in the report)")
    w("- " + (", ".join(result.get("flagged_inputs") or []) or "none"))
    return "\n".join(L) + "\n"
