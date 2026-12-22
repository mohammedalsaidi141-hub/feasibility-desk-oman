# -*- coding: utf-8 -*-
"""Factored-estimate engine for any chemical product (v0.8). Internal module; callers use feasibility.py.

Method (Peters, Timmerhaus & West ch.6; Turton; Sinnott 2005 section 6.9, Table 6.6):
    FCI      six-tenths rule  C1 = C0 x (CEPCI1 / CEPCI0) x (Q1 / Q0)^n   (CHPE5412ch6 slides 28, 45), or a typed FCI;
             x factored.capex_mult (1 = as entered)
    variable raw materials + utilities = sum(quantity per t x price) x output
    fixed    maintenance = factored.maintenance_frac x FCI (Sinnott Table 6.6 item 5); every other textbook item
             (labour, supervision, lab, supplies, overhead, insurance, local taxes, royalties, general expenses)
             is added by economics.total_product_cost, exactly as for the Power-to-X plant
    credits  by-products = sum(quantity per t x price) x output (revenue, not a negative cost)
    LCOx     (FCI x CRF(wacc, life) + maintenance + raw materials + utilities) / output, gross of credits

The returned dict has the same keys as engine.economics() so finance.py and economics.py run on it unchanged.
"""
import json
import math
import os

import engine

HERE = os.path.dirname(os.path.abspath(__file__))

CAPEX_METHODS = ("scaled", "fci")
MAX_ITEMS = 12


def load_products(path=os.path.join(HERE, "products.json")):
    with open(path, encoding="utf-8") as f:
        return json.load(f)["products"]


def _flag(src):
    s = str(src or "").strip().upper()
    return (not s) or s.startswith("FLAG") or s.startswith("TODO")


def spec_for(product_id, custom=None):
    """The factored spec for a preset id, or the user's custom spec (already validated by the caller)."""
    prods = load_products()
    if product_id == "custom":
        base = dict(prods["custom"])
        if custom:
            base.update(custom)
        else:
            tpl = prods[base.get("template") or "methanol"]
            for k in ("raw_materials", "utilities", "byproducts", "capex", "n_np", "n_p", "n_np_src", "utilities_note",
                      "land_m2", "land_src"):
                if k in tpl:
                    base[k] = json.loads(json.dumps(tpl[k]))
            base["template_used"] = base.get("template") or "methanol"
        return base
    p = prods.get(product_id)
    if not p or p.get("engine") != "factored":
        raise ValueError(f"'{product_id}' is not a factored product")
    return json.loads(json.dumps(p))


def capex(spec, capacity_tpa, a):
    """FCI (USD) and a record of how it was built."""
    c = spec.get("capex") or {}
    m = c.get("method", "scaled")
    mult = float(a.get("factored.capex_mult", 1.0))
    warnings = []
    if m == "fci":
        fci0 = float(c["fci_usd"])
        rec = {"method": "fci", "fci_usd_entered": fci0, "src": c.get("src", "user input"),
               "equation": "FCI typed by the user (does not change with capacity)"}
        if c.get("fci_capacity_tpa") and abs(float(c["fci_capacity_tpa"]) - capacity_tpa) > 1e-6 * capacity_tpa:
            warnings.append("The typed FCI was entered for a different capacity; it is NOT rescaled. Use the six-tenths "
                            "basis to scale a cost to another size.")
    elif m == "scaled":
        C0, Q0, n = float(c["ref_cost_usd"]), float(c["ref_capacity_tpa"]), float(c.get("exponent", 0.6))
        e0, e1 = c.get("cepci_ref"), c.get("cepci_new")
        fe = float(e1) / float(e0) if (e0 and e1) else 1.0
        R = capacity_tpa / Q0
        fci0 = C0 * fe * R ** n
        rec = {"method": "scaled", "ref_label": c.get("ref_label"), "ref_cost_usd": C0, "ref_capacity_tpa": Q0,
               "ref_year": c.get("ref_year"), "exponent": n, "cepci_ref": e0, "cepci_new": e1, "fe": fe,
               "capacity_ratio": R, "src": c.get("src", "user input"),
               "equation": "C1 = C0 x (CEPCI1 / CEPCI0) x (Q1 / Q0)^n"}
        if not (0.1 <= R <= 10):
            warnings.append(f"Capacity ratio {R:.2f} is outside 1/10-10: the six-tenths rule is not valid there "
                            "(CHPE5412ch6 slide 28).")
        if not (0.3 <= n <= 1.2):
            warnings.append(f"Exponent {n:g} is outside the course range 0.3-1.2 (CHPE5412ch6 slide 28).")
        if fe == 1.0:
            warnings.append("No CEPCI pair entered: the cost stays in the reference cost year.")
    else:
        raise ValueError(f"capex.method must be one of {', '.join(CAPEX_METHODS)}")
    fci = fci0 * mult
    rec.update(fci_before_mult_usd=fci0, capex_mult=mult, fci_usd=fci, flagged=_flag(rec.get("src")))
    return fci, rec, warnings


