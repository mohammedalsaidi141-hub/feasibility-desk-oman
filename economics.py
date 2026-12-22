# -*- coding: utf-8 -*-
"""Textbook economics block (v0.6): result["economics"] of feasibility.evaluate().

Internal module (callers use feasibility.py; contract in ENGINE.md). Plain arithmetic, deterministic.

Blocks
    total_product_cost  Peters-style itemised TPC build-up (manufacturing cost + general expenses), USD/yr,
                        full design output. Factors: Sinnott 2005 Table 6.6 and the Turton-style factor table
                        reproduced in LibreTexts ch.6 (Peters Table 6-17 itself was not on file, so it is not
                        cited), applied to the process-section FCI only; power blocks keep the engine's O&M.
                        Reconciliation with the LCOx line by line. Turton COM_d is returned as a check.
    income              steady-state income statement (TR, TPC, gross profit, tax, net profit) + the yearly
                        cash_flow_table rebuilt from finance.cash_flows (same basis as profitability: NPV equal).
    breakeven_chart     fixed / variable split that profitability uses internally, with TR and TC series.
    fci_breakdown       Peters Table 6-9 (fluid plant) split of the engine CAPEX (taken as FCI), ISBL/OSBL,
                        direct/indirect, contingency check, start-up, WC, TCI.
    o2_credit           O2 by-product (7.936 kg/kg H2); price unsourced -> 0, off by default.
    metrics             PVR, EAW/EAC, depreciation straight-line vs MACRS 7-yr (NPV/IRR under both).

Nothing here changes the LCOx, the CAPEX or the profitability block.
"""
import math

import engine
import location
import finance

DEP_METHODS = ("straight_line", "macrs7")


def _npv(cfs, r):
    return sum(cf / (1 + r) ** t for t, cf in enumerate(cfs))


def _meta_src(a, key):
    return a["_meta"][key]["src"]


# ------------------------------------------------------------------ O2 credit
def o2_credit(eco, a, enabled):
    t = a["_econ_tables"]["o2_kg_per_kg_h2"]
    k = t["v"]
    o2_t = eco["h2_t"] * k
    price = a["economics.o2_price_usd_per_t"]
    status = a["_meta"]["economics.o2_price_usd_per_t"]["status"]
    credit = o2_t * price if enabled else 0.0
    return {"enabled": bool(enabled), "kg_o2_per_kg_h2": k, "ratio_src": t["src"],
            "o2_t_yr": o2_t, "price_usd_per_t": price, "price_status": status,
            "price_src": _meta_src(a, "economics.o2_price_usd_per_t"),
            "credit_usd_yr": credit,
            "credit_usd_per_t_product": credit / eco["product_t"] if eco["product_t"] > 0 else None,
            "note": ("O2 is vented in the base case (no compression, storage or buyer is costed). The credit is "
                     "revenue only; switch on with config economics.o2_credit = true and set "
                     "overrides['economics.o2_price_usd_per_t'] to a sourced price.")}


# ------------------------------------------------------------------ TPC
POWER_BLOCKS = ("PV", "Wind", "Battery")   # carry their own sourced all-in O&M; no chemical-plant factors on them
FACTOR_EXEMPT = ("H2 buffer",)              # O&M source already covers property tax + insurance + labour (v0.8a)


