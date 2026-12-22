# -*- coding: utf-8 -*-
"""Mechanical design of the main pressure equipment (v0.7): result["mech_design"] of feasibility.evaluate().

Internal module (callers use feasibility.py; contract in ENGINE.md "Mechanical design block").

Scope, said plainly
    ASME governs the MECHANICAL design only: BPVC Section VIII Division 1 (pressure vessels), Section II-D
    (allowable stresses), B31.3 (process piping). It does not govern cost estimation: the cost here is the
    Towler weight-based purchased-cost correlation + Hand / Lang installation factors (AACE-style factorial
    estimating). No code text and no II-D table is reproduced: the equations are the ones taught in every
    vessel-design text, quoted with their clause number, and every number comes from assumptions.json
    "mech_design" with its source (FLAGGED = not verified on a page this session).

Equipment, sized from the engine's own design point
    h2_buffer        compressed-H2 buffer (volume from design.h2_buffer_t, 8-100 bar envelope of the buffer cost)
    nh3_converter    ammonia synthesis converter shell (catalyst volume from the synthesis capacity)
    nh3_separator    loop separator / flash drum (Sinnott 10.9 vertical separator)
    nh3_storage      fully refrigerated atmospheric NH3 storage - API 625 / API 620 Annex R, NOT ASME VIII:
                     sized only (volume, number, diameter), no thickness and no cost

Equations (units: MPa, mm)
    UG-27(c)(1)  circumferential stress:  t = P R / (S E - 0.6 P)      valid for P <= 0.385 S E and t <= R/2
    UG-27(c)(2)  longitudinal stress:     t = P R / (2 S E + 0.4 P)
    App. 1-2     thick shell (when UG-27 is out of range): t = R (Z^0.5 - 1), Z = (S E + P) / (S E - P)
    UG-32(d)     2:1 ellipsoidal head:    t = P D / (2 S E - 0.2 P)
    UG-16(b)     minimum thickness (input ug16_min_mm) + corrosion allowance; Sinnott 2005 p.814 practical minimum
    B31.3 304.1.2  straight pipe:         t = P D / (2 (S E W + P Y)),  t_m = t + c,  nominal >= t_m / (1 - mill tol.)
    Towler       Ce = a + b S^n  (S = shell + heads mass, kg), x CEPCI(cost year) / CEPCI(basis), x material factor
"""
import copy
import math

R_GAS = 8.314462       # J/(mol K)
M_H2 = 2.01588         # g/mol
M_N2 = 28.0134
M_NH3 = 17.0305

SINNOTT_MIN_THK = [(1.0, 5.0), (2.0, 7.0), (2.5, 9.0), (3.0, 10.0), (3.5, 12.0)]   # (D up to, m) -> mm incl. 2 mm CA


# ------------------------------------------------------------------ pure formulas (tested)
def design_pressure(p_op, frac=0.10, min_margin=0.1):
    """Larger of p_op x (1 + frac) and p_op + min_margin (MPa)."""
    return max(p_op * (1.0 + frac), p_op + min_margin)


def ug27_circ(P, R, S, E):
    """UG-27(c)(1) circumferential (longitudinal-joint) thickness, same units as R."""
    return P * R / (S * E - 0.6 * P)


def ug27_long(P, R, S, E):
    """UG-27(c)(2) longitudinal (circumferential-joint) thickness."""
    return P * R / (2.0 * S * E + 0.4 * P)


def app12_thick(P, R, S, E):
    """Appendix 1-2(a)(1) thick cylinder, used when UG-27(c)(1) is out of its range."""
    Z = (S * E + P) / (S * E - P)
    return R * (math.sqrt(Z) - 1.0)


def ug32_ellipsoidal(P, D, S, E):
    """UG-32(d) 2:1 ellipsoidal head, D = inside diameter."""
    return P * D / (2.0 * S * E - 0.2 * P)


def b313_thickness(P, D, S, E=1.0, W=1.0, Y=0.4):
    """B31.3 304.1.2 eq. (3a) pressure design thickness, D = outside diameter."""
    return P * D / (2.0 * (S * E * W + P * Y))