def _items(lst, P, price_mult=1.0):
    out = []
    for it in lst or []:
        q, pr = float(it["qty"]), float(it["price"]) * float(price_mult)
        out.append({"name": str(it["name"]), "qty_per_t": q, "unit": it.get("unit", ""), "price": pr,
                    "price_unit": it.get("price_unit", "USD/unit"), "usd_per_t": q * pr, "usd_yr": q * pr * P,
                    "qty_src": it.get("qty_src", "user input"), "price_src": it.get("price_src", "user input"),
                    "flagged": _flag(it.get("qty_src", "user input")) or _flag(it.get("price_src", "user input"))})
    return out


def economics(spec, capacity_tpa, a):
    """engine.economics()-shaped dict for a factored product at `capacity_tpa` t/yr of product."""
    P = float(capacity_tpa)
    fci, crec, warnings = capex(spec, P, a)
    f = engine.crf(a["plant.wacc"], a["plant.life_yr"])
    fm = float(a.get("factored.feed_price_mult", 1.0))
    raw = _items(spec.get("raw_materials"), P, fm)
    util = _items(spec.get("utilities"), P, fm)
    byp = _items(spec.get("byproducts"), P)
    names = [i["name"] for i in raw + util]
    if len(set(names)) != len(names):
        raise ValueError("raw material and utility names must be unique")
    maint = a["factored.maintenance_frac"] * fci
    variable = {i["name"]: i["usd_yr"] for i in raw + util}
    annual = {"Process plant": fci * f + maint}
    annual.update(variable)
    total = sum(annual.values())
    credit = sum(i["usd_yr"] for i in byp)
    return {
        "engine": "factored",
        "capex_usd": {"Process plant": fci}, "capex_total_usd": fci,
        "annual_usd": annual, "annual_total_usd": total,
        "fixed_om_usd": {"Process plant": maint},
        "variable_usd": variable,
        "raw_material_items": [i["name"] for i in raw], "utility_items": [i["name"] for i in util],
        "variable_src": {"raw": "; ".join(f"{i['name']}: {i['qty_src']} | price: {i['price_src']}" for i in raw) or "none",
                         "util": "; ".join(f"{i['name']}: {i['qty_src']} | price: {i['price_src']}" for i in util)
                         or (spec.get("utilities_note") or "none")},
        "replacements": [],
        "capital_charge_usd": {"Process plant": fci * f},
        "product_t": P, "h2_t": 0.0,
        "lcox": total / P if P > 0 else float("inf"),
        "breakdown_per_unit": {k: v / P for k, v in annual.items()} if P > 0 else {},
        "stack_replacements": 0, "synth_capacity_tpa": 0.0,
        "byproduct_credit_usd_yr": credit,
        "byproducts": byp, "raw_materials": raw, "utilities": util,
        "capex_basis": crec, "maintenance_usd_yr": maint,
        "warnings": warnings,
    }


