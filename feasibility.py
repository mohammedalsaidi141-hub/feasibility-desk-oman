# -*- coding: utf-8 -*-
"""Public API of the feasibility engine. Contract: ENGINE.md.

    import feasibility as F
    r = F.evaluate(F.default_config("green_ammonia", "Duqm (Al Wusta)"))
    r["lcox"]["value"], r["benchmark"]["verdict"]
"""
import copy
import json
import math
import os

import numpy as np

import economics
import engine
import factored
import finance
import location
import nasa_power
from processes import PROCESSES

HERE = engine.HERE
VERSION = engine.VERSION
DEFAULT_SITE = "Duqm (Al Wusta)"
DEFAULT_YEAR = 2023

_DEFAULTS = {
    "process": "green_ammonia",
    "site": DEFAULT_SITE,
    "year": DEFAULT_YEAR,
    "design": {"el_mw": 1000.0, "pv_mw": None, "wind_mw": None},
    "optimise": {"step": 0.1, "max_ratio": 3.0},
    "night_power": {"mode": "battery"},
    "wind_correction": "gwa",
    "overrides": {},
    "sensitivity": {"swing": 0.2},
    "finance": {"price": None},            # None = process default price option; number (USD/t) or option id
    "uncertainty": {"n": 500, "seed": 42},  # Monte Carlo on cost/finance inputs; False to skip
    "economics": {"depreciation": "straight_line", "o2_credit": False},   # v0.6 textbook block; False to skip
    "mech_design": {"use_for_capex": False, "overrides": {}},   # v0.7 ASME mechanical design; False to skip
}


# ---------------------------------------------------------------- discovery
def list_processes():
    return [{"id": p["id"], "label": p["label"], "product": p["product"], "unit": p["unit"]}
            for p in PROCESSES.values()]


def list_products():
    """v0.8 product library (products.json): Power-to-X presets (hourly engine), factored presets and 'custom'.
    Returns {id: product dict}; factored presets carry their full definition (raw materials, CAPEX basis, sources)."""
    return copy.deepcopy(factored.load_products())


def product_engine(pid):
    p = factored.load_products().get(pid)
    if p is None:
        raise ValueError(f"unknown product '{pid}'. Known: {', '.join(factored.load_products())}")
    return p["engine"]


def factored_param_keys(a_meta):
    """Assumption keys that apply to a factored product (no renewables, electrolyser or synthesis inputs)."""
    keep = []
    for k in a_meta:
        if k in ("plant.wacc", "plant.life_yr", "plant.utilisation") or k.startswith(("finance.", "taxes.", "factored.", "financing.")):
            keep.append(k)
        elif k.startswith("economics.") and not k.startswith("economics.n_np_") and k != "economics.o2_price_usd_per_t":
            keep.append(k)
    return keep


def _market_for(a, product, fin, spec=None):
    """Market reference price (read-only, for the BE-vs-market verdict): a sourced option from assumptions.market,
    or the price typed in a custom product definition. Returns a dict or None."""
    if spec is not None and spec.get("market_price") is not None:
        return {"id": "user", "v": float(spec["market_price"]), "unit": "USD/t", "label": "market price you entered",
                "src": spec.get("market_src") or "user input"}
    mk = (a.get("_market") or {}).get(product.get("market") or "") or {}
    opts = mk.get("prices") or {}
    oid = fin.get("market_ref") if isinstance(fin, dict) else None
    if oid is None:
        oid = mk.get("default")
    if oid is None:
        return None
    if oid not in opts:
        raise ValueError(f"unknown market price option '{oid}'. Known: {', '.join(opts) or 'none'}")
    return {"id": oid, **opts[oid]}


def _full_basis(eco, a, pid, c, spec=None):
    """tpc, extras and tax options of the full total-product-cost basis for one eco (shared by the pricing block and
    the v0.9 NPV / IRR tornado, so both run on exactly the same cash flows)."""
    fin = c.get("finance") or {}
    eco_cfg = c.get("economics") if isinstance(c.get("economics"), dict) else {}
    o2 = economics.o2_credit(eco, a, bool(eco_cfg.get("o2_credit", False))) if eco.get("h2_t") else {"credit_usd_yr": 0.0}
    credit = economics.byproduct_credit(eco, o2)
    tpc = economics.total_product_cost(eco, a, pid, spec)
    tax = finance.tax_options(a, fin.get("taxes"))
    t = a["_econ_tables"]["fci_split_fluid"]
    de_frac = 100.0 / float(t["fci"])
    extras = finance.full_extras(eco, a, tpc, credit, tax, de_frac)
    extras["financing"] = fin.get("financing") if isinstance(fin.get("financing"), dict) else (
        False if fin.get("financing") is False else {})
    return tpc, extras, tax


def _price_full(eco, a, pid, c, product_meta, spec=None):
    """v0.8 pricing: full-TPC break-even (after-tax NPV = 0), margin -> selling price, VAT, market verdict.
    v0.9: finance.fixed_price (scenarios) prices the plant at a given price instead of its own BE + margin, so NPV and
    IRR compare scenarios on the same revenue. Returns (pricing block, extras, tpc, price, price_meta)."""
    fin = c.get("finance") or {}
    margin = float(fin.get("margin"))
    be_rate = fin.get("breakeven_rate") or "wacc"
    if be_rate not in ("wacc", "marr"):
        raise ValueError("finance.breakeven_rate must be 'wacc' or 'marr'")
    tpc, extras, tax = _full_basis(eco, a, pid, c, spec)
    market = _market_for(a, product_meta, fin, spec)
    blk = finance.pricing(eco, a, tpc, extras, tax, margin, be_rate, market, pid)
    meta = {"id": "breakeven_margin", "label": f"break-even + {margin * 100:g}% margin",
            "src": "derived: P = BE x (1 + m), BE = after-tax NPV = 0 on the full total-product-cost basis"}
    price = blk["price"]
    fp = fin.get("fixed_price")
    if fp is not None:
        fp = float(fp)
        if not (fp >= 0):
            raise ValueError("finance.fixed_price must be >= 0")
        price = fp
        vat_out = blk["output_vat_rate"]
        blk.update(price=fp, price_excl_vat=fp, price_incl_vat=fp * (1 + vat_out), fixed_price=True,
                   margin_at_fixed_price=(fp / blk["breakeven_price"] - 1) if blk["breakeven_price"] > 0 else None)
        meta = {"id": "fixed_price", "label": "the realistic case's selling price (held fixed across scenarios)",
                "src": "scenario comparison: same price in every row"}
    if market and market.get("v") is not None:
        mv = float(market["v"])
        rows, cfs, _ = finance.cash_flows(eco, a, mv, extra_revenue_usd_yr=extras["credit_usd_yr"], extras=extras)
        blk["at_market"] = {"price": mv, "npv_usd": finance._npv(cfs, a["plant.wacc"]), "irr": finance._irr(cfs)}
    return blk, extras, tpc, price, meta