def total_product_cost(eco, a, process_id, product=None):
    """Peters-structure TPC. Chemical-plant factors (% of FCI, % of maintenance) are applied ONLY to the
    process-section FCI (electrolyser, synthesis loop incl. ASU, H2 buffer); the power blocks (PV, wind,
    battery) carry only the engine's own sourced O&M. No term is a fraction of TPC (no compounding).
    v0.8: raw materials and utilities are summed generically from eco["raw_material_items"] /
    eco["utility_items"] (Power-to-X default: Water / Grid power, unchanged); product = factored spec
    (n_np, n_p = particulate-processing steps for the labour correlation)."""
    fci = eco["capex_total_usd"]
    capex = eco["capex_usd"]
    fci_p = sum(v for k, v in capex.items() if k not in POWER_BLOCKS)
    fci_pw = fci - fci_p
    N = a["plant.life_yr"]
    r = a["plant.wacc"]
    P = eco["product_t"]
    if product is not None and product.get("n_np") is not None:
        key_np = None
        n_np = float(product["n_np"])
        n_p = float(product.get("n_p") or 0)
        np_src = product.get("n_np_src") or "product definition"
    else:
        key_np = f"economics.n_np_{process_id}" if f"economics.n_np_{process_id}" in a else "economics.n_np_green_ammonia"
        n_np = a[key_np]
        n_p = 0.0
        np_src = None
    n_ol_raw = math.sqrt(6.29 + 31.7 * n_p ** 2 + 0.23 * n_np)
    positions = math.ceil(n_ol_raw - 1e-12)
    operators = math.ceil(positions * a["economics.operators_per_position"] - 1e-12)
    col = operators * a["economics.operator_wage_usd_yr"]
    # v0.8a: an empty list (factored product with no utilities) stays empty - no Power-to-X fallback names leak in
    raw_names = eco["raw_material_items"] if "raw_material_items" in eco else ["Water"]
    util_names = eco["utility_items"] if "utility_items" in eco else ["Grid power"]
    # v0.8a: blocks whose sourced O&M already includes property tax, insurance and labour (Papadias2021 Table 2 for
    # the H2 buffer) get no textbook FCI factors on top (insurance, local taxes, royalties, administration)
    fci_f = fci_p - sum(v for k, v in capex.items() if k in FACTOR_EXEMPT)
    exempt_txt = ", ".join(k for k in capex if k in FACTOR_EXEMPT)
    raw = sum(eco["variable_usd"].get(k, 0.0) for k in raw_names)
    util = sum(eco["variable_usd"].get(k, 0.0) for k in util_names)
    om_p = sum(v for k, v in eco["fixed_om_usd"].items() if k not in POWER_BLOCKS)
    om_pw = sum(v for k, v in eco["fixed_om_usd"].items() if k in POWER_BLOCKS)
    repl_avg = sum(x["usd"] for x in eco["replacements"]) / N if N > 0 else 0.0
    dep_n = max(1, int(round(a["finance.depreciation_yr"])))
    dep = fci / dep_n
    S = lambda k: _meta_src(a, k)
    names_p = ", ".join(k for k in capex if k not in POWER_BLOCKS)
    names_pw = ", ".join(k for k in capex if k in POWER_BLOCKS)
    factored = eco.get("engine") == "factored"

    items = []

    def add(key, label, group, usd, basis, src, added):
        items.append({"key": key, "label": label, "group": group, "usd_yr": usd, "basis": basis, "src": src,
                      "in_engine_lcox": not added})

    f = lambda k: a[k]
    # A. direct production costs
    if factored:
        add("raw_materials", "Raw materials (" + (", ".join(raw_names) or "none") + ")", "direct", raw,
            "sum of quantity per t x price x output", eco.get("variable_src", {}).get("raw", "product definition"), False)
        add("utilities", "Utilities (" + (", ".join(util_names) or "none entered") + ")", "direct", util,
            "sum of quantity per t x price x output", eco.get("variable_src", {}).get("util", "product definition"), False)
    else:
        add("raw_materials", "Raw materials (process water)", "direct", raw,
            "engine: water use x water price", S("water.usd_per_m3"), False)
        add("utilities", "Utilities (grid power bought)", "direct", util,
            "engine: grid MWh x tariff (renewable power is owned capital, not a utility bill)", S("grid.price_usd_per_mwh"), False)
    np_txt = (f"6.29 + 31.7 x {n_p:g}^2 + 0.23 x {n_np:g}" if n_p else f"6.29 + 0.23 x {n_np:g}")
    sec = " (whole plant)" if factored else " (process section)"
    fci_lab = "FCI" if factored else ("process FCI excl. " + exempt_txt if exempt_txt else "process FCI")
    exempt_note = "" if factored or not exempt_txt else \
        f"; {exempt_txt} left out: its sourced O&M already includes property tax, insurance and labour (Papadias2021 Table 2)"
    add("operating_labour", "Operating labour" + sec, "direct", col,
        f"N_OL = ({np_txt})^0.5 = {n_ol_raw:.2f} -> {positions} positions x "
        f"{f('economics.operators_per_position'):g} -> {operators} operators x {f('economics.operator_wage_usd_yr'):,.0f} USD/yr",
        S("economics.operators_per_position") + " | wage: " + S("economics.operator_wage_usd_yr") + " | N_np: "
        + (S(key_np) if key_np else np_src), True)
    add("supervision", "Direct supervision and clerical labour", "direct", f("economics.supervision_frac_ol") * col,
        f"{f('economics.supervision_frac_ol'):g} x operating labour", S("economics.supervision_frac_ol"), True)
    if factored:
        add("maintenance_process", "Maintenance and repairs (whole plant)", "direct", om_p,
            f"{f('factored.maintenance_frac'):g} x FCI", S("factored.maintenance_frac"), False)
    else:
        add("maintenance_process", f"Maintenance and repairs - process section ({names_p})", "direct", om_p,
            "engine fixed O&M for the process blocks (sourced % of CAPEX per block)",
            "engine inputs electrolyser.opex_frac, synthesis.opex_frac, storage.h2_buffer_opex_frac", False)
        add("om_power_blocks", f"O&M - power blocks ({names_pw}), engine all-in rate", "direct", om_pw,
            "engine fixed O&M (sourced per-kW / % of CAPEX rates, all-in: no textbook factors applied on top)",
            "engine inputs pv.opex_usd_per_kw_yr, wind.opex_usd_per_kw_yr, battery.opex_frac", False)
        add("replacements", "Stack / battery replacements (average per year)", "direct", repl_avg,
            "engine replacement schedule, total / plant life (undiscounted)",
            S("electrolyser.stack_replacement_frac") if "electrolyser.stack_replacement_frac" in a["_meta"] else "engine", False)
    add("operating_supplies", "Operating supplies" + sec, "direct", f("economics.supplies_frac_maint") * om_p,
        f"{f('economics.supplies_frac_maint'):g} x " + ("maintenance" if factored else "process-section maintenance"),
        S("economics.supplies_frac_maint"), True)
    add("lab_charges", "Laboratory charges", "direct", f("economics.lab_frac_ol") * col,
        f"{f('economics.lab_frac_ol'):g} x operating labour", S("economics.lab_frac_ol"), True)
    add("royalties", "Patents and royalties" + sec, "direct", f("economics.royalties_frac_fci") * fci_f,
        f"{f('economics.royalties_frac_fci'):g} x {fci_lab}{exempt_note}", S("economics.royalties_frac_fci"), True)
    # B. fixed charges
    add("depreciation", "Depreciation (straight line, whole FCI)", "fixed", dep,
        f"FCI / {dep_n} yr (charged in operation years 1-{dep_n}; 0 after)", S("finance.depreciation_yr"), False)
    add("local_taxes", "Local (property) taxes" + sec, "fixed", f("economics.local_tax_frac_fci") * fci_f,
        f"{f('economics.local_tax_frac_fci'):g} x {fci_lab}" + (" (no property tax in Oman)" if f("economics.local_tax_frac_fci") == 0 else ""),
        S("economics.local_tax_frac_fci"), True)
    add("insurance", "Insurance" + sec, "fixed", f("economics.insurance_frac_fci") * fci_f,
        f"{f('economics.insurance_frac_fci'):g} x {fci_lab}" + ("" if factored else
                                                             " (power-block insurance is inside its all-in O&M rate)") + exempt_note,
        S("economics.insurance_frac_fci"), True)
    # v0.9 location: rent for the leased plot (Peters fixed charges: rent). Land is leased, never bought, so it is not
    # in the FCI (no double counting) and nothing is recovered at the end of life.
    _li = location.land_item(a.get("_location"))
    if _li:
        items.append(_li)
    # C. plant overhead
    add("plant_overhead", "Plant overhead", "overhead", f("economics.overhead_frac_ol") * col,
        f"{f('economics.overhead_frac_ol'):g} x operating labour", S("economics.overhead_frac_ol"), True)
    mc = sum(i["usd_yr"] for i in items)
    # D. general expenses - no %-of-TPC terms: distribution and R&D on the process-section cash manufacturing cost
    admin = f("economics.admin_frac_ol") * col + f("economics.admin_frac_fci") * fci_f
    base_ge = sum(i["usd_yr"] for i in items if i["key"] not in ("depreciation", "om_power_blocks"))
    # parameter names keep "_frac_tpc" (v0.6 keys); the base used is the cash manufacturing cost, stated below
    f_ds, f_rd = f("economics.distribution_frac_tpc"), f("economics.rnd_frac_tpc")
    add("administration", "Administrative costs", "general", admin,
        f"{f('economics.admin_frac_ol'):g} x operating labour + {f('economics.admin_frac_fci'):g} x {fci_lab}",
        S("economics.admin_frac_ol"), True)
    add("distribution_selling", "Distribution and selling", "general", f_ds * base_ge,
        (f"{f_ds:g} x cash manufacturing cost ({base_ge / 1e6:,.1f} M USD/yr: all manufacturing items except "
         "depreciation) - applied to the cash manufacturing cost, not to TPC, so nothing compounds") if factored else
        (f"{f_ds:g} x process-section cash manufacturing cost ({base_ge / 1e6:,.1f} M USD/yr: all manufacturing items "
         "except depreciation and power-block O&M) - applied to the cash manufacturing cost, not to TPC, so nothing compounds"),
        S("economics.distribution_frac_tpc"), True)
    add("rnd", "Research and development", "general", f_rd * base_ge,
        f"{f_rd:g} x the same base", S("economics.rnd_frac_tpc"), True)
    general = sum(i["usd_yr"] for i in items if i["group"] == "general")
    tpc = mc + general
    groups = {g: sum(i["usd_yr"] for i in items if i["group"] == g) for g in ("direct", "fixed", "overhead", "general")}
    added = sum(i["usd_yr"] for i in items if not i["in_engine_lcox"])

    # reconciliation with the engine's levelised cost (same design, same output)
    f_crf = engine.crf(r, N)
    cap_rec = fci * f_crf
    repl_ann = sum(x["usd"] / (1 + r) ** x["year"] for x in eco["replacements"]) * f_crf
    lcox_tot = eco["annual_total_usd"]
    lines = [
        {"line": "Capital: straight-line depreciation (FCI/%d) in TPC vs capital recovery FCI x CRF(%.3f, %d) in LCOx"
                 % (dep_n, r, N), "tpc_usd_yr": dep, "lcox_usd_yr": cap_rec, "diff_usd_yr": dep - cap_rec},
        {"line": "Replacements: undiscounted average in TPC vs discounted + annualised in LCOx",
         "tpc_usd_yr": repl_avg, "lcox_usd_yr": repl_ann, "diff_usd_yr": repl_avg - repl_ann},
        {"line": "Fixed O&M (all blocks) and water + grid: identical", "tpc_usd_yr": om_p + om_pw + raw + util,
         "lcox_usd_yr": om_p + om_pw + raw + util, "diff_usd_yr": 0.0},
    ]
    for i in items:
        if not i["in_engine_lcox"]:
            lines.append({"line": "Added textbook item: " + i["label"], "tpc_usd_yr": i["usd_yr"], "lcox_usd_yr": 0.0,
                          "diff_usd_yr": i["usd_yr"]})
    tpc_crf = tpc - dep + cap_rec
    recon = {
        "lcox_usd_per_t": lcox_tot / P if P > 0 else None,
        "tpc_usd_per_t": tpc / P if P > 0 else None,
        "tpc_capital_recovery_basis_usd_per_t": tpc_crf / P if P > 0 else None,
        "ratio_tpc_to_lcox": tpc / lcox_tot if lcox_tot > 0 else None,
        "ratio_tpc_crf_to_lcox": tpc_crf / lcox_tot if lcox_tot > 0 else None,
        "lines": [dict(l, diff_usd_per_t=l["diff_usd_yr"] / P if P > 0 else None) for l in lines],
        "check": "tpc - lcox x output == sum(diff_usd_yr) (tested)",
        "note": ("TPC is the Peters depreciation-year view: a 7-yr straight-line write-off is heavier than the "
                 "25-yr capital recovery the LCOx uses, so TPC/t sits above LCOx/t in years 1-7 and below it after. "
                 "On the capital-recovery basis the only difference is the added textbook items."),
    }
    com_d = 0.180 * fci + 2.73 * col + 1.23 * (util + 0.0 + raw)
    com_d_p = 0.180 * fci_p + 2.73 * col + 1.23 * (util + raw) + om_pw
    return {
        "items": items,
        "direct_production_usd_yr": groups["direct"], "fixed_charges_usd_yr": groups["fixed"],
        "plant_overhead_usd_yr": groups["overhead"],
        "manufacturing_cost": mc, "general_expenses": general, "total": tpc,
        "total_excl_depreciation": tpc - dep,
        "per_unit": {"total": tpc / P, "manufacturing_cost": mc / P, "general_expenses": general / P} if P > 0 else None,
        "fci_split": {"process_fci_usd": fci_p, "power_fci_usd": fci_pw, "process_blocks": names_p,
                      "factor_fci_usd": fci_f, "factor_exempt_blocks": exempt_txt,
                      "power_blocks": names_pw,
                      "rule": "chemical-plant factors only on the process FCI; power blocks carry the engine's "
                              "sourced all-in O&M"},
        "labour": {"n_np": n_np, "n_ol_per_shift": n_ol_raw, "positions": positions, "operators": operators,
                   "wage_usd_yr": f("economics.operator_wage_usd_yr"), "col_usd_yr": col,
                   "n_p": n_p,
                   "equation": "N_OL = (6.29 + 31.7 P^2 + 0.23 N_np)^0.5, " + (f"P = {n_p:g} (particulate steps)" if n_p else "P = 0 (no solids)")},
        "engine_cash_cost_usd_yr": om_p + om_pw + raw + util + repl_avg,
        "added_over_engine_usd_yr": added,
        "reconciliation": recon,
        "turton_com_d": {"value_usd_yr": com_d,
                         "equation": "COM_d = 0.180 FCI + 2.73 C_OL + 1.23 (C_UT + C_WT + C_RM)",
                         "inputs": {"fci": fci, "c_ol": col, "c_ut": util, "c_wt": 0.0, "c_rm": raw},
                         "ratio_to_tpc_excl_dep": com_d / (tpc - dep) if tpc - dep > 0 else None,
                         "process_section_value_usd_yr": com_d_p,
                         "process_section_basis": "0.180 x process FCI + 2.73 C_OL + 1.23 (C_UT + C_RM) + power-block O&M",
                         "src": "LT2023ch6 section 6.5 (Cost of Manufacturing = 0.180 FCI + 1.23 (C_RM + C_WT + C_UT) "
                                "+ 2.73 C_OL + depreciation 0.1 FCI); Turton book page not checked",
                         "note": "Chemical-plant correlation. On the whole FCI it is meaningless for a PV/wind-dominated "
                                 "plant; the process-section value is the comparable one."},
        "method": (("Peters-style structure (CHPE5412ch6 slide 52: TPC = manufacturing cost + general expenses). "
                    "Factors from Sinnott2005 Table 6.6 and LT2023ch6 (Peters Table 6-17 not on file), applied to the "
                    "whole factored FCI. Distribution and R&D are fractions of the cash manufacturing cost, not of TPC, "
                    "so nothing compounds.") if factored else
                   ("Peters-style structure (CHPE5412ch6 slide 52: TPC = manufacturing cost + general expenses). "
                    "Factors from Sinnott2005 Table 6.6 and LT2023ch6 (Peters Table 6-17 not on file), applied only to "
                    "the process section (electrolyser, synthesis loop incl. ASU, H2 buffer); PV, wind and battery carry "
                    "the engine's sourced all-in O&M only. Distribution and R&D are fractions of the process-section "
                    "cash manufacturing cost, not of TPC, so nothing compounds. LCOx unchanged.")),
    }