def shell_thickness(P, R, S, E):
    """Governing shell thickness: max of the two UG-27 cases, App. 1-2 when out of range."""
    tc, tl = ug27_circ(P, R, S, E), ug27_long(P, R, S, E)
    valid = P <= 0.385 * S * E and tc <= R / 2.0
    if valid:
        return {"t_circ": tc, "t_long": tl, "t_required": max(tc, tl), "governing": "UG-27(c)(1) circumferential"
                if tc >= tl else "UG-27(c)(2) longitudinal", "ug27_valid": True}
    t = app12_thick(P, R, S, E)
    return {"t_circ": tc, "t_long": tl, "t_required": max(t, tl), "governing": "Appendix 1-2 thick shell",
            "ug27_valid": False}


def ellipsoid_head_area(d):
    """Surface area of a 2:1 ellipsoidal head (half an oblate spheroid, a = d/2, c = d/4), exact."""
    a, c = d / 2.0, d / 4.0
    e = math.sqrt(1.0 - (c / a) ** 2)
    full = 2.0 * math.pi * a * a + math.pi * c * c / e * math.log((1 + e) / (1 - e))
    return full / 2.0


def ellipsoid_head_volume(d):
    """Internal volume of one 2:1 ellipsoidal head: pi d^3 / 24."""
    return math.pi * d ** 3 / 24.0


def vessel_volume(di, l_tt):
    return math.pi / 4.0 * di ** 2 * l_tt + 2.0 * ellipsoid_head_volume(di)


def shell_mass(di, t, l_tt, rho):
    """Cylinder mass on the mean diameter (m, m, m, kg/m3)."""
    return math.pi * (di + t) * t * l_tt * rho


def head_mass(di, t, rho):
    return ellipsoid_head_area(di + t) * t * rho


def sinnott_min_thickness(di):
    for dmax, t in SINNOTT_MIN_THK:
        if di <= dmax:
            return t
    return SINNOTT_MIN_THK[-1][1]


def towler_cost(mass_kg, a, b, n):
    return a + b * mass_kg ** n


def escalate(cost, cepci_from, cepci_to):
    return cost * cepci_to / cepci_from


def gas_density(p_mpa, t_c, m_gmol, z):
    return p_mpa * 1e6 * m_gmol * 1e-3 / (z * R_GAS * (t_c + 273.15))


def h2_density(p_mpa, t_c, k):
    return gas_density(p_mpa, t_c, M_H2, 1.0 + k * p_mpa)


def settling_velocity(rho_l, rho_v):
    """Sinnott 2005 eq. 10.10: u_t = 0.07 [(rho_L - rho_v) / rho_v]^0.5 (m/s)."""
    return 0.07 * math.sqrt((rho_l - rho_v) / rho_v)


def _ceil_mm(x, step=1.0):
    return math.ceil(x / step - 1e-9) * step


# ------------------------------------------------------------------ parameters
def params(a, overrides=None):
    """{key: {"v", "unit", "src", "year", "status"}} from assumptions.json "mech_design" (+ overrides)."""
    raw = a["_mech_design"]
    out = {}
    for k, spec in raw.items():
        if k.startswith("_"):
            continue
        src = str(spec.get("src", ""))
        out[k] = {"v": copy.deepcopy(spec["v"]), "unit": spec.get("unit", ""), "src": src, "year": spec.get("year"),
                  "status": "flagged" if src.strip().upper().startswith(("FLAG", "TODO")) or not src.strip() else "sourced"}
    unknown = []
    for k, v in (overrides or {}).items():
        if k in out and not isinstance(out[k]["v"], dict):
            out[k]["v"] = float(v)
            out[k]["status"] = "override"
        else:
            unknown.append(k)
    return out, unknown