def _utilise(eco, a):
    """v0.9 capacity utilisation (plant.utilisation): output, variable costs and by-products scale, CAPEX and fixed
    O&M do not; the levelised cost is re-computed on the lower output. u = 1 returns eco unchanged."""
    u = float(a.get("plant.utilisation", 1.0))
    if abs(u - 1.0) < 1e-12:
        return eco
    if not (0.05 <= u <= 1.0):
        raise ValueError("plant.utilisation must be between 0.05 and 1")
    e = dict(eco)
    e["product_t"] = eco["product_t"] * u
    e["h2_t"] = eco.get("h2_t", 0.0) * u
    e["variable_usd"] = {k: v * u for k, v in eco["variable_usd"].items()}
    e["annual_usd"] = {k: (v * u if k in eco["variable_usd"] else v) for k, v in eco["annual_usd"].items()}
    e["annual_total_usd"] = sum(e["annual_usd"].values())
    e["lcox"] = e["annual_total_usd"] / e["product_t"] if e["product_t"] > 0 else float("inf")
    e["breakdown_per_unit"] = {k: v / e["product_t"] for k, v in e["annual_usd"].items()} if e["product_t"] > 0 else {}
    if "byproduct_credit_usd_yr" in eco:
        e["byproduct_credit_usd_yr"] = eco["byproduct_credit_usd_yr"] * u
    for grp in ("raw_materials", "utilities", "byproducts"):
        if grp in eco:
            e[grp] = [dict(i, usd_yr=i["usd_yr"] * u) for i in eco[grp]]
    e["utilisation"] = u
    return e


NPV_TORNADO_SWING = 0.2


def _npv_tornado(build, a, pid, c, spec, price, keys, swing=NPV_TORNADO_SWING):
    """v0.9 sensitivity of NPV (at the WACC) and IRR to each key input +/-swing, the selling price held at the base
    price (so a cost change shows up in NPV instead of being absorbed by a re-solved break-even). build(b, spec) ->
    eco for modified assumptions b. Rows sorted by NPV span."""
    def run(b, s2=None, p=price):
        eco = build(b, s2)
        tpc, ex, _ = _full_basis(eco, b, pid, c, s2 if s2 is not None else spec)
        _, cfs, _ = finance.cash_flows(eco, b, p, extra_revenue_usd_yr=ex["credit_usd_yr"], extras=ex)
        return finance._npv(cfs, b["plant.wacc"]), finance._irr(cfs)
    n0, i0 = run(a)
    rows = []
    for key, label in keys + [("__price", "Selling price")]:
        vals = []
        for f in (1 - swing, 1 + swing):
            b = dict(a)
            p = price
            if key == "__price":
                p = price * f
            else:
                v = a[key] * f
                if key == "plant.utilisation":
                    v = min(1.0, v)
                if key == "synthesis.min_load_frac":
                    v = min(0.99, v)
                b[key] = v
            vals.append(run(b, None, p))
        rows.append({"key": key if key != "__price" else "price", "input": label,
                     "npv_low": vals[0][0], "npv_high": vals[1][0], "irr_low": vals[0][1], "irr_high": vals[1][1],
                     "span": abs(vals[1][0] - vals[0][0]),
                     "irr_span": abs((vals[1][1] or 0) - (vals[0][1] or 0)) if vals[0][1] is not None and vals[1][1] is not None else None,
                     "note": "capped at 100%" if key == "plant.utilisation" else ""})
    rows.sort(key=lambda r: -r["span"])
    return {"swing": swing, "price": price, "base_npv_usd": n0, "base_irr": i0, "rows": rows,
            "basis": "NPV at the WACC and IRR on the full after-tax cash flows, selling price held at %s USD/t; WACC "
                     "moves NPV only (IRR does not depend on the discount rate)." % format(price, ",.2f")}


def _sites_file():
    with open(os.path.join(HERE, "sites.json"), encoding="utf-8") as f:
        return json.load(f)


def list_sites():
    """Power-to-X sites (NASA POWER cached). v0.9: see list_all_sites for the factored-product site list."""
    return _sites_file()["sites"]


def list_all_sites():
    """Every site: the Power-to-X sites plus the location-database sites that need no weather data (v0.9: e.g. Muscat
    (Rusayl), Al Mazunah). {name: {lat, lon, note, ...}}."""
    out = dict(_sites_file()["sites"])
    for n, s in (_sites_file().get("location_only_sites") or {}).items():
        if not n.startswith("_"):
            out.setdefault(n, s)
    return out


def _location(c, site_name, land_default):
    """v0.9: the location block (location.py) for the config, or None when the config carries no 'location' key
    (bare API = v0.8 behaviour) or location.apply is False."""
    lc = c.get("location")
    if not isinstance(lc, dict):
        return None
    return location.resolve(site_name, lc, land_default)


def sites_for(process="green_ammonia"):
    """Candidate sites for a process (sites.json "process_sites"); all sites if the process has no list."""
    if process not in PROCESSES:
        raise ValueError(f"unknown process '{process}'. Known: {', '.join(PROCESSES)}")
    js = _sites_file()
    lst = (js.get("process_sites") or {}).get(process)
    return list(lst) if lst else list(js["sites"])