# ------------------------------------------------------------------ depreciation schedules
def dep_schedule(a, method):
    if method == "macrs7":
        return list(a["_econ_tables"]["macrs_7yr"]["v"])
    if method == "straight_line":
        n = max(1, int(round(a["finance.depreciation_yr"])))
        return [1.0 / n] * n
    raise ValueError(f"economics.depreciation must be one of {', '.join(DEP_METHODS)}, got '{method}'")


def _table(eco, a, price, sched, extra_rev, extras=None):
    rows, cfs, x = finance.cash_flows(eco, a, price, dep_schedule=sched, extra_revenue_usd_yr=extra_rev, extras=extras)
    r = a["plant.wacc"]
    out, cum = [], 0.0
    dcum = 0.0
    for t, (row, cf) in enumerate(zip(rows, cfs)):
        taxable = row["revenue"] - row["opex"] - row["depreciation"] if row["phase"] == "operation" else 0.0
        dcf = cf / (1 + r) ** t
        cum += cf
        dcum += dcf
        out.append({"year": row["year"], "phase": row["phase"], "capex": row["capex"], "wc": row.get("wc", 0.0),
                    "salvage": row.get("salvage", 0.0), "revenue": row["revenue"], "tpc_cash": row["opex"],
                    "depreciation": row["depreciation"], "taxable_income": taxable, "tax": row["tax"],
                    "net_profit": taxable - row["tax"], "cash_flow": cf, "cumulative_cf": cum,
                    "discounted_cf": dcf, "cumulative_discounted_cf": dcum})
    return out, cfs, x