def flagged_fields(spec, eco):
    """Product-definition values with no verified source: [{"key", "label", "why"}] (keys 'product:...')."""
    out = []
    for grp, lst in (("raw", eco["raw_materials"]), ("util", eco["utilities"]), ("byp", eco["byproducts"])):
        for i in lst:
            for part in ("qty", "price"):
                src = i[part + "_src"]
                if _flag(src):
                    out.append({"key": f"product:{grp}:{i['name']}:{part}",
                                "label": f"{i['name']} {'quantity per tonne' if part == 'qty' else 'price'}", "why": src})
    if eco["capex_basis"]["flagged"]:
        out.append({"key": "product:capex", "label": "CAPEX basis (" + str(eco["capex_basis"].get("ref_label") or "typed FCI") + ")",
                    "why": eco["capex_basis"]["src"]})
    if _flag(spec.get("n_np_src", "user input")):
        out.append({"key": "product:n_np", "label": "Number of processing steps (labour)", "why": spec.get("n_np_src")})
    if _flag(spec.get("utilities_note", "")) and spec.get("utilities_note"):
        out.append({"key": "product:utilities", "label": "Utilities not costed", "why": spec["utilities_note"]})
    return out


def sensitivity(spec, capacity_tpa, a, swing=0.2):
    """Tornado on the levelised cost: WACC, CAPEX, maintenance and every raw-material / utility price, +/-swing."""
    base = economics(spec, capacity_tpa, a)["lcox"]
    rows = []

    def run(b=None, s2=None):
        return economics(s2 or spec, capacity_tpa, b or a)["lcox"]

    for key, label in (("plant.wacc", "Cost of capital (WACC)"), ("factored.capex_mult", "Plant build cost (FCI)"),
                       ("factored.maintenance_frac", "Maintenance (% of FCI)")):
        vals = []
        for s in (1 - swing, 1 + swing):
            b = dict(a)
            b[key] = a[key] * s
            vals.append(run(b))
        rows.append({"key": key, "input": label, "low": vals[0], "high": vals[1], "span": abs(vals[1] - vals[0])})
    for grp in ("raw_materials", "utilities"):
        for idx, it in enumerate(spec.get(grp) or []):
            vals = []
            for s in (1 - swing, 1 + swing):
                s2 = json.loads(json.dumps(spec))
                s2[grp][idx]["price"] = float(it["price"]) * s
                vals.append(run(None, s2))
            if abs(vals[1] - vals[0]) > 0:
                rows.append({"key": "", "input": f"{it['name']} price", "low": vals[0], "high": vals[1],
                             "span": abs(vals[1] - vals[0])})
    rows.sort(key=lambda r: -r["span"])
    return {"swing": swing, "base": base, "rows": rows}