def default_config(process="green_ammonia", site=DEFAULT_SITE):
    c = copy.deepcopy(_DEFAULTS)
    c["process"], c["site"] = process, site
    return c


def assumptions(process="green_ammonia"):
    return copy.deepcopy(engine.load_assumptions()["_meta"])


def price_options(process="green_ammonia"):
    """Sourced product-price options for the DCF: {"default": id|None, "options": [{id, v, unit, label, src, year}]}."""
    return finance.price_options(engine.load_assumptions(), process)


def list_scenarios():
    a = engine.load_assumptions()
    return [{"id": k, "label": s["label"], "overrides": s.get("overrides", {}), "price": s.get("price"),
             "process": s.get("process"), "src": s.get("src", ""), "case": s.get("case")}
            for k, s in a["_scenarios"].items() if not k.startswith("_")]


# ---------------------------------------------------------------- helpers
def _merge(cfg):
    c = copy.deepcopy(_DEFAULTS)
    for k, v in (cfg or {}).items():
        if isinstance(v, dict) and isinstance(c.get(k), dict):
            c[k].update(v)
        else:
            c[k] = v
    return c


def _resolve_site(site, all_sites=False):
    if isinstance(site, dict):
        for k in ("lat", "lon"):
            if k not in site:
                raise ValueError(f"custom site needs '{k}'")
        return {"name": site.get("name", f"{site['lat']:.3f},{site['lon']:.3f}"),
                "lat": float(site["lat"]), "lon": float(site["lon"]),
                "gwa_ws100_ms": site.get("gwa_ws100_ms")}
    sites = list_all_sites() if all_sites else list_sites()
    if site not in sites:
        raise ValueError(f"unknown site '{site}'. Known: {', '.join(sites)}")
    s = sites[site]
    return {"name": site, "lat": s["lat"], "lon": s["lon"], "gwa_ws100_ms": s.get("gwa_ws100_ms")}


_PROFILE_CACHE = {}


def _profile(site, year, a, wind_correction, warnings):
    res = nasa_power.load(site["lat"], site["lon"], int(year))
    v100_nasa = float(engine.hub_speed(res["WS50M"], {"plant.hub_height_m": 100.0,
                                                       "plant.wind_shear_alpha": a["plant.wind_shear_alpha"]}).mean())
    scale = 1.0
    if wind_correction == "gwa":
        if site.get("gwa_ws100_ms"):
            scale = site["gwa_ws100_ms"] / v100_nasa
        else:
            warnings.append(f"No Global Wind Atlas value for {site['name']}; NASA wind used uncorrected (likely low).")
    elif isinstance(wind_correction, (int, float)) and not isinstance(wind_correction, bool):
        scale = float(wind_correction)
    key = (site["lat"], site["lon"], int(year), round(scale, 6),
           tuple(a[k] for k in sorted(a) if k.startswith(("pv.", "wind.", "plant.hub", "plant.wind"))))
    if key not in _PROFILE_CACHE:
        _PROFILE_CACHE[key] = {"pv": engine.pv_output(res, site["lat"], site["lon"], a),
                               "wind": engine.wind_output(res["WS50M"], a, scale),
                               "month": res["month"]}
    prof = _PROFILE_CACHE[key]
    meta = {"resource": res["source"], "year": int(year), "hours": int(res["month"].size),
            "retrieved": res.get("retrieved"), "wind_scale": round(scale, 4),
            "nasa_ws100_mean_ms": round(v100_nasa, 3),
            "ws100_used_mean_ms": round(v100_nasa * scale, 3)}
    return prof, meta


def _num(x):
    if isinstance(x, (np.floating, np.integer, np.bool_)):
        x = x.item()
    if isinstance(x, float) and not math.isfinite(x):
        return None
    return x