def _dcf_metrics(cfs, rows, a, life_n):
    r = a["plant.wacc"]
    npv = _npv(cfs, r)
    irr = finance._irr(cfs)
    pv_inv = sum((row["capex"] + max(row["wc"], 0.0)) / (1 + r) ** t for t, row in enumerate(rows))
    pv_in = sum((row["revenue"] - row["tpc_cash"] - row["tax"] + max(-row["wc"], 0.0) + row["salvage"]) / (1 + r) ** t
                for t, row in enumerate(rows))
    n = len(cfs) - 1
    f = engine.crf(r, n) if n > 0 else 1.0
    pv_out = sum((row["capex"] + max(row["wc"], 0.0) + row["tpc_cash"] + row["tax"]) / (1 + r) ** t
                 for t, row in enumerate(rows))
    return {"npv_usd": npv, "irr": irr,
            "npv_marr_usd": _npv(cfs, a["finance.marr"]) if a.get("finance.marr") is not None else None,
            "pv_investment_usd": pv_inv, "pv_inflows_usd": pv_in,
            "pvr": pv_in / pv_inv if pv_inv > 0 else None,
            "crf": f, "horizon_yr": n,
            "eaw_usd_yr": npv * f,
            "eac_usd_yr": pv_out * f}


# ------------------------------------------------------------------ FCI breakdown
def fci_breakdown(eco, a, prof_block):
    t = a["_econ_tables"]["fci_split_fluid"]
    fci = eco["capex_total_usd"]
    tot = float(t["fci"])
    items = []
    for grp in ("direct", "indirect"):
        for k, pct in t[grp].items():
            items.append({"item": k, "group": grp, "pct_of_delivered_equipment": pct,
                          "frac_of_fci": pct / tot, "usd": fci * pct / tot,
                          "scope": ("ISBL" if k in t["isbl"] else "OSBL" if k in t["osbl"] else "indirect")})
    direct = sum(i["usd"] for i in items if i["group"] == "direct")
    indirect = sum(i["usd"] for i in items if i["group"] == "indirect")
    isbl = sum(i["usd"] for i in items if i["scope"] == "ISBL")
    osbl = sum(i["usd"] for i in items if i["scope"] == "OSBL")
    cont = next(i["usd"] for i in items if i["item"] == "Contingency")
    cmin = a["_econ_tables"]["contingency_min_frac_of_direct"]
    wc_frac = a["finance.working_capital_frac"]
    wc = fci * wc_frac / (1 - wc_frac) if wc_frac < 1 else 0.0
    start = a["economics.startup_frac_fci"] * fci
    return {
        "basis": "The engine's CAPEX total (installed-cost benchmarks) is taken as the FCI and split with "
                 "Peters Table 6-9 (fluid processing plant) shares. Contingency is INSIDE the existing CAPEX, "
                 "not added on top; LCOx, NPV and profitability are unchanged.",
        "src": t["src"], "isbl_osbl_src": t["isbl_osbl_src"],
        "items": items,
        "fci_usd": fci, "direct_usd": direct, "indirect_usd": indirect,
        "isbl_usd": isbl, "osbl_usd": osbl, "delivered_equipment_usd": fci * 100 / tot,
        "contingency": {"usd": cont, "frac_of_fci": cont / fci if fci else None,
                        "frac_of_direct": cont / direct if direct else None,
                        "min_frac_of_direct": cmin["v"], "min_src": cmin["src"],
                        "meets_minimum": bool(cont / direct >= cmin["v"]) if direct else None,
                        "inside_capex": True},
        "working_capital_usd": wc, "working_capital_frac_of_tci": wc_frac,
        "working_capital_src": _meta_src(a, "finance.working_capital_frac"),
        "tci_usd": fci + wc,
        "tci_matches_profitability": bool(abs((fci + wc) - prof_block["tci_usd"]) <= 1e-6 * (fci + wc))
        if prof_block and prof_block.get("tci_usd") is not None else None,
        "startup_cost_usd": start, "startup_frac_fci": a["economics.startup_frac_fci"],
        "startup_status": a["_meta"]["economics.startup_frac_fci"]["status"],
        "startup_src": _meta_src(a, "economics.startup_frac_fci"),
        "tci_with_startup_usd": fci + wc + start,
        "note": "TCI = FCI + WC (same as profitability.tci_usd). Start-up cost is reported only (tci_with_startup_usd); "
                "land is not costed.",
    }