# ------------------------------------------------------------------ one ASME VIII vessel
def asme_vessel(key, label, service, p_op, t_op, material, s_key, di, l_tt, n, P, notes=None, extra=None):
    v = lambda k: P[k]["v"]
    S, E, ca = v(s_key), v("joint_eff"), v("ca_mm")
    pd = design_pressure(p_op, v("design_p_frac"), v("design_p_min_mpa"))
    td = t_op + v("design_t_margin_c")
    R_mm = di * 1000.0 / 2.0
    sh = shell_thickness(pd, R_mm, S, E)
    t_head = ug32_ellipsoidal(pd, di * 1000.0, S, 1.0)   # seamless formed head: E = 1 (Sinnott p.819)
    t_ug16 = v("ug16_min_mm") + ca
    t_prac = sinnott_min_thickness(di)
    t_shell_nom = _ceil_mm(max(sh["t_required"] + ca, t_ug16, t_prac))
    t_head_nom = _ceil_mm(max(t_head + ca, t_ug16, t_prac))
    rho = v("steel_density_kg_m3")
    m_shell = shell_mass(di, t_shell_nom / 1000.0, l_tt, rho)
    m_heads = 2.0 * head_mass(di, t_head_nom / 1000.0, rho)
    nn = list(notes or [])
    if not sh["ug27_valid"]:
        nn.append("UG-27 out of range (P > 0.385 SE or t > R/2): thick-shell Appendix 1-2 used.")
    if t_shell_nom > 38:
        nn.append(f"Shell {t_shell_nom:.0f} mm: heavy wall - check post-weld heat treatment (UCS-56) and plate/forging "
                  "availability; multi-layer or forged construction is usual above ~150 mm.")
    out = {
        "key": key, "label": label, "service": service, "code": "ASME BPVC VIII-1 (II-D allowable stress)",
        "n_vessels": int(n), "id_m": di, "tt_length_m": l_tt, "volume_m3_each": vessel_volume(di, l_tt),
        "orientation": "horizontal",   # extra may override
        "p_op_mpa": p_op, "p_design_mpa": pd,
        "p_design_rule": f"max(P_op x {1 + v('design_p_frac'):.2f}, P_op + {v('design_p_min_mpa'):g} MPa)",
        "t_op_c": t_op, "t_design_c": td, "material": material,
        "s_mpa": S, "s_key": s_key, "s_status": P[s_key]["status"], "joint_eff": E, "ca_mm": ca,
        "shell": {"t_circ_mm": sh["t_circ"], "t_long_mm": sh["t_long"], "t_required_mm": sh["t_required"],
                  "governing": sh["governing"], "ug27_valid": sh["ug27_valid"], "t_ug16_min_mm": t_ug16,
                  "t_practical_min_mm": t_prac, "t_nominal_mm": t_shell_nom,
                  "equation": "UG-27(c)(1) t = PR/(SE - 0.6P); UG-27(c)(2) t = PR/(2SE + 0.4P)"},
        "head": {"type": "2:1 ellipsoidal (seamless, E = 1)", "t_required_mm": t_head, "t_nominal_mm": t_head_nom,
                 "equation": "UG-32(d) t = PD/(2SE - 0.2P)"},
        "weight": {"shell_kg": m_shell, "heads_kg": m_heads, "each_kg": m_shell + m_heads,
                   "total_kg": (m_shell + m_heads) * n,
                   "basis": f"mean-diameter cylinder + exact 2:1 head area x nominal t x {rho:g} kg/m3; "
                            "no nozzles, supports or internals"},
        "notes": nn,
    }
    if extra:
        out.update(extra)
    return out


def _cost(vs, P, cepci_to, lang, mat_factor=1.0):
    v = lambda k: P[k]["v"]
    m = vs["weight"]["each_kg"]
    ce_basis = towler_cost(m, v("ce_a_usd"), v("ce_b_usd"), v("ce_n"))
    each = escalate(ce_basis, v("cepci_basis"), cepci_to) * mat_factor
    purchased = each * vs["n_vessels"]
    in_range = v("ce_s_min_kg") <= m <= v("ce_s_max_kg")
    if not in_range:
        vs["notes"].append(f"Vessel mass {m / 1000:,.0f} t is outside the correlation range "
                           f"({v('ce_s_min_kg'):,.0f}-{v('ce_s_max_kg'):,.0f} kg): cost EXTRAPOLATED.")
    vs["cost"] = {"ce_basis_usd_each": ce_basis, "material_factor": mat_factor,
                  "purchased_usd_each": each, "purchased_usd": purchased,
                  "installed_hand_usd": purchased * v("hand_factor_vessel"),
                  "fci_lang_usd": purchased * lang, "in_correlation_range": in_range,
                  "equation": f"Ce = {v('ce_a_usd'):,.0f} + {v('ce_b_usd'):g} S^{v('ce_n'):g} (S = {m:,.0f} kg), "
                              f"x CEPCI {cepci_to:g}/{v('cepci_basis'):g} x material {mat_factor:g}"}
    return vs["cost"]