def validate_custom(raw):
    """Clean and bound-check a user-entered custom product. Raises ValueError with a readable message."""
    if not isinstance(raw, dict):
        raise ValueError("product must be an object")
    out = {}
    name = str(raw.get("name") or "").strip()
    if not name or len(name) > 60:
        raise ValueError("product.name is required (at most 60 characters)")
    out["name"] = name
    formula = str(raw.get("formula") or name).strip()[:16]
    out["formula"] = formula
    out["unit"] = f"USD/t {formula}"

    def num(v, what, lo, hi):
        try:
            v = float(v)
        except (TypeError, ValueError):
            raise ValueError(f"{what} must be a number")
        if not math.isfinite(v) or not (lo <= v <= hi):
            raise ValueError(f"{what} = {v:g} is outside the allowed range [{lo:g}, {hi:g}]")
        return v

    for grp, label in (("raw_materials", "raw material"), ("utilities", "utility"), ("byproducts", "by-product")):
        lst = raw.get(grp) or []
        if not isinstance(lst, list) or len(lst) > MAX_ITEMS:
            raise ValueError(f"product.{grp} must be a list of at most {MAX_ITEMS} rows")
        clean = []
        for i, it in enumerate(lst):
            if not isinstance(it, dict):
                raise ValueError(f"product.{grp}[{i}] must be an object")
            nm = str(it.get("name") or "").strip()
            if not nm or len(nm) > 60:
                raise ValueError(f"every {label} needs a name (at most 60 characters)")
            row = {"name": nm, "qty": num(it.get("qty"), f"{label} '{nm}' quantity per tonne", 0, 1e6),
                   "unit": str(it.get("unit") or "unit")[:24],
                   "price": num(it.get("price"), f"{label} '{nm}' price", 0, 1e7),
                   "price_unit": str(it.get("price_unit") or "USD/unit")[:24]}
            for s in ("qty_src", "price_src"):
                row[s] = str(it.get(s) or "user input")[:600]
            if it.get("tariff") not in (None, ""):
                if it["tariff"] not in ("electricity", "water", "gas"):
                    raise ValueError(f"{label} '{nm}': tariff must be electricity, water or gas")
                row["tariff"] = it["tariff"]
            clean.append(row)
        out[grp] = clean
    if not out["raw_materials"]:
        raise ValueError("add at least one raw material")
    c = raw.get("capex") or {}
    if not isinstance(c, dict):
        raise ValueError("product.capex must be an object")
    m = c.get("method", "scaled")
    if m == "fci":
        out["capex"] = {"method": "fci", "fci_usd": num(c.get("fci_usd"), "typed FCI (USD)", 1e5, 1e12),
                        "src": str(c.get("src") or "user input")[:600]}
        if c.get("fci_capacity_tpa") not in (None, ""):
            out["capex"]["fci_capacity_tpa"] = num(c.get("fci_capacity_tpa"), "capacity of the typed FCI", 1, 2e7)
    elif m == "scaled":
        cc = {"method": "scaled", "ref_label": str(c.get("ref_label") or "reference plant")[:120],
              "ref_cost_usd": num(c.get("ref_cost_usd"), "reference plant cost (USD)", 1e5, 1e12),
              "ref_capacity_tpa": num(c.get("ref_capacity_tpa"), "reference plant capacity (t/yr)", 1, 2e7),
              "exponent": num(c.get("exponent", 0.6), "scaling exponent", 0.3, 1.2),
              "src": str(c.get("src") or "user input")[:600]}
        for k, what in (("cepci_ref", "CEPCI of the reference year"), ("cepci_new", "CEPCI of the target year")):
            v = c.get(k)
            cc[k] = None if v in (None, "") else num(v, what, 1, 1e5)
        if (cc["cepci_ref"] is None) != (cc["cepci_new"] is None):
            raise ValueError("enter both CEPCI values or neither")
        if c.get("ref_year") not in (None, ""):
            cc["ref_year"] = int(num(c.get("ref_year"), "reference cost year", 1950, 2100))
        out["capex"] = cc
    else:
        raise ValueError("capex.method must be 'scaled' (six-tenths rule) or 'fci' (typed FCI)")
    out["n_np"] = num(raw.get("n_np", 10), "number of fluid-processing steps (N_np)", 0, 200)
    out["n_p"] = num(raw.get("n_p", 0), "number of particulate-processing steps (P)", 0, 20)
    out["n_np_src"] = str(raw.get("n_np_src") or "user input")[:600]
    mp = raw.get("market_price")
    out["market_price"] = None if mp in (None, "") else num(mp, "market reference price (USD/t)", 0, 1e7)
    out["market_src"] = str(raw.get("market_src") or "user input")[:600]
    if raw.get("land_m2") not in (None, ""):
        out["land_m2"] = num(raw.get("land_m2"), "plot area (m2)", 0, 1e8)
        out["land_src"] = str(raw.get("land_src") or "user input")[:600]
    if raw.get("utilities_note"):
        out["utilities_note"] = str(raw["utilities_note"])[:600]
    return out