# ------------------------------------------------------------------ main
def byproduct_credit(eco, o2):
    """Total by-product credit, USD/yr at full output: the O2 credit (Power-to-X, when switched on) plus the
    factored product's by-products (eco["byproduct_credit_usd_yr"])."""
    return float(o2["credit_usd_yr"]) + float(eco.get("byproduct_credit_usd_yr") or 0.0)


def build(eco, a, proc, prof_block, cfg, extras=None, product=None, tpc=None):
    """extras (v0.8) = finance.full_extras(...): the income table, cash-flow table and break-even chart are then on
    the same FULL basis as the profitability block. None = the v0.7 engine basis."""
    cfg = cfg or {}
    method = cfg.get("depreciation", "straight_line")
    if method not in DEP_METHODS:
        raise ValueError(f"economics.depreciation must be one of {', '.join(DEP_METHODS)}, got '{method}'")
    o2 = o2_credit(eco, a, bool(cfg.get("o2_credit", False)))
    if tpc is None:
        tpc = total_product_cost(eco, a, proc["id"], product)
    out = {"depreciation_method": method, "total_product_cost": tpc, "o2_credit": o2,
           "fci_breakdown": fci_breakdown(eco, a, prof_block),
           "byproducts": eco.get("byproducts") or [],
           "basis": "full" if extras else "engine",
           "income": None, "breakeven_chart": None, "metrics": None, "warnings": []}
    if o2["enabled"] and o2["price_usd_per_t"] == 0:
        out["warnings"].append("O2 credit switched on but the O2 price is unsourced (0 USD/t): credit = 0.")
    price = (prof_block or {}).get("price")
    P = eco["product_t"]
    if price is None or P <= 0:
        out["note"] = "No product price (no sourced price for this product, or finance off): income, break-even " \
                      "chart and DCF metrics need finance.price."
        return out
    extra = byproduct_credit(eco, o2) if extras else o2["credit_usd_yr"]
    ex = extras or {}
    tax_rate = a["finance.tax_rate"]
    vat_cost = 0.0
    if extras:
        pr = ex["_parts"]
        dep_n = max(1, int(round(a["finance.depreciation_yr"])))
        vat_cost = pr["vat_nr_rate"] * (tpc["engine_cash_cost_usd_yr"] + pr["vatable_added_usd_yr"]) \
            + (pr["duty_usd"] + pr["capex_vat_usd"] + pr.get("infra_usd", 0.0)) / dep_n

    # income statement, full design output (steady state, depreciation years)
    tr = price * P + extra
    gp = tr - tpc["total"] - vat_cost
    tax = max(0.0, gp) * tax_rate
    rows, cfs, x = _table(eco, a, price, dep_schedule(a, method), extra, extras)
    out["income"] = {
        "basis": "steady state at full design output, inside the depreciation period; TPC includes depreciation"
                 + ("; non-recoverable VAT / customs duty added as a cost" if vat_cost else ""),
        "price": price, "product_t_yr": P,
        "sales_revenue_usd_yr": price * P, "by_product_credit_usd_yr": extra, "total_revenue": tr,
        "total_product_cost": tpc["total"], "vat_duty_cost_usd_yr": vat_cost,
        "gross_profit": gp, "tax_rate": tax_rate, "tax": tax,
        "net_profit": gp - tax, "cash_flow_usd_yr": gp - tax + next(i["usd_yr"] for i in tpc["items"] if i["key"] == "depreciation"),
        "cash_flow_table": rows,
        "cash_flow_table_basis": (("FULL total product cost basis (engine cash costs + the textbook TPC additions"
                                   + (" + non-recoverable VAT / duty" if vat_cost else "") + ", by-product credits in revenue), "
                                   "the same basis as the profitability block and the break-even; depreciation = " + method + ".")
                                  if extras else
                                  ("engine cash costs (fixed O&M + water + grid + replacements in the year due), "
                                   "the same basis as profitability.cash_flows; depreciation = "
                                   + method + ". With straight line and no O2 credit its NPV equals "
                                   "profitability.npv_usd.")),
        "npv_usd": _npv(cfs, a["plant.wacc"]),
        "npv_matches_profitability": None,
    }
    if method == "straight_line" and (extras or extra == 0.0) and prof_block.get("npv_usd") is not None:
        out["income"]["npv_matches_profitability"] = math.isclose(out["income"]["npv_usd"], prof_block["npv_usd"],
                                                                  rel_tol=1e-9, abs_tol=1e-3)
    # textbook-TPC cash flows (all added items as cash costs): NPV impact of the full TPC
    added = tpc["added_over_engine_usd_yr"]
    if extras:
        out["income"]["npv_with_full_tpc_usd"] = out["income"]["npv_usd"]
        out["income"]["irr_with_full_tpc"] = finance._irr(cfs)
    elif added:
        eco2 = dict(eco)
        eco2["fixed_om_usd"] = dict(eco["fixed_om_usd"], **{"Textbook TPC additions": added})
        _, cfs2, _ = finance.cash_flows(eco2, a, price, dep_schedule=dep_schedule(a, method), extra_revenue_usd_yr=extra)
        out["income"]["npv_with_full_tpc_usd"] = _npv(cfs2, a["plant.wacc"])
        out["income"]["irr_with_full_tpc"] = finance._irr(cfs2)

    # break-even chart: the split profitability uses internally (capital recovery is a fixed charge)
    r = a["plant.wacc"]
    f_crf = engine.crf(r, a["plant.life_yr"])
    repl_ann = sum(rp["usd"] / (1 + r) ** rp["year"] for rp in eco["replacements"]) * f_crf
    om_mult = float(ex.get("opex_mult", 1.0))
    fixed = x["fci"] * f_crf + (x["fixed"] + repl_ann) * om_mult + float(ex.get("extra_fixed_usd_yr", 0.0))
    var_t = x["var"] * om_mult / P
    rev_t = price + extra / P
    bep = fixed / (rev_t - var_t) if rev_t > var_t else None
    n_pts = 21
    series = [{"output_t_yr": P * i / (n_pts - 1), "tr_usd_yr": rev_t * P * i / (n_pts - 1),
               "tc_usd_yr": fixed + var_t * P * i / (n_pts - 1)} for i in range(n_pts)]
    var_tb = (tpc["items"][0]["usd_yr"] + tpc["items"][1]["usd_yr"]) / P
    fixed_tb = tpc["total"] - var_tb * P
    out["breakeven_chart"] = {
        "fixed_charges_usd_yr": fixed, "variable_cost_usd_per_t": var_t, "revenue_usd_per_t": rev_t,
        "fixed_charges_parts": {"capital_recovery": x["fci"] * f_crf, "fixed_om": x["fixed"],
                                "replacements_annualised": repl_ann},
        "capacity_t_yr": P, "breakeven_output_t_yr": bep,
        "breakeven_operating_rate": bep / P if bep is not None else None,
        "series": series,
        "basis": ("fixed = FCI x CRF(wacc, life) + fixed O&M + annualised replacements + the textbook TPC additions"
                  " (+ non-recoverable VAT); variable = raw materials + utilities; revenue includes by-product credits. "
                  "Same numbers as the profitability block's break-even operating rate.") if extras else
                 ("fixed = FCI x CRF(wacc, life) + fixed O&M + annualised replacements; variable = water + grid. "
                  "Same numbers as profitability.breakeven_output_t_yr (O2 credit off)."),
        "textbook_tpc": {"fixed_usd_yr": fixed_tb, "variable_usd_per_t": var_tb,
                         "breakeven_output_t_yr": fixed_tb / (rev_t - var_tb) if rev_t > var_tb else None,
                         "basis": "TPC split: variable = raw materials + utilities, everything else fixed "
                                  "(depreciation as the capital charge)"},
    }

    # metrics: PVR, EAW/EAC under the chosen method + NPV/IRR under both methods
    m = _dcf_metrics(cfs, rows, a, a["plant.life_yr"])
    both = {}
    for meth in DEP_METHODS:
        rr, cc, _ = _table(eco, a, price, dep_schedule(a, meth), extra, extras)
        d = _dcf_metrics(cc, rr, a, a["plant.life_yr"])
        both[meth] = {"npv_usd": d["npv_usd"], "irr": d["irr"], "npv_marr_usd": d["npv_marr_usd"], "pvr": d["pvr"],
                      "schedule": dep_schedule(a, meth)}
    m["depreciation"] = {"selected": method, "methods": both,
                         "straight_line_src": _meta_src(a, "finance.depreciation_yr"),
                         "macrs7_src": a["_econ_tables"]["macrs_7yr"]["src"],
                         "note": "MACRS is a US tax schedule (Oman tax depreciation not modelled); shown as the textbook "
                                 "accelerated-depreciation comparison. Faster depreciation defers tax, but this model has no "
                                 "loss carry-forward, so write-off falling in a loss year (e.g. year 1 at the 50% ramp) "
                                 "is lost and MACRS can come out LOWER than straight line."}
    m["definitions"] = {"pvr": "PV of inflows (operating cash flow after tax + WC recovery + salvage) / PV of investment "
                               "(FCI + WC), at plant.wacc; NPV = PV inflows - PV investment",
                        "eaw": "NPV x CRF(wacc, horizon), horizon = construction + operating years",
                        "eac": "PV of all outflows (FCI, WC, cash costs, tax) x CRF(wacc, horizon)"}
    out["metrics"] = m
    return out