# ------------------------------------------------------------------ B31.3 line
def b313_line(key, label, service, m_kg_s, rho, p_op, u_max, P, notes=None):
    v = lambda k: P[k]["v"]
    pd = design_pressure(p_op, v("design_p_frac"), v("design_p_min_mpa"))
    S, E, W, Y, c, tol = v("s_a106b_mpa"), v("pipe_e"), v("b313_w"), v("b313_y"), v("ca_mm"), v("pipe_mill_tol")
    q = m_kg_s / rho
    d_req = math.sqrt(4.0 * q / (math.pi * u_max))
    dims = sorted(((float(k), val) for k, val in v("pipe_dims").items()), key=lambda x: x[0])
    sch_names = ("Sch 40", "Sch 80", "Sch 160")
    pick = None
    for n_lines in (1, 2, 3, 4, 6, 8, 12, 16):
        for nps, (od, *walls) in dims:
            t = b313_thickness(pd, od, S, E, W, Y)
            t_nom_min = (t + c) / (1.0 - tol)
            for sname, w in zip(sch_names, walls):
                if w + 1e-9 < t_nom_min:
                    continue
                idm = (od - 2 * w) / 1000.0
                u = q / n_lines / (math.pi / 4 * idm ** 2)
                if u <= u_max + 1e-9:
                    pick = {"nps_in": nps, "od_mm": od, "schedule": sname, "wall_mm": w, "id_mm": od - 2 * w,
                            "n_parallel": n_lines, "velocity_ms": u, "t_pressure_mm": t, "t_min_nominal_mm": t_nom_min,
                            "t_lt_d_over_6": t < od / 6.0}
                break
            if pick:
                break
        if pick:
            break
    nn = list(notes or [])
    if pick is None:
        nn.append("No NPS 2-24 Sch 40/80/160 pipe meets both pressure and velocity: needs a custom wall or forging.")
    elif pick["n_parallel"] > 1:
        nn.append(f"Above NPS 24 at this velocity: {pick['n_parallel']} parallel lines.")
    return {"key": key, "label": label, "service": service, "code": "ASME B31.3 304.1.2",
            "material": "A106 Gr B seamless", "s_mpa": S, "e": E, "w": W, "y": Y, "c_mm": c, "mill_tol": tol,
            "p_op_mpa": p_op, "p_design_mpa": pd, "mass_flow_kg_s": m_kg_s, "density_kg_m3": rho,
            "vol_flow_m3_s": q, "velocity_limit_ms": u_max, "d_required_mm": d_req * 1000.0,
            "pick": pick, "equation": "t = PD/(2(SEW + PY)); t_m = t + c; nominal >= t_m/(1 - mill tolerance)",
            "notes": nn}