def _clean(o):
    if isinstance(o, dict):
        return {str(k): _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if isinstance(o, np.ndarray):
        return [_num(v) for v in o.tolist()]
    return _num(o)


def _monthly(prof, sim, el_mw, pv_mw, wind_mw):
    out = []
    mo = prof["month"]
    for i, name in enumerate(engine.MONTHS):
        sel = mo == i
        n = int(sel.sum())
        gen = float(sim["supply"][sel].sum())
        el = float(sim["el"][sel].sum())
        out.append({"month": name, "h2_t": float(sim["h2"][sel].sum()),
                    "pv_cf": float(prof["pv"][sel].mean()), "wind_cf": float(prof["wind"][sel].mean()),
                    "el_cf": el / (el_mw * n) if el_mw else 0.0,
                    "curtail_frac": 1 - el / gen if gen > 0 else 0.0})
    return out


# ---------------------------------------------------------------- main entry
def evaluate(config=None):
    try:
        c = _merge(config)
        if c["process"] not in PROCESSES and product_engine(c["process"]) == "factored":
            return _evaluate_factored(c)
        md = c.get("mech_design")
        if isinstance(md, dict) and md.get("use_for_capex"):
            return _evaluate_mech_capex(c)
        return _evaluate(c)
    except Exception as e:   # contract: never raise to the caller
        return {"ok": False, "error": f"{type(e).__name__}: {e}", "engine_version": VERSION}


def _evaluate_mech_capex(c):
    """mech_design.use_for_capex = True: pass 1 as normal; pass 2 re-runs with the H2 buffer unit cost replaced by the
    mechanical-design (ASME VIII vessel, Hand-installed) cost per kg stored. One substitution, no iteration: the
    buffer re-sizes to the new price and the reported mech_design is from pass 2."""
    c1 = copy.deepcopy(c)
    c1["mech_design"] = dict(c1["mech_design"], use_for_capex=False)
    r1 = _evaluate(c1)
    hook = ((r1.get("mech_design") or {}).get("capex_hook")) or {}
    if not hook:
        r1["warnings"].append("mech_design.use_for_capex: nothing to substitute for this process; engine CAPEX kept.")
        return r1
    c2 = copy.deepcopy(c)
    c2["overrides"] = {**(c2.get("overrides") or {}), **hook}
    r2 = _evaluate(c2)
    r2["mech_design"]["use_for_capex"] = True
    r2["mech_design"]["substituted"] = {"key": list(hook)[0], "usd_per_kg": list(hook.values())[0],
                                        "pass1_lcox": r1["lcox"]["value"], "pass1_capex_total_usd": r1["capex_total_usd"]}
    r2["flagged_inputs"] = sorted(set(r2["flagged_inputs"]) | {"mech_design." + k for k in r2["mech_design"]["flagged_inputs"]})
    r2["warnings"].append("mech_design.use_for_capex: H2 buffer CAPEX replaced by the ASME-vessel cost "
                          f"({list(hook.values())[0]:,.0f} USD/kg stored); mech_design inputs now count as flagged inputs.")
    return r2


def _evaluate(config):
    c = _merge(config)
    warnings = []
    if c["process"] not in PROCESSES:
        raise ValueError(f"unknown process '{c['process']}'. Known: {', '.join(PROCESSES)}")
    proc = PROCESSES[c["process"]]
    site = _resolve_site(c["site"])
    mode = (c.get("night_power") or {}).get("mode", "battery")
    if mode not in ("battery", "grid", "ideal"):
        raise ValueError(f"night_power.mode must be battery|grid|ideal, got '{mode}'")

    a = engine.load_assumptions()
    used = copy.deepcopy(a["_meta"])
    for k, v in (c.get("overrides") or {}).items():
        if k in used:
            a[k] = float(v)
            used[k].update(v=float(v), status="override")
        else:
            warnings.append(f"override '{k}' is not a known input; ignored")

    _apply_wacc_from_components(c, a, used)
    warnings.extend(c.pop("_notes", []))
    loc = _location(c, site["name"], (factored.load_products().get(proc["id"]) or {}).get("land_m2"))
    if loc is not None:
        g = location.ptx_grid_override(loc)
        if g is not None and "grid.price_usd_per_mwh" not in (c.get("overrides") or {}):
            a["grid.price_usd_per_mwh"] = g
            used["grid.price_usd_per_mwh"].update(v=g, status="location",
                                                  src="site tariff: " + loc["tariffs"]["electricity"]["src"])
        a["_location"] = loc
        warnings.extend(_location_warnings(loc))

    prof, data_meta = _profile(site, c["year"], a, c.get("wind_correction", "gwa"), warnings)

    d = c["design"]
    el_mw = float(d.get("el_mw") or 1000.0)
    pv_mw, wind_mw = d.get("pv_mw"), d.get("wind_mw")
    optimised = pv_mw is None or wind_mw is None
    if optimised:
        o = c.get("optimise") or {}
        pv_opt, wind_opt = engine.optimise(prof, a, proc, mode, el_mw,
                                           float(o.get("step", 0.1)), float(o.get("max_ratio", 3.0)))
        pv_mw = pv_opt if pv_mw is None else float(pv_mw)
        wind_mw = wind_opt if wind_mw is None else float(wind_mw)
    pv_mw, wind_mw = float(pv_mw), float(wind_mw)

    sim, eco = engine.evaluate_design(prof, pv_mw, wind_mw, el_mw, a, proc, mode)
    eco = _utilise(eco, a)
    lcox = eco["lcox"]

    # sensitivity (fixed design)
    sens = None
    if c.get("sensitivity"):
        swing = float(c["sensitivity"].get("swing", 0.2)) if isinstance(c["sensitivity"], dict) else 0.2
        rows = []
        for key, label in proc["sensitivity"]:
            vals = []
            for s in (1 - swing, 1 + swing):
                b = dict(a)
                b[key] = a[key] * s
                if key == "synthesis.min_load_frac":
                    b[key] = min(0.99, b[key])
                vals.append(_utilise(engine.evaluate_design(prof, pv_mw, wind_mw, el_mw, b, proc, mode)[1], b)["lcox"])
            rows.append({"key": key, "input": label, "low": vals[0], "high": vals[1], "span": abs(vals[1] - vals[0])})
        rows.sort(key=lambda r: -r["span"])
        sens = {"swing": swing, "base": lcox, "rows": rows}

    bm = dict(a["_benchmarks"].get(proc["benchmark"], {}))
    if bm:
        bm["verdict"] = "pass" if bm["low"] <= lcox <= bm["high"] else ("below_band" if lcox < bm["low"] else "above_band")
        if str(bm.get("src", "")).upper().startswith(("TODO", "FLAG")):
            warnings.append("Benchmark band is not yet sourced.")

    n = sim["supply"].size
    gen = float(sim["supply"].sum())
    el_e = float(sim["el"].sum())
    h2_t = eco["h2_t"]
    loop_e = float((sim["r"] * 0).sum())
    if proc["synthesis"]:
        e_syn = a["synthesis.kwh_per_t_nh3"] / (a["synthesis.h2_t_per_t_nh3"] * 1000.0)
        loop_e = float((sim["r"] * e_syn).sum())
    production = {
        "h2_t_yr": h2_t, "product_t_yr": eco["product_t"],
        "el_cf": el_e / (el_mw * n) if el_mw else 0.0,
        "pv_cf": float(prof["pv"].mean()), "wind_cf": float(prof["wind"].mean()),
        "curtail_frac": max(0.0, 1 - (el_e + loop_e - sim["grid_mwh"]) / gen) if gen > 0 else 0.0,
        "synth_cf": float(sim["r"].mean() / sim["S"]) if sim["S"] > 0 else None,
        "synth_min_load_frac": a["synthesis.min_load_frac"] if proc["synthesis"] else None,
        "grid_mwh_yr": sim["grid_mwh"],
        "grid_share": sim["grid_mwh"] / (el_e + loop_e) if (el_e + loop_e) > 0 else 0.0,
        "grid_co2_kg_per_t_product": sim["grid_mwh"] * a["grid.co2_kg_per_mwh"] / eco["product_t"] if eco["product_t"] else None,
        "electrolyser_full_load_h": el_e / el_mw if el_mw else 0.0,
        "stack_replacements": eco["stack_replacements"],
    }
    if mode == "battery" and sim["unmet_mwh"] > 1e-6:
        warnings.append(f"Battery left {sim['unmet_mwh']:.0f} MWh/yr of loop demand unmet; costed as grid backstop.")
    if mode == "ideal" and proc["synthesis"]:
        warnings.append("night_power=ideal assumes the synthesis loop's power is perfectly buffered at zero cost (optimistic).")
    if optimised:
        mr = float((c.get("optimise") or {}).get("max_ratio", 3.0))
        if pv_mw >= mr * el_mw - 1e-6 or wind_mw >= mr * el_mw - 1e-6:
            warnings.append("Optimum sits on the search boundary (max_ratio); widen it.")

    # H2 cost share at electrolyser outlet (information only)
    au = eco["annual_usd"]
    el_share = el_e / (el_e + loop_e) if (el_e + loop_e) > 0 else 1.0
    h2_cost = (au["PV"] + au["Wind"]) * el_share + au["Electrolyser"] + au["Electrolyser stacks"] + au["Water"]
    fl = [k for k, m in used.items() if m["status"] == "flagged"]

    # v0.3 feasibility blocks: DCF profitability, OPEX view, CAPEX estimate class, HSE screen, Monte Carlo
    fin_cfg = c.get("finance")
    price = fin_cfg.get("price") if isinstance(fin_cfg, dict) else None
    pricing_blk, extras, tpc_v, price_meta = None, None, None, None
    if isinstance(fin_cfg, dict) and fin_cfg.get("margin") is not None:
        # v0.8: no typed price; the selling price is the full-basis break-even plus the margin
        pricing_blk, extras, tpc_v, price, price_meta = _price_full(eco, a, proc["id"], c,
                                                                    factored.load_products().get(proc["id"], {}))
        warnings.extend(pricing_blk["warnings"])
    prof_block = finance.profitability(eco, a, proc["id"], price, extras=extras, price_meta=price_meta) \
        if fin_cfg is not False else None
    if prof_block is not None and prof_block.get("financing"):
        warnings.extend(prof_block["financing"].get("warnings") or [])
    npv_tornado = None
    if c.get("sensitivity") and pricing_blk is not None and price:
        npv_tornado = _npv_tornado(
            lambda b, s2: _utilise(engine.evaluate_design(prof, pv_mw, wind_mw, el_mw, b, proc, mode)[1], b),
            a, proc["id"], c, None, price, list(proc["sensitivity"]) + [("plant.utilisation", "Capacity utilisation")])
    unc = None
    if c.get("uncertainty"):
        u = c["uncertainty"] if isinstance(c["uncertainty"], dict) else {}
        n_mc = int(u.get("n", 500))
        if not (10 <= n_mc <= 20000):
            raise ValueError("uncertainty.n must be between 10 and 20000")
        unc = finance.monte_carlo(sim, pv_mw, wind_mw, el_mw, a, proc, price=price, n=n_mc,
                                  seed=int(u.get("seed", 42)), band=bm if bm else None, extras=extras, utilise=_utilise)
        if unc["flagged_ranges"]:
            warnings.append("Monte Carlo uses unsourced ranges for: " + ", ".join(unc["flagged_ranges"]) + ".")
    eco_cfg = c.get("economics")
    econ = None
    if eco_cfg is not False:
        econ = economics.build(eco, a, proc, prof_block, eco_cfg if isinstance(eco_cfg, dict) else {},
                               extras=extras, tpc=tpc_v)
        warnings.extend(econ.pop("warnings"))
    md_cfg = c.get("mech_design")
    mech = None
    if md_cfg is not False:
        import mech_design
        mech = mech_design.build({"design": {"el_mw": el_mw, "h2_buffer_t": sim["buffer_t"],
                                             "synth_capacity_tpa": eco["synth_capacity_tpa"]},
                                  "production": {"product_t_yr": eco["product_t"]},
                                  "capex_usd": eco["capex_usd"]},
                                 a, proc, md_cfg if isinstance(md_cfg, dict) else {})
        warnings.extend(mech.pop("warnings"))
        if mech["flagged_inputs"]:
            warnings.append(f"Mechanical design (mech_design) uses {len(mech['flagged_inputs'])} unsourced inputs "
                            "(listed in mech_design.flagged_inputs); it does not change the LCOx unless use_for_capex.")
    if prof_block is not None:
        prof_block["unit"] = proc["unit"]
        if prof_block["price"] is not None and str(prof_block["price_option"].get("src", "")).upper().startswith("FLAG"):
            warnings.append("Product price is not sourced.")

    result = {
        "ok": True, "engine_version": VERSION,
        "process": proc["id"], "product": proc["product"],
        "site": {"name": site["name"], "lat": site["lat"], "lon": site["lon"]},
        "night_power_mode": mode,
        "optimised": optimised,
        "lcox": {"value": lcox, "unit": proc["unit"]},
        "lcoh_usd_per_kg": h2_cost / (h2_t * 1000) if h2_t > 0 else None,
        "design": {"pv_mw": pv_mw, "wind_mw": wind_mw, "el_mw": el_mw,
                   "battery_mwh": sim["battery_mwh"], "battery_mw": sim["battery_mw"],
                   "synth_capacity_tpa": eco["synth_capacity_tpa"], "h2_buffer_t": sim["buffer_t"]},
        "production": production,
        "capex_usd": eco["capex_usd"], "capex_total_usd": eco["capex_total_usd"],
        "annual_usd": au,
        "breakdown_per_unit": eco["breakdown_per_unit"],
        "opex": finance.opex_view(eco),
        "capex_estimate": finance.capex_estimate(eco, a),
        "profitability": prof_block,
        "pricing": pricing_blk,
        "economics": econ,
        "mech_design": mech,
        "uncertainty": unc,
        "environment": finance.environment(eco, sim, a, proc, production),
        "monthly": _monthly(prof, sim, el_mw, pv_mw, wind_mw),
        "location": loc,
        "sensitivity": sens,
        "npv_tornado": npv_tornado,
        "benchmark": bm,
        "assumptions_used": used,
        "flagged_inputs": sorted(fl),
        "data_source": data_meta,
        "warnings": warnings,
        "config": c,
    }
    return _clean(result)


def _evaluate_factored(c):
    """v0.8 factored product (methanol, urea, custom ...): same result keys as the Power-to-X path where they apply;
    renewables-only blocks (design sizing, monthly output, Monte Carlo, ASME design) are None."""
    warnings = []
    pid = c["process"]
    meta_p = factored.load_products()[pid]
    spec = factored.spec_for(pid, c.get("product") if pid == "custom" else None)
    a = engine.load_assumptions()
    used = copy.deepcopy(a["_meta"])
    allowed = set(factored_param_keys(used))
    for k, v in (c.get("overrides") or {}).items():
        if k in allowed:
            a[k] = float(v)
            used[k].update(v=float(v), status="override")
        else:
            warnings.append(f"override '{k}' does not apply to a factored product; ignored")
    d = c.get("design") or {}
    cap = float(d.get("capacity_tpa") or meta_p.get("default_capacity") or 1e5)
    if not (cap > 0):
        raise ValueError("design.capacity_tpa must be positive")
    _apply_wacc_from_components(c, a, used)
    warnings.extend(c.pop("_notes", []))
    loc = _location(c, c.get("site"), spec.get("land_m2")) if c.get("site") else None
    if loc is not None:
        changes = []
        for grp in ("raw_materials", "utilities"):
            spec[grp], ch = location.apply_tariffs_to_items(spec.get(grp), loc["tariffs"])
            changes += ch
        loc["tariff_changes"] = changes
        a["_location"] = loc
        warnings.extend(_location_warnings(loc))
    eco = _utilise(factored.economics(spec, cap, a), a)
    warnings.extend(eco["warnings"])
    if spec.get("utilities_note"):
        warnings.append(spec["utilities_note"].replace("FLAGGED: ", ""))
    lcox = eco["lcox"]
    sens = None
    if c.get("sensitivity"):
        swing = float(c["sensitivity"].get("swing", 0.2)) if isinstance(c["sensitivity"], dict) else 0.2
        sens = factored.sensitivity(spec, cap, a, swing)
    bm = dict(a["_benchmarks"].get(spec.get("benchmark") or "", {}) or {})
    if bm:
        bm["verdict"] = "pass" if bm["low"] <= lcox <= bm["high"] else ("below_band" if lcox < bm["low"] else "above_band")
    fin_cfg = c.get("finance")
    price = fin_cfg.get("price") if isinstance(fin_cfg, dict) else None
    pricing_blk, extras, tpc_v, price_meta = None, None, None, None
    if isinstance(fin_cfg, dict) and fin_cfg.get("margin") is not None:
        pricing_blk, extras, tpc_v, price, price_meta = _price_full(eco, a, pid, c, {**meta_p, **spec}, spec)
        warnings.extend(pricing_blk["warnings"])
    proc = {"id": pid, "product": spec.get("formula") or meta_p.get("formula"), "unit": spec.get("unit") or meta_p["unit"],
            "synthesis": False}
    prof_block = finance.profitability(eco, a, pid, price, extras=extras, price_meta=price_meta) \
        if fin_cfg is not False else None
    if prof_block is not None:
        prof_block["unit"] = proc["unit"]
    if prof_block is not None and prof_block.get("financing"):
        warnings.extend(prof_block["financing"].get("warnings") or [])
    npv_tornado = None
    if c.get("sensitivity") and pricing_blk is not None and price:
        keys = [("factored.capex_mult", "Plant build cost (FCI)"), ("plant.wacc", "Cost of capital (WACC)"),
                ("factored.maintenance_frac", "Maintenance (% of FCI)"),
                ("factored.feed_price_mult", "Raw-material and utility prices"),
                ("plant.utilisation", "Capacity utilisation"), ("finance.tax_rate", "Corporate income tax rate")]
        npv_tornado = _npv_tornado(lambda b, s2: _utilise(factored.economics(s2 or spec, cap, b), b),
                                   a, pid, c, spec, price, keys)
    eco_cfg = c.get("economics")
    econ = None
    if eco_cfg is not False:
        econ = economics.build(eco, a, proc, prof_block, eco_cfg if isinstance(eco_cfg, dict) else {},
                               extras=extras, product=spec, tpc=tpc_v)
        warnings.extend(econ.pop("warnings"))
    keys = set(factored_param_keys(used))
    fl = sorted(k for k in keys if used[k]["status"] == "flagged")
    pflags = factored.flagged_fields(spec, eco)
    fl += [f["key"] for f in pflags]
    au = eco["annual_usd"]
    result = {
        "ok": True, "engine_version": VERSION, "engine": "factored",
        "process": pid, "product": proc["product"],
        "product_def": {k: spec.get(k) for k in ("name", "formula", "unit", "chain", "raw_materials", "utilities", "byproducts",
                                                 "capex", "n_np", "n_p", "n_np_src", "utilities_note", "market_price",
                                                 "market_src", "template_used")},
        "product_flags": pflags,
        "site": _resolve_site(c["site"], all_sites=True) if c.get("site") else None,
        "location": loc,
        "night_power_mode": None, "optimised": False,
        "lcox": {"value": lcox, "unit": proc["unit"]},
        "lcoh_usd_per_kg": None,
        "design": {"capacity_tpa": cap},
        "production": {"product_t_yr": eco["product_t"], "h2_t_yr": 0.0},
        "capex_usd": eco["capex_usd"], "capex_total_usd": eco["capex_total_usd"],
        "capex_basis": eco["capex_basis"],
        "variable_items": {"raw_materials": eco["raw_materials"], "utilities": eco["utilities"], "byproducts": eco["byproducts"]},
        "annual_usd": au,
        "breakdown_per_unit": eco["breakdown_per_unit"],
        "opex": finance.opex_view(eco),
        "capex_estimate": finance.capex_estimate(eco, a),
        "profitability": prof_block,
        "pricing": pricing_blk,
        "economics": econ,
        "mech_design": None,
        "uncertainty": None,
        "environment": {"water_m3_yr": None, "water_m3_per_t_product": None, "water_src": None, "grid_co2_t_yr": None,
                        "grey_reference_tco2_per_t": None, "co2_avoided_t_yr": None, "items": [],
                        "note": "Factored estimate: no water, grid or hazard model for this product. Write the HSE screen "
                                "from the product's safety data sheet."},
        "monthly": None,
        "sensitivity": sens,
        "npv_tornado": npv_tornado,
        "benchmark": bm,
        "assumptions_used": {k: used[k] for k in keys},
        "flagged_inputs": fl,
        "data_source": {"resource": "none: a factored estimate needs no weather data", "year": c.get("year"), "hours": None},
        "warnings": warnings,
        "config": c,
    }
    return _clean(result)


def _apply_wacc_from_components(c, a, used):
    """v0.9 financing: when the user gives a cost of equity, the WACC is BUILT from the components
    (E/V ke + D/V kd (1 - t)) and replaces plant.wacc everywhere (levelised cost, NPV, break-even), so the discount
    rate and the financing structure can never disagree."""
    f = (c.get("finance") or {}) if isinstance(c.get("finance"), dict) else {}
    fc = f.get("financing") if isinstance(f.get("financing"), dict) else {}
    if fc.get("ke") is None:
        return None
    w = finance.wacc_parts(a, fc["ke"])["wacc"]
    if "plant.wacc" in (c.get("overrides") or {}):
        c.setdefault("_notes", []).append("plant.wacc override replaced by the WACC built from the financing structure "
                                          "(cost of equity given): %.4f" % w)
    a["plant.wacc"] = w
    used["plant.wacc"].update(v=w, status="override", src="WACC built from the financing structure: E/V x ke + D/V x kd_real x (1 - t)")
    return w


def _location_warnings(loc):
    w = []
    if loc["flagged"]:
        w.append(f"Location data for {loc['site']}: indicative or unverified values - " + ", ".join(loc["flagged"]) + ".")
    if loc["missing"]:
        w.append(f"Location data for {loc['site']}: not published / not found, so NOT costed - " + ", ".join(loc["missing"]) + ".")
    return w


def compare_sites(config=None, sites=None):
    base = _merge(config)
    names = sites or sites_for(base["process"])   # v0.6: per-process candidate list (green_ammonia = all 6)
    out = []
    for s in names:
        c = copy.deepcopy(base)
        c["site"] = s
        out.append(evaluate(c))
    return sorted(out, key=lambda r: (not r.get("ok"), (r.get("lcox") or {}).get("value") or float("inf")))


def scenarios(config=None, ids=None):
    """Named scenarios side by side (assumptions.json 'scenarios'). The base config is evaluated
    first (optimised if asked); each scenario then re-evaluates THAT design with its overrides and
    price, so only the named inputs move. Returns {"ok", "design", "rows": [...]}; never raises."""
    try:
        base_cfg = _merge(config)
        base_cfg.update(sensitivity=False, uncertainty=False)
        base = evaluate(base_cfg)
        if not base.get("ok"):
            return base
        defs = {s["id"]: s for s in list_scenarios()}
        base_price = (base.get("profitability") or {}).get("price")
        rows = []
        for sid in (ids or list(defs)):
            if sid not in defs:
                return {"ok": False, "error": f"unknown scenario '{sid}'. Known: {', '.join(defs)}",
                        "engine_version": VERSION}
            s = defs[sid]
            if s.get("process") and s["process"] != base["process"]:
                continue
            c = copy.deepcopy(base_cfg)
            c["design"] = {k: base["design"][k] for k in ("el_mw", "pv_mw", "wind_mw")}
            c["overrides"] = {**(c.get("overrides") or {}), **s["overrides"]}
            fin = c.get("finance") if isinstance(c.get("finance"), dict) else {}
            if s.get("price") is not None:
                if fin.get("margin") is not None:
                    # v0.8: the price is derived; a scenario's named price becomes its market reference
                    c["finance"] = {**fin, "market_ref": s["price"]}
                else:
                    c["finance"] = {"price": s["price"]}
            if fin.get("margin") is not None and base_price is not None:
                # v0.9: every row sold at the realistic case's price, so NPV / IRR rank the scenarios
                c["finance"] = {**(c.get("finance") or fin), "fixed_price": base_price}
            r = evaluate(c)
            if not r.get("ok"):
                return r
            p = r["profitability"] or {}
            pr = r.get("pricing") or {}
            v = pr.get("verdict") or {}
            rows.append({"id": sid, "label": s["label"], "src": s["src"], "overrides": s["overrides"],
                         "case": s.get("case"), "at_market": pr.get("at_market"),
                         "roi": p.get("roi"), "discounted_payback_yr": p.get("discounted_payback_yr"),
                         "tci_usd": p.get("tci_usd"),
                         "lcox": r["lcox"]["value"], "unit": r["lcox"]["unit"],
                         "capex_total_usd": r["capex_total_usd"], "verdict": (r.get("benchmark") or {}).get("verdict"),
                         "price": p.get("price"), "price_label": (p.get("price_option") or {}).get("label"),
                         "npv_usd": p.get("npv_usd"), "irr": p.get("irr"), "payback_yr": p.get("payback_yr"),
                         "breakeven_price": pr.get("breakeven_price", p.get("breakeven_price")),
                         "market_price": v.get("market_price"), "market_verdict": v.get("code"),
                         "market_ref": s.get("price") if fin.get("margin") is not None else None,
                         "marr": p.get("marr"), "npv_marr_usd": p.get("npv_marr_usd"),
                         "marr_decision": p.get("marr_decision")})
        return _clean({"ok": True, "engine_version": VERSION, "process": base["process"], "site": base["site"],
                       "price": base_price,
                       "design": base["design"], "note": "design held at the base-case sizing; only the named inputs move; "
                                                         "every row sold at the realistic case's price",
                       "rows": rows})
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}", "engine_version": VERSION}