# ------------------------------------------------------------------ main
def build(result_like, a, proc, cfg=None):
    """result_like: {"design": {...}, "production": {...}, "capex_usd": {...}} from the engine run."""
    cfg = cfg or {}
    P, unknown = params(a, cfg.get("overrides"))
    v = lambda k: P[k]["v"]
    warnings = [f"mech_design override '{k}' is not a known scalar input; ignored" for k in unknown]
    d = result_like["design"]
    capex = result_like["capex_usd"]
    cepci_tab = a["_design_checks"]["capex_scaling"]["cepci_annual"]["v"]
    cy = str(int(v("cost_year")))
    if cy not in cepci_tab:
        raise ValueError(f"mech_design.cost_year {cy} has no CEPCI on file ({', '.join(cepci_tab)})")
    cepci_to = cepci_tab[cy]
    lang = a["_econ_tables"]["fci_split_fluid"]["fci"] / 100.0
    vessels, lines, comparison = [], [], []

    # ---- H2 header (both processes): electrolyser peak H2, at the buffer top pressure
    el_mw = d["el_mw"]
    h2_peak = el_mw * 1000.0 / a["electrolyser.kwh_per_kg_h2"] / 3600.0       # kg/s
    rho_h2_max = h2_density(v("h2_p_max_mpa"), v("h2_t_op_c"), v("h2_z_slope_per_mpa"))
    rho_h2_min = h2_density(v("h2_p_min_mpa"), v("h2_t_op_c"), v("h2_z_slope_per_mpa"))
    lines.append(b313_line("h2_header", "Main H2 header (compressor discharge -> buffer / loop make-up)",
                           "compressed H2, 40 degC", h2_peak, rho_h2_max, v("h2_p_max_mpa"), v("gas_velocity_ms"), P,
                           ["H2 piping: ASME B31.12 (Hydrogen Piping and Pipelines) applies a material performance "
                            "factor Mf to the B31.3-style equation; Mf is NOT applied here."]))

    buf_t = d.get("h2_buffer_t") or 0.0
    if proc.get("synthesis") and buf_t > 0:
        # ---- H2 buffer vessels
        work = rho_h2_max - rho_h2_min
        V_need = buf_t * 1000.0 / work
        di, lmax = v("h2_vessel_id_m"), v("max_tt_length_m")
        n = max(1, math.ceil(V_need / vessel_volume(di, lmax) - 1e-9))
        l_tt = (V_need / n - 2 * ellipsoid_head_volume(di)) / (math.pi / 4 * di ** 2)
        hb = asme_vessel("h2_buffer", "H2 buffer storage vessels", "compressed H2, cyclic 8-100 bar",
                         v("h2_p_max_mpa"), v("h2_t_op_c"), "SA-516 Gr 70 (normalised)", "s_sa516_70_mpa", di, l_tt, n, P,
                         notes=["Daily pressure cycling in H2: VIII-1 has no fatigue analysis - hydrogen-assisted fatigue "
                                "crack growth needs VIII-2 Part 5 / VIII-3 KD-10 type assessment at detailed design.",
                                "At this scale real projects use buried pipe storage (the engine's cost basis, Papadias "
                                "2021) or salt caverns, not shop vessels."],
                         extra={"orientation": "horizontal",
                                "sizing": {"h2_stored_t": buf_t, "rho_max_kg_m3": rho_h2_max, "rho_min_kg_m3": rho_h2_min,
                                           "working_kg_per_m3": work, "volume_needed_m3": V_need,
                                           "basis": "usable H2 = V (rho(Pmax) - rho(Pmin)), Z = 1 + kP fitted to NIST"}})
        c = _cost(hb, P, cepci_to, lang)
        vessels.append(hb)
        eng = capex.get("H2 buffer", 0.0)
        comparison.append({"item": "H2 buffer", "engine_block": "H2 buffer", "engine_usd": eng,
                           "mech_purchased_usd": c["purchased_usd"], "mech_installed_usd": c["installed_hand_usd"],
                           "diff_usd": c["installed_hand_usd"] - eng,
                           "ratio": c["installed_hand_usd"] / eng if eng else None, "like_for_like": True,
                           "mech_usd_per_kg_stored": c["installed_hand_usd"] / (buf_t * 1000.0),
                           "engine_usd_per_kg_stored": a["storage.h2_buffer_usd_per_kg"],
                           "note": "Engine = buried-pipe storage (Papadias 2021, 516 USD/kg); mech = above-ground "
                                   "ASME VIII vessels, Hand-installed."})

        # ---- converter
        tpd = d["synth_capacity_tpa"] / 365.0
        n_c = max(1, math.ceil(tpd / v("conv_max_tpd") - 1e-9))
        cat = tpd / n_c / v("conv_sty_tpd_per_m3")
        Vs = cat / v("conv_cat_frac")
        dc = v("conv_id_m")
        lc = max(dc, (Vs - 2 * ellipsoid_head_volume(dc)) / (math.pi / 4 * dc ** 2))
        p_loop = v("loop_p_mpa")
        ph2 = 0.75 * (1 - v("y_nh3_sep_vap")) * p_loop
        cv_notes = [f"Hydrogen attack: H2 partial pressure ~{ph2:.1f} MPa at the inlet. Plain carbon steel is only safe "
                    "well below its API RP 941 (Nelson curve) limit; 2.25Cr-1Mo selected - check the current API 941 "
                    "curve at this pH2 and the design temperature.",
                    "Cold-wall converter assumed: the shell sees cool inlet gas; the hot catalyst basket is internal."]
        if lc > v("max_tt_length_m"):
            cv_notes.append(f"Converter length {lc:.1f} m exceeds max_tt_length_m: raise conv_id_m or n.")
        cv = asme_vessel("nh3_converter", "Ammonia synthesis converter (pressure shell)", "3:1 H2/N2 + NH3, ~200 bar",
                         p_loop, v("conv_shell_t_op_c"), "SA-387 Gr 22 Cl 2 (2.25Cr-1Mo)", "s_sa387_22_2_mpa", dc, lc, n_c, P,
                         notes=cv_notes,
                         extra={"orientation": "vertical",
                                "sizing": {"capacity_tpd": tpd, "tpd_per_converter": tpd / n_c, "catalyst_m3_each": cat,
                                           "shell_volume_m3_each": Vs, "h2_partial_pressure_mpa": ph2}})
        _cost(cv, P, cepci_to, lang, v("mat_factor_crmo"))
        vessels.append(cv)

        # ---- separator (one per converter train), Sinnott 10.9 vertical separator
        L_mol = tpd / n_c * 1000.0 / 86400.0 / (M_NH3 * 1e-3)            # mol/s NH3 condensed (= product)
        yo, yv = v("y_nh3_conv_out"), v("y_nh3_sep_vap")
        F = L_mol * (1 - yv) / (yo - yv)
        V_mol = F - L_mol
        Mv = (1 - yv) * (0.75 * M_H2 + 0.25 * M_N2) + yv * M_NH3
        rho_v = gas_density(p_loop, v("sep_t_op_c"), Mv, v("loop_gas_z"))
        rho_l = v("rho_nh3_liq_sep_kg_m3")
        Qv = V_mol * Mv * 1e-3 / rho_v
        ut = settling_velocity(rho_l, rho_v)
        us = ut if v("sep_demister") else 0.15 * ut
        dv = math.ceil(math.sqrt(4 * Qv / (math.pi * us)) * 10 - 1e-9) / 10.0
        QL = L_mol * M_NH3 * 1e-3 / rho_l
        h_liq = QL * v("sep_holdup_min") * 60.0 / (math.pi / 4 * dv ** 2)
        hv = h_liq + max(dv / 2, 0.6) + max(dv, 1.0) + (0.4 if v("sep_demister") else 0.0)
        sp = asme_vessel("nh3_separator", "Ammonia loop separator (flash drum)", "loop gas + liquid NH3, refrigerated",
                         p_loop, v("sep_t_op_c"), "SA-516 Gr 70, normalised + impact tested", "s_sa516_70_mpa", dv, hv,
                         n_c, P,
                         notes=[f"MDMT {v('sep_t_op_c'):g} degC: impact-test requirements per UCS-66 / UG-84.",
                                "Anhydrous NH3 can stress-corrosion-crack carbon steel: PWHT and a small water content "
                                "are the usual mitigations - check at detailed design."],
                         extra={"orientation": "vertical", "mdmt_c": v("sep_t_op_c"),
                                "sizing": {"gas_mol_s": V_mol, "gas_m3_s": Qv, "gas_density_kg_m3": rho_v,
                                           "liquid_density_kg_m3": rho_l, "u_t_ms": ut, "u_s_ms": us,
                                           "liquid_m3_s": QL, "liquid_height_m": h_liq,
                                           "converter_feed_mol_s": F,
                                           "method": "Sinnott 2005 eqs 10.10-10.11 + Fig 10.51a proportions, "
                                                     f"{v('sep_holdup_min'):g} min liquid hold-up"}})
        _cost(sp, P, cepci_to, lang)
        vessels.append(sp)
        syn = capex.get("Synthesis", 0.0)
        inst = cv["cost"]["installed_hand_usd"] + sp["cost"]["installed_hand_usd"]
        comparison.append({"item": "Converter + separator", "engine_block": "Synthesis", "engine_usd": syn,
                           "mech_purchased_usd": cv["cost"]["purchased_usd"] + sp["cost"]["purchased_usd"],
                           "mech_installed_usd": inst, "diff_usd": inst - syn,
                           "ratio": inst / syn if syn else None, "like_for_like": False,
                           "note": "Not like-for-like: the engine's Synthesis block (IEA 744 USD per t/yr) also holds the "
                                   "ASU, compressors, loop exchangers and refrigeration; the ratio is the share these "
                                   "two vessels take of it."})

        # ---- loop lines
        lines.append(b313_line("loop_gas", "Synthesis loop gas, cold side (separator -> circulator -> converter inlet)",
                               "3:1 H2/N2, ~40 degC", V_mol * Mv * 1e-3,
                               gas_density(p_loop, 40.0, Mv, v("loop_gas_z")), p_loop, v("gas_velocity_ms"), P,
                               [f"Per converter train ({n_c} train(s)). The hot converter-outlet line needs Cr-Mo and "
                                "creep-range allowables - not sized here."]))
        lines.append(b313_line("nh3_liquid", "Liquid NH3, separator -> let-down", "liquid NH3, -10 degC",
                               L_mol * M_NH3 * 1e-3, rho_l, p_loop, v("liquid_velocity_ms"), P,
                               [f"Per converter train ({n_c} train(s))."]))

        # ---- refrigerated NH3 storage (API 625 / 620 Annex R) - sized only
        avg_tpd = result_like["production"]["product_t_yr"] / 365.0
        m_store = avg_tpd * v("nh3_storage_days")
        n_t = max(1, math.ceil(m_store / v("nh3_tank_max_t") - 1e-9))
        V_t = m_store / n_t / v("rho_nh3_liq_tank_kg_m3") * 1000.0 / v("nh3_tank_fill")
        D_t = math.sqrt(4 * V_t / (math.pi * v("nh3_tank_height_m")))
        vessels.append({"key": "nh3_storage", "label": "Refrigerated NH3 storage tanks", "service": "liquid NH3, atmospheric",
                        "code": "API 625 (refrigerated tank systems) / API 620 Annex R - NOT ASME VIII",
                        "n_vessels": n_t, "t_op_c": v("nh3_tank_t_c"), "p_op_mpa": 0.1013,
                        "stored_t": m_store, "stored_t_each": m_store / n_t, "volume_m3_each": V_t,
                        "diameter_m": D_t, "liquid_height_m": v("nh3_tank_height_m"),
                        "material": "low-temperature steel (e.g. impact-tested C-Mn), double integrity - per API 625",
                        "cost": None,
                        "notes": ["Sized only: shell thickness and cost need API 620 Annex R / API 625 design and a "
                                  "refrigerated-tank cost source (none on file).",
                                  "The engine CAPEX has no NH3 storage line: this is a real gap in the plant cost."]})
        comparison.append({"item": "NH3 storage", "engine_block": None, "engine_usd": 0.0, "mech_purchased_usd": None,
                           "mech_installed_usd": None, "diff_usd": None, "ratio": None, "like_for_like": False,
                           "note": "Not costed by the engine nor here (no sourced correlation) - a CAPEX gap to state."})

    asme = [x for x in vessels if x.get("cost")]
    tot_p = sum(x["cost"]["purchased_usd"] for x in asme)
    tot_i = sum(x["cost"]["installed_hand_usd"] for x in asme)
    flagged = sorted(k for k, m in P.items() if m["status"] == "flagged")
    if any(not x["cost"]["in_correlation_range"] for x in asme):
        warnings.append("mech_design: some vessel masses are outside the cost correlation range (extrapolated).")
    hook = None
    if proc.get("synthesis") and buf_t > 0:
        hook = {"storage.h2_buffer_usd_per_kg": comparison[0]["mech_usd_per_kg_stored"]}
    return {
        "scope": ("ASME BPVC VIII-1 / II-D / B31.3 govern the mechanical design (thickness, material, joints); the cost "
                  "is Towler weight-based purchased cost + Hand / Lang factors (AACE-style factorial), not ASME. "
                  "Refrigerated NH3 tanks are API 625 / 620. Preliminary (Class 4-5) sizing: no nozzles, supports, "
                  "wind/seismic, external pressure or fatigue."),
        "vessels": vessels, "piping": lines,
        "cost": {"cepci_basis": v("cepci_basis"), "cepci_to": cepci_to, "cost_year": int(v("cost_year")),
                 "escalation": cepci_to / v("cepci_basis"), "hand_factor": v("hand_factor_vessel"), "lang_factor": lang,
                 "lang_src": "Peters2003 Table 6-9 fluid plant: FCI = 504% of delivered equipment (econ_tables)",
                 "purchased_total_usd": tot_p, "installed_hand_total_usd": tot_i, "fci_lang_total_usd": tot_p * lang},
        "comparison": comparison,
        "use_for_capex": bool(cfg.get("use_for_capex", False)),
        "capex_hook": hook,
        "inputs": P,
        "flagged_inputs": flagged,
        "warnings": warnings,
    }