def design_defaults():
    """Sourced defaults of the plant-design checks (assumptions.json 'design_checks')."""
    return copy.deepcopy(engine.load_assumptions()["_design_checks"])


def site_matrix(lcox_by_site=None, weights=None, scores=None, sites=None):
    """Qualitative site-factor matrix (v0.5, site_matrix.py; data in assumptions.json "site_factors").
    lcox_by_site = {site: LCOx} from compare_sites (adds the computed 'lcoa' factor); weights = {factor: w};
    scores = {site: {factor: 1..5}}. Returns {"ok", "factors", "rows", "ranking", "facts", "flagged_cells",
    "unverified_facts", ...}. Never raises."""
    try:
        import site_matrix as SM
        a = engine.load_assumptions()
        known = list(list_sites())
        unknown = [s for s in list(lcox_by_site or {}) + list(scores or {}) + list(sites or []) if s not in known]
        if unknown:
            raise ValueError(f"unknown site '{unknown[0]}'")
        # v0.6: by default only sites with judged factor scores enter the matrix (Sohar and Sur have none yet);
        # they are listed in "not_scored" and their LCOx is left out of the LCOA scaling.
        scored = set(a["_site_factors"].get("scores") or {})
        names = list(sites) if sites else [s for s in known if s in scored]
        not_scored = [s for s in known if s not in names and (lcox_by_site is None or s in lcox_by_site)]
        lc = {k: v for k, v in lcox_by_site.items() if k in names} if lcox_by_site else None
        out = SM.site_matrix(a, names, lc, weights, scores)
        return _clean({"ok": True, "engine_version": VERSION, "not_scored": not_scored, **out})
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}", "engine_version": VERSION}


def parse_simulation(data, filename, mapping=None):
    """Read an Aspen HYSYS export (.xlsx / .xls / .csv workbook or stream table) or the template CSV and
    map it onto the hand-calculation check values (sim_import.py). data = file bytes; mapping =
    {key: [item ids]} to correct the automatic mapping. Returns {"ok", "format", "items", "mapping",
    "values", "warnings", ...}; `values` can be passed as design_checks inputs["sim"]. Never raises."""
    try:
        import sim_import
        return _clean({"ok": True, "engine_version": VERSION, **sim_import.parse(data, filename, mapping)})
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}", "engine_version": VERSION}


def simulation_template():
    """Template CSV (text) for parse_simulation: key, value, unit, description."""
    import sim_import
    return sim_import.template_csv()


def design_checks(config=None, inputs=None, result=None, site_lcox=None, site_inputs=None):
    """Plant-design project checks on one evaluated plant (v0.4, design_checks.py):
    capacity basis, CAPEX by capacity-factor scaling + viability cross-check, hand-calc mass and
    energy balance vs simulation values, design constraints, and a report-section map (markdown).

    inputs (all optional): {"nameplate_tpd", "load_factor", "ref_cost_usd", "ref_capacity", "new_capacity",
    "exponent", "cepci_ref", "cepci_new", "fixed_opex_frac", "basis_tpd",
    "sim": {"mass_in","mass_out","h2","power_el","power_loop","loop_heat"}}.
    `result` = an evaluate() result to reuse (else `config` is evaluated).
    v0.5: site_lcox = {site: LCOx} (e.g. from compare_sites) adds the site-factor matrix ("site_matrix")
    to the result and the report map; site_inputs = {"weights", "scores"} as in site_matrix(). Never raises."""
    try:
        import design_checks as D
        r = result if result is not None else evaluate(config)
        if not r.get("ok"):
            return r
        i = inputs or {}
        a = engine.load_assumptions()
        for k, v in ((r.get("config") or {}).get("overrides") or {}).items():
            if k in a:
                a[k] = float(v)
        price = (r.get("profitability") or {}).get("price")
        cap = D.capacity_basis(r, a, i.get("nameplate_tpd"), i.get("load_factor"))
        cx = D.capex_scaling(r, a, i.get("ref_cost_usd"), i.get("ref_capacity"), i.get("new_capacity"),
                             i.get("exponent"), i.get("cepci_ref"), i.get("cepci_new"), i.get("fixed_opex_frac"),
                             price)
        bal = D.balance_check(a, i.get("basis_tpd"), i.get("sim"))
        cons = D.constraints(r, a)
        sm = None
        if site_lcox:
            si = site_inputs or {}
            sm = site_matrix(site_lcox, si.get("weights"), si.get("scores"))
            if not sm.get("ok"):
                return sm
        md = D.report_markdown(r, cap, cx, bal, cons, sm)
        out = {"ok": True, "engine_version": VERSION, "capacity": cap, "capex_scaling": cx,
               "balance": bal, "constraints": cons, "report_markdown": md}
        if sm is not None:
            out["site_matrix"] = sm
        return _clean(out)
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}", "engine_version": VERSION}


def hourly(config=None):
    """Hourly arrays for plotting (not part of the JSON contract; figures use it)."""
    c = _merge(config)
    r = evaluate(c)
    if not r["ok"]:
        return r, None
    a = engine.load_assumptions()
    for k, v in (c.get("overrides") or {}).items():
        if k in a:
            a[k] = float(v)
    site = _resolve_site(c["site"])
    prof, _ = _profile(site, c["year"], a, c.get("wind_correction", "gwa"), [])
    d = r["design"]
    sim, _ = engine.evaluate_design(prof, d["pv_mw"], d["wind_mw"], d["el_mw"], a,
                                    PROCESSES[c["process"]], r["night_power_mode"])
    return r, {"prof": prof, "sim": sim}
