# -*- coding: utf-8 -*-
"""Profitability, uncertainty and screening blocks on top of engine.economics() (v0.3).

Internal module (callers use feasibility.py). Plain arithmetic, deterministic.

Cash-flow convention (course deck CHPE5412 ch.6, slides 2-3 and 51-55; Peters et al. ch.6):
    year t = 0 .. C-1     construction: fixed capital (FCI) spread evenly over C years
    year t = C            start-up: working capital (WC) invested
    year t = C+k, k=1..N  operation year k: revenue = price x output (year 1 at the ramp fraction),
                          cash cost = fixed O&M + variable (water, grid) + replacements due that year,
                          depreciation D straight-line over the depreciation life,
                          tax = max(0, revenue - cash cost - D) x tax rate   (no loss carry-forward),
                          cash flow = revenue - cash cost - tax           (= NP + D, slide 53)
    year t = C+N          WC recovered, plus salvage x FCI.
Discounting at plant.wacc (the same real rate as the LCOx), to t = 0. The investment decision also
reports NPV at finance.marr and the rule IRR >= MARR -> accept (Peters ch.8); MARR never touches the LCOx.

Identity used by the tests: with tax 0, construction 0, ramp 1, WC 0, salvage 0, the price at
which NPV = 0 equals the engine's LCOx exactly (same costs, same discounting).
"""
import math

import numpy as np

import engine


# ------------------------------------------------------------------ helpers
def _price_option(a, process_id, price):
    """Resolve the product price: a number, a named option from assumptions.market, or None
    (= the process default). Returns (value or None, meta dict)."""
    mk = (a.get("_market") or {}).get(process_id) or {}
    opts = mk.get("prices") or {}
    if price is None:
        price = mk.get("default")
    if price is None:
        return None, {"id": None, "label": "no sourced price for this product - type one to get NPV/IRR", "src": ""}
    if isinstance(price, str):
        if price not in opts:
            raise ValueError(f"unknown price option '{price}'. Known: {', '.join(opts) or 'none'}")
        o = opts[price]
        return float(o["v"]), {"id": price, "label": o.get("label", price), "src": o.get("src", ""),
                               "unit": o.get("unit"), "year": o.get("year")}
    v = float(price)
    if not math.isfinite(v) or v < 0:
        raise ValueError("price must be a non-negative number")
    return v, {"id": "user", "label": "price entered by the user", "src": "user input"}


def price_options(a, process_id):
    mk = (a.get("_market") or {}).get(process_id) or {}
    return {"default": mk.get("default"),
            "options": [{"id": k, **{kk: vv for kk, vv in o.items()}} for k, o in (mk.get("prices") or {}).items()]}


def _npv(cfs, r):
    return sum(cf / (1 + r) ** t for t, cf in enumerate(cfs))


def _irr(cfs, lo=-0.99, hi=1.0):
    f_lo, f_hi = _npv(cfs, lo), _npv(cfs, hi)
    if f_lo * f_hi > 0:
        return None
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        f = _npv(cfs, mid)
        if (f > 0) == (f_lo > 0):
            lo, f_lo = mid, f
        else:
            hi = mid
    return 0.5 * (lo + hi)


def _payback(cum, start):
    """Years after start-up (index `start`) until the cumulative cash flow turns >= 0,
    linearly interpolated inside the crossing year. None if never."""
    for t in range(start + 1, len(cum)):
        if cum[t] >= 0 > cum[t - 1]:
            return (t - 1 - start) + (-cum[t - 1]) / (cum[t] - cum[t - 1])
    return None


# ------------------------------------------------------------------ cash flows
def cash_flows(eco, a, price, dep_schedule=None, extra_revenue_usd_yr=0.0, extras=None):
    """Yearly after-tax cash flows for one design at one price. Returns (rows, cfs, x).
    v0.6 (defaults = v0.3 behaviour): dep_schedule = list of fractions of FCI for operation years 1..n
    (e.g. MACRS 7-yr) instead of straight line; extra_revenue_usd_yr = by-product credit at full output
    (scaled by the year-1 ramp like the main product).
    v0.8: extras = full_extras(...) puts the cash flows on the FULL total-product-cost basis: the textbook TPC
    additions as a yearly cost, non-recoverable input VAT on purchases (opex_mult) and on the FCI, customs duty
    (capitalised: depreciated with the FCI), and optional loss carry-forward. extras=None = the v0.7 engine basis."""
    C = max(0, int(round(a["finance.construction_yr"])))
    N = int(round(a["plant.life_yr"]))
    ex = extras or {}
    fci = eco["capex_total_usd"] + float(ex.get("capex_extra_usd", 0.0))
    opex_mult = float(ex.get("opex_mult", 1.0))
    extra_fixed = float(ex.get("extra_fixed_usd_yr", 0.0))
    lcf = int(ex.get("loss_cf_years", 0) or 0)
    hol = int(ex.get("cit_holiday_yr", 0) or 0)      # v0.9: income-tax holiday, operation years 1..hol
    wc_frac = a["finance.working_capital_frac"]
    wc = fci * wc_frac / (1 - wc_frac) if wc_frac < 1 else 0.0         # WC = frac x TCI, TCI = FCI + WC
    dep_n = max(1, int(round(a["finance.depreciation_yr"])))
    dep = fci / dep_n
    if dep_schedule is not None:
        sched = [fci * f for f in dep_schedule]
    else:
        sched = [dep] * dep_n
    tax = a["finance.tax_rate"]
    ramp = a["finance.first_year_capacity_frac"]
    fixed = sum(eco["fixed_om_usd"].values())
    var_full = sum(eco["variable_usd"].values())
    repl = {}
    for r in eco["replacements"]:
        repl[r["year"]] = repl.get(r["year"], 0.0) + r["usd"]

    rows = []
    for t in range(C):
        rows.append({"year": t, "phase": "construction", "capex": fci / C, "revenue": 0.0, "opex": 0.0,
                     "depreciation": 0.0, "tax": 0.0})
    rows.append({"year": C, "phase": "start-up", "capex": fci if C == 0 else 0.0, "wc": wc,
                 "revenue": 0.0, "opex": 0.0, "depreciation": 0.0, "tax": 0.0})
    losses = []            # [operation year made, amount still available] for loss carry-forward
    for k in range(1, N + 1):
        f = ramp if k == 1 else 1.0
        rev = (price * eco["product_t"] + extra_revenue_usd_yr) * f
        opex = (fixed + var_full * f + repl.get(k, 0.0)) * opex_mult + extra_fixed
        d = sched[k - 1] if k <= len(sched) else 0.0
        taxable = rev - opex - d
        if k <= hol:
            # tax holiday: no income tax. Conservative: a loss made inside the holiday is NOT carried forward
            # (PwC Oman 'Deductions' allows it only for a mandatory exempt period; zone holidays are not confirmed as such)
            tx = 0.0
        elif lcf > 0:
            losses = [l for l in losses if k - l[0] <= lcf and l[1] > 0]
            if taxable < 0:
                losses.append([k, -taxable])
                base = 0.0
            else:
                base = taxable
                for l in losses:
                    use = min(base, l[1])
                    l[1] -= use
                    base -= use
                    if base <= 0:
                        break
            tx = max(0.0, base) * tax
        else:
            tx = max(0.0, taxable) * tax
        row = {"year": C + k, "phase": "operation", "capex": 0.0, "revenue": rev, "opex": opex,
               "depreciation": d, "tax": tx}
        if k == N:
            row["wc"] = -wc
            row["salvage"] = a["finance.salvage_frac"] * fci
        rows.append(row)
    cfs = []
    for row in rows:
        cf = row["revenue"] - row["opex"] - row["tax"] - row["capex"] - row.get("wc", 0.0) + row.get("salvage", 0.0)
        row["cash_flow"] = cf
        cfs.append(cf)
    return rows, cfs, {"C": C, "N": N, "wc": wc, "fci": fci, "dep": dep, "fixed": fixed, "var": var_full}


def npv_at(eco, a, price, rate=None, extras=None):
    """NPV at `rate` (default plant.wacc). extras = full-basis add-ons (see cash_flows)."""
    ex = extras or {}
    return _npv(cash_flows(eco, a, price, extra_revenue_usd_yr=float(ex.get("credit_usd_yr", 0.0)), extras=extras)[1],
                a["plant.wacc"] if rate is None else rate)


def breakeven_price(eco, a, rate=None, extras=None):
    """Product price at which NPV = 0 (after tax) at `rate` (default plant.wacc). NPV is increasing in price.
    A by-product credit larger than every cost would give a negative break-even; the price is floored at 0."""
    lo, hi = 0.0, max(1.0, eco["lcox"] if math.isfinite(eco["lcox"]) else 1e4)
    if npv_at(eco, a, 0.0, rate, extras) >= 0:
        return 0.0
    while npv_at(eco, a, hi, rate, extras) < 0 and hi < 1e12:
        hi *= 2
    for _ in range(100):
        mid = 0.5 * (lo + hi)
        if npv_at(eco, a, mid, rate, extras) > 0:
            hi = mid
        else:
            lo = mid
    return 0.5 * (lo + hi)


# ------------------------------------------------------------------ v0.8 full basis, taxes, break-even + margin
def tax_options(a, cfg=None):
    """Resolve the user's tax switches against assumptions.json tax_method defaults (validated by the caller)."""
    d = dict(((a.get("_tax_method") or {}).get("defaults") or {}))
    d.setdefault("loss_carry_forward", False)
    d.setdefault("input_vat_recoverable", True)
    d.setdefault("customs_duty", False)
    d.setdefault("sales", "export")
    for k, v in (cfg or {}).items():
        if k in d:
            d[k] = v
    if d["sales"] not in ("export", "domestic"):
        raise ValueError("taxes.sales must be 'export' or 'domestic'")
    return d


def full_extras(eco, a, tpc, credit_usd_yr, tax, delivered_equipment_frac=None):
    """The add-ons that move the cash flows from the engine basis to the FULL total-product-cost basis
    (economics.py:360-362 approach, extended with VAT and duty). tpc = economics.total_product_cost(...).
    v0.9: a["_location"] (location.resolve) adds the site's one-time infrastructure cost (capitalised), the zone's
    income-tax holiday, its customs exemption and the special-zone VAT treatment. Each benefit enters ONCE:
    duty is either charged (capitalised) or exempt; the holiday only switches the CIT line off; the land lease is
    a TPC line (economics.py), never part of the FCI."""
    tm = a.get("_tax_method") or {}
    loc = a.get("_location")
    inc = (loc or {}).get("incentives") or {}
    vat = float(a["taxes.vat_rate"])
    vat_nr = 0.0 if tax["input_vat_recoverable"] else vat
    if vat_nr and inc.get("vat_special_zone"):
        vat_nr = 0.0          # supplies within / into a VAT Special Zone may be zero-rated: nothing left unrecovered
    added = [i for i in tpc["items"] if not i["in_engine_lcox"]]
    added_total = sum(i["usd_yr"] for i in added)
    vatable_keys = set(tm.get("vatable_tpc_items") or [])
    vatable_added = sum(i["usd_yr"] for i in added if i["key"] in vatable_keys)
    fci = eco["capex_total_usd"]
    de_frac = 1.0 if delivered_equipment_frac is None else float(delivered_equipment_frac)
    duty_assessed = float(a["taxes.customs_duty_rate"]) * de_frac * fci if tax["customs_duty"] else 0.0
    exempt = bool(inc.get("customs_exempt")) and duty_assessed > 0
    duty = 0.0 if exempt else duty_assessed
    infra = float((loc or {}).get("infra_usd") or 0.0)
    capex_vat = vat_nr * (fci + duty + infra)
    return {"extra_fixed_usd_yr": added_total + vat_nr * vatable_added,
            "opex_mult": 1.0 + vat_nr,
            "capex_extra_usd": duty + capex_vat + infra,
            "loss_cf_years": int(a["taxes.loss_cf_years"]) if tax["loss_carry_forward"] else 0,
            "cit_holiday_yr": int(inc.get("cit_holiday_yr") or 0),
            "credit_usd_yr": float(credit_usd_yr or 0.0),
            "_parts": {"tpc_added_usd_yr": added_total, "vatable_added_usd_yr": vatable_added, "vat_nr_rate": vat_nr,
                       "duty_usd": duty, "duty_assessed_usd": duty_assessed, "duty_exempt": exempt,
                       "capex_vat_usd": capex_vat, "infra_usd": infra, "delivered_equipment_frac": de_frac,
                       "regime": (loc or {}).get("regime")}}


def selling_price(be, margin):
    """P = BE x (1 + m), rounded UP to the cent so P >= BE always (asserted)."""
    if margin is None or not math.isfinite(margin) or margin < 0:
        raise ValueError("margin must be a number >= 0 (a negative margin would price below break-even)")
    p = math.ceil(be * (1.0 + margin) * 100.0 - 1e-9) / 100.0
    if p < be:
        p = math.ceil(be * 100.0) / 100.0 + 0.01
    assert p >= be, (p, be)
    return p


def breakeven_waterfall(eco, a, extras, be_rate="wacc"):
    """Cost -> break-even bridge (v0.8a), USD/t. Starts at the levelised cost (LCOx: capital recovery + maintenance
    + feedstock + utilities), adds the other total-product-cost items, non-recoverable VAT / duty and by-product
    credits (exact, no time effects), then switches the time and tax effects on one at a time, re-solving NPV = 0
    after each: build time, first-year ramp-up, working capital, salvage, MARR instead of WACC, income tax.
    The last bar is the break-even exactly (the steps sum to it by construction)."""
    P = eco["product_t"]
    f0 = {"finance.tax_rate": 0.0, "finance.construction_yr": 0, "finance.first_year_capacity_frac": 1.0,
          "finance.working_capital_frac": 0.0, "finance.salvage_frac": 0.0}
    b = dict(a)
    b.update(f0)
    ex0 = dict(extras, loss_cf_years=0)
    crf = engine.crf(a["plant.wacc"], a["plant.life_yr"])
    pr = extras["_parts"]
    lcox = eco["lcox"]
    # exact pieces at zero friction (no tax, no build time, no working capital): BE x P = annualised cost - credit
    steps = [{"key": "lcox", "label": "Levelised cost: capital recovery + maintenance + feedstock + utilities", "usd_per_t": lcox}]
    other = pr["tpc_added_usd_yr"] / P
    vat_added = pr["vat_nr_rate"] * pr["vatable_added_usd_yr"] / P
    capex_extra = extras["capex_extra_usd"] * crf / P
    credit = -extras["credit_usd_yr"] / P
    be0 = breakeven_price(eco, b, None, ex0)
    vat_total = be0 - (lcox + other + credit + capex_extra) if extras["opex_mult"] != 1.0 or vat_added else 0.0
    steps.append({"key": "other_tpc", "label": "Other total-product-cost items (labour, supervision, lab, supplies, "
                                               "overhead, insurance, local taxes, royalties, general expenses)",
                  "usd_per_t": other})
    if abs(vat_total) > 1e-9 or abs(capex_extra) > 1e-9:
        steps.append({"key": "vat_duty", "label": "Non-recoverable VAT, customs duty" + (" and site infrastructure" if pr.get("infra_usd") else ""),
                      "usd_per_t": vat_total + capex_extra})
    if credit:
        steps.append({"key": "credit", "label": "By-product credits (revenue)", "usd_per_t": credit})
    acc = sum(s["usd_per_t"] for s in steps)
    if abs(acc - be0) > 1e-6 * max(1.0, abs(be0)) and be0 > 0:       # the floor at 0 (credit > costs) breaks the identity
        steps.append({"key": "rounding", "label": "Other (replacement timing)", "usd_per_t": be0 - acc})
    prev = be0
    seq = [("construction", "Build time (capital spent before any sales)", {"finance.construction_yr": a["finance.construction_yr"]}),
           ("ramp", "First-year ramp-up", {"finance.first_year_capacity_frac": a["finance.first_year_capacity_frac"]}),
           ("wc", "Working capital", {"finance.working_capital_frac": a["finance.working_capital_frac"]}),
           ("salvage", "Salvage value", {"finance.salvage_frac": a["finance.salvage_frac"]})]
    for key, lab, ov in seq:
        b.update(ov)
        be = breakeven_price(eco, b, None, ex0)
        if abs(be - prev) > 1e-9:
            steps.append({"key": key, "label": lab, "usd_per_t": be - prev})
        prev = be
    rate = None
    if be_rate == "marr":
        rate = a["finance.marr"]
        be = breakeven_price(eco, b, rate, ex0)
        steps.append({"key": "marr", "label": "Discounting at MARR instead of WACC", "usd_per_t": be - prev})
        prev = be
    b["finance.tax_rate"] = a["finance.tax_rate"]
    be = breakeven_price(eco, b, rate, extras)
    steps.append({"key": "tax", "label": "Corporate income tax" + (" (losses carried forward)" if extras.get("loss_cf_years") else "")
                  + (" after a %d-yr tax holiday" % extras["cit_holiday_yr"] if extras.get("cit_holiday_yr") else ""),
                  "usd_per_t": be - prev})
    return {"steps": steps, "breakeven_price": be,
            "note": "Each time step is the change in the NPV = 0 price when that effect is switched on (order matters a "
                    "little); the bars add up to the break-even exactly."}


def pricing(eco, a, tpc, extras, tax, margin, be_rate, market, process_id):
    """Break-even (NPV = 0 after tax, full TPC basis) + margin -> selling price, VAT view, market verdict, taxes table.
    market = {"v", "label", "src", ...} or None. Returns the block (prices in USD/t)."""
    P_t = eco["product_t"]
    rate = a["plant.wacc"] if be_rate == "wacc" else a["finance.marr"]
    be = breakeven_price(eco, a, rate, extras)
    be_wacc = be if be_rate == "wacc" else breakeven_price(eco, a, None, extras)
    be_engine = breakeven_price(eco, a)
    price = selling_price(be, margin)
    vat = float(a["taxes.vat_rate"])
    out_vat_rate = vat if tax["sales"] == "domestic" else 0.0
    parts = extras["_parts"]
    dep_n = max(1, int(round(a["finance.depreciation_yr"])))
    engine_cash = tpc["engine_cash_cost_usd_yr"]
    vat_nr_yr = parts["vat_nr_rate"] * (engine_cash + parts["vatable_added_usd_yr"])
    acct_raw = (tpc["total"] + vat_nr_yr + (parts["duty_usd"] + parts["capex_vat_usd"] + parts.get("infra_usd", 0.0)) / dep_n
                - extras["credit_usd_yr"]) / P_t
    acct = max(0.0, acct_raw)
    warnings = []
    if be <= 0 or acct_raw < 0:
        warnings.append("By-product credits are larger than all the plant's costs: the break-even is floored at 0 and the "
                        "accounting break-even would be negative (%s USD/t, shown as 0). Check the by-product quantities "
                        "and prices." % format(acct_raw, ",.0f"))
    if tax["sales"] == "export" and not tax["input_vat_recoverable"]:
        warnings.append("Export sales are zero-rated, and input VAT on zero-rated supplies is normally recoverable "
                        "(PwC2026OmanOther). 'Not recoverable' is a stress test, not the expected Omani treatment.")
    rows, cfs, x = cash_flows(eco, a, price, extra_revenue_usd_yr=extras["credit_usd_yr"], extras=extras)
    ops = [r for r in rows if r["phase"] == "operation"]
    cit_total = sum(r["tax"] for r in ops)
    tm = a.get("_tax_method") or {}
    S = lambda k: a["_meta"][k]["src"]
    taxes = [
        {"key": "cit", "tax": "Corporate income tax", "rate": a["finance.tax_rate"], "base": "taxable profit",
         "treatment": "cost (after-tax cash flow)" + ("; losses carried forward %d yr" % extras["loss_cf_years"] if extras["loss_cf_years"] else "; no loss carry-forward"),
         "usd_yr": cit_total / len(ops) if ops else 0.0, "note": "average over the operating years at the selling price",
         "src": S("finance.tax_rate"), "status": a["_meta"]["finance.tax_rate"]["status"]},
        {"key": "vat_output", "tax": "VAT on sales (output VAT)", "rate": out_vat_rate,
         "base": "domestic sales" if tax["sales"] == "domestic" else "export sales (zero-rated)",
         "treatment": "pass-through: collected from buyers, paid to the Tax Authority; not a cost",
         "usd_yr": out_vat_rate * price * P_t, "src": S("taxes.vat_rate"), "status": a["_meta"]["taxes.vat_rate"]["status"]},
        {"key": "vat_input", "tax": "VAT on purchases (input VAT)", "rate": vat,
         "base": "FCI + purchased running costs",
         "treatment": "recoverable: no effect on the break-even" if tax["input_vat_recoverable"]
         else "NOT recoverable: added to the FCI and the running costs (raises the break-even)",
         "usd_yr": vat_nr_yr, "usd_once": parts["capex_vat_usd"],
         "src": S("taxes.vat_rate") + " | purchase classification: " + str(tm.get("classification_src", "")),
         "status": "flagged" if not tax["input_vat_recoverable"] else a["_meta"]["taxes.vat_rate"]["status"]},
        {"key": "customs_duty", "tax": "Customs duty on imported equipment",
         "rate": 0.0 if (parts.get("duty_exempt") or not tax["customs_duty"]) else a["taxes.customs_duty_rate"],
         "base": "delivered-equipment cost (%.0f%% of FCI, Peters Table 6-9), all imported" % (parts["delivered_equipment_frac"] * 100),
         "treatment": ("EXEMPT under %s: %s of duty assessed at %.0f%% is not charged (counted once: either charged or exempt)"
                       % (parts.get("regime"), format(parts.get("duty_assessed_usd", 0), ",.0f"), a["taxes.customs_duty_rate"] * 100)
                       if parts.get("duty_exempt") else
                       "capitalised with the FCI and depreciated (CHPE5412ch6 slide 14: duties are part of the purchased-equipment cost)"
                       if tax["customs_duty"] else "switched off"),
         "usd_once": parts["duty_usd"], "usd_assessed": parts.get("duty_assessed_usd", parts["duty_usd"]),
         "src": S("taxes.customs_duty_rate"), "status": a["_meta"]["taxes.customs_duty_rate"]["status"]},
        {"key": "cit_holiday", "tax": "Income-tax holiday (zone / estate incentive)",
         "rate": None, "base": "operation years 1-%d" % extras.get("cit_holiday_yr", 0) if extras.get("cit_holiday_yr") else "none",
         "treatment": ("CIT = 0 in operation years 1-%d under %s, then %.0f%%; a loss made inside the holiday is not carried "
                       "forward (conservative)" % (extras["cit_holiday_yr"], parts.get("regime"), a["finance.tax_rate"] * 100))
         if extras.get("cit_holiday_yr") else ("no holiday under %s" % parts.get("regime") if parts.get("regime") else
                                               "no location selected: no incentive applied"),
         "usd_yr": None,
         "src": ((a.get("_location") or {}).get("incentives") or {}).get("cit_holiday", {}).get("src", ""),
         "status": ((a.get("_location") or {}).get("incentives") or {}).get("cit_holiday", {}).get("status", "n/a")},
        {"key": "local_taxes", "tax": "Local (property) taxes", "rate": a["economics.local_tax_frac_fci"], "base": "process FCI per year",
         "treatment": "inside the total product cost (fixed charges)",
         "usd_yr": next((i["usd_yr"] for i in tpc["items"] if i["key"] == "local_taxes"), 0.0),
         "src": S("economics.local_tax_frac_fci"), "status": a["_meta"]["economics.local_tax_frac_fci"]["status"]},
    ]
    out = {
        "basis": "full total product cost (labour, overhead, insurance, local taxes, royalties, general expenses, land "
                 "lease) + by-product credits + non-recoverable VAT / duty + site infrastructure; after-tax NPV = 0. "
                 "NOT included: the one-time start-up cost (economics.startup_frac_fci, flagged, reported in the FCI "
                 "breakdown only)",
        "breakeven_price": be, "breakeven_rate": be_rate, "breakeven_rate_value": rate,
        "breakeven_price_wacc": be_wacc,
        "breakeven_price_engine": be_engine,
        "accounting_breakeven_price": acct, "accounting_breakeven_raw": acct_raw,
        "accounting_breakeven_basis": "total product cost per tonne in a depreciation year (straight line), incl. "
                                      "non-recoverable VAT/duty, minus by-product credits; no tax, no time value",
        "depreciation_basis": "straight line over %d years (the MACRS switch in section 03 changes only the depreciation "
                              "comparison and the year-by-year table, not the break-even)" % dep_n,
        "waterfall": breakeven_waterfall(eco, a, extras, be_rate),
        "warnings": warnings,
        "margin": margin, "margin_definition": "markup on cost: P = BE x (1 + m)",
        "price": price, "price_excl_vat": price, "price_incl_vat": price * (1 + out_vat_rate),
        "output_vat_rate": out_vat_rate, "sales": tax["sales"],
        "byproduct_credit_usd_yr": extras["credit_usd_yr"],
        "byproduct_credit_usd_per_t": extras["credit_usd_yr"] / P_t if P_t else None,
        "tpc_added_usd_yr": parts["tpc_added_usd_yr"],
        "taxes": taxes, "tax_options": dict(tax),
        "tax_method": {k: tm.get(k) for k in ("id", "status", "banner", "cit", "output_vat", "input_vat", "customs_duty", "local_taxes")},
        "market": None, "verdict": None,
    }
    if market and market.get("v") is not None:
        mv = float(market["v"])
        code = "competitive" if be <= mv else "above_market"
        out["market"] = dict(market)
        out["verdict"] = {"code": code, "market_price": mv, "gap_usd_per_t": mv - be,
                          "margin_at_market": mv / be - 1 if be > 0 else None,
                          "price_vs_market": price - mv,
                          "label": ("Competitive: break-even below the market price" if code == "competitive"
                                    else "Not competitive: break-even above the market price"),
                          "reason": (f"Break-even {be:,.0f} vs market {mv:,.0f} USD/t: "
                                     + (f"{mv - be:,.0f} USD/t of room, i.e. up to {(mv / be - 1) * 100:,.0f}% margin at market."
                                        if code == "competitive" else
                                        f"the plant needs {be - mv:,.0f} USD/t more than the market pays even at zero margin."))}
    else:
        out["verdict"] = {"code": "no_market", "market_price": None, "label": "No sourced market price to compare with",
                          "reason": "No published market price is on file for this product; the break-even is shown on its own."}
    return out


def profitability(eco, a, process_id, price=None, extras=None, price_meta=None):
    """The DCF block of the results dict. extras (v0.8) = full-basis add-ons; None = v0.7 engine basis."""
    if price_meta is not None and price is not None:
        p, meta = float(price), dict(price_meta)
    else:
        p, meta = _price_option(a, process_id, price)
    marr = a.get("finance.marr")
    ex = extras or {}
    credit = float(ex.get("credit_usd_yr", 0.0))
    out = {"price": None, "price_option": meta, "unit": None,
           "basis": "full" if extras else "engine",
           "breakeven_price": breakeven_price(eco, a, None, extras) if eco["product_t"] > 0 else None,
           "breakeven_price_engine": breakeven_price(eco, a) if (extras and eco["product_t"] > 0) else None,
           # MARR (Peters ch.8): the hurdle for the investment decision, separate from the WACC that
           # sets the levelised cost. Accept if IRR >= MARR (equivalently NPV at MARR >= 0).
           "marr": marr,
           "marr_rule": "accept if IRR >= MARR (equivalently NPV at MARR >= 0); Peters ch.8, printed p.328",
           "npv_marr_usd": None, "marr_decision": None,
           "breakeven_price_marr": breakeven_price(eco, a, marr, extras) if (marr is not None and eco["product_t"] > 0) else None,
           "assumptions": {k: a[k] for k in ("plant.wacc", "plant.life_yr", "finance.tax_rate",
                                             "finance.construction_yr", "finance.first_year_capacity_frac",
                                             "finance.working_capital_frac", "finance.depreciation_yr",
                                             "finance.salvage_frac", "finance.marr") if k in a}}
    if p is None or eco["product_t"] <= 0:
        return out
    rows, cfs, x = cash_flows(eco, a, p, extra_revenue_usd_yr=credit, extras=extras)
    r = a["plant.wacc"]
    cum, dcum, s, ds = [], [], 0.0, 0.0
    for t, cf in enumerate(cfs):
        s += cf
        ds += cf / (1 + r) ** t
        cum.append(s)
        dcum.append(ds)
    for row, c, dc in zip(rows, cum, dcum):
        row["cumulative"], row["discounted_cumulative"] = c, dc
    ops = [row for row in rows if row["phase"] == "operation"]
    net_profit = [(row["revenue"] - row["opex"] - row["depreciation"]) - row["tax"] for row in ops]
    tci = x["fci"] + x["wc"]
    # break-even operating rate (course ch.6 slide 7/54): fixed annual charges / margin per unit
    # fixed charges = capital recovery (CRF) + fixed O&M + annualised replacements; variable = water + grid
    f_crf = engine.crf(r, a["plant.life_yr"])
    repl_ann = sum(rp["usd"] / (1 + r) ** rp["year"] for rp in eco["replacements"]) * f_crf
    om_mult = float(ex.get("opex_mult", 1.0))
    fixed_charges = x["fci"] * f_crf + (x["fixed"] + repl_ann) * om_mult + float(ex.get("extra_fixed_usd_yr", 0.0))
    var_per_t = x["var"] * om_mult / eco["product_t"]
    margin = p + credit / eco["product_t"] - var_per_t
    bep_t = fixed_charges / margin if margin > 0 else None
    irr = _irr(cfs)
    if marr is not None:
        npv_m = _npv(cfs, marr)
        out["npv_marr_usd"] = npv_m
        # IRR None = no sign change (no IRR); fall back to the NPV form of the same rule
        out["marr_decision"] = ("accept" if irr >= marr else "reject") if irr is not None else (
            "accept" if npv_m >= 0 else "reject")
    out.update({
        "price": p,
        "npv_usd": dcum[-1],
        "irr": irr,
        "payback_yr": _payback(cum, x["C"]),
        "discounted_payback_yr": _payback(dcum, x["C"]),
        "roi": (sum(net_profit) / len(net_profit)) / tci if tci > 0 else None,
        "tci_usd": tci, "fci_usd": x["fci"], "working_capital_usd": x["wc"],
        "annual_revenue_usd": p * eco["product_t"],
        "byproduct_credit_usd_yr": credit,
        "breakeven_output_t_yr": bep_t,
        "breakeven_operating_rate": bep_t / eco["product_t"] if bep_t is not None else None,
        "cash_flows": rows,
    })
    if extras and extras.get("financing") is not False and "financing.debt_frac" in a:
        out["financing"] = financing(rows, a, extras, extras.get("financing"))
    return out


# ------------------------------------------------------------------ OPEX and CAPEX views
def opex_view(eco):
    """Annual cash operating cost by item (no capital charge) + the capital charge, both USD/yr."""
    life_repl = {}
    for r in eco["replacements"]:
        life_repl[r["item"]] = life_repl.get(r["item"], 0.0) + r["usd"]
    items = {f"{k} O&M": v for k, v in eco["fixed_om_usd"].items()}
    items.update(eco["variable_usd"])
    cc = eco["capital_charge_usd"]
    annual_total = eco["annual_total_usd"]
    opex_total = sum(items.values())
    return {"items_usd_yr": items, "fixed_usd_yr": sum(eco["fixed_om_usd"].values()),
            "variable_usd_yr": sum(eco["variable_usd"].values()), "total_usd_yr": opex_total,
            "replacements": eco["replacements"], "replacements_total_usd": life_repl,
            "capital_charge_usd_yr": sum(cc.values()),
            "replacements_annualised_usd_yr": annual_total - opex_total - sum(cc.values()),
            "per_unit": {"opex": opex_total / eco["product_t"], "capital": sum(cc.values()) / eco["product_t"]}
            if eco["product_t"] > 0 else None}


def capex_estimate(eco, a):
    ec = a.get("_estimate_class") or {}
    tot = eco["capex_total_usd"]
    if not ec:
        return None
    lo, hi = ec["low_pct"], ec["high_pct"]
    return {"class": ec["class"], "label": ec["label"], "methodology": ec.get("methodology"),
            "definition": ec.get("definition_pct"), "low_pct": lo, "high_pct": hi,
            "point_usd": tot,
            "range_best_usd": [tot * (1 + lo[0] / 100), tot * (1 + hi[0] / 100)],
            "range_worst_usd": [tot * (1 + lo[1] / 100), tot * (1 + hi[1] / 100)],
            "src": ec.get("src"), "next_class": ec.get("next_class")}


# ------------------------------------------------------------------ Monte Carlo
def _ranges(a, keys_in_process):
    out = []
    for k, spec in (a.get("_uncertainty") or {}).items():
        if k.startswith("_") or k not in keys_in_process:
            continue
        base = a[k]
        lo = spec["low"] if "low" in spec else base * spec["low_frac"]
        hi = spec["high"] if "high" in spec else base * spec["high_frac"]
        lo, hi = min(lo, base), max(hi, base)        # mode must sit inside [lo, hi] even after an override
        flagged = str(spec.get("src", "")).upper().startswith(("FLAG", "TODO"))
        out.append({"key": k, "low": lo, "mode": base, "high": hi, "src": spec.get("src", ""), "flagged": flagged})
    return out


def monte_carlo(sim, pv_mw, wind_mw, el_mw, a, process, price=None, n=500, seed=42, band=None, extras=None, utilise=None):
    """Triangular sampling of cost/finance inputs; dispatch (physics) held at the base design."""
    used = set()
    for grp in ("pv.", "wind.", "electrolyser.", "plant.", "water.", "grid."):
        used |= {k for k in a if k.startswith(grp)}
    if process["synthesis"]:
        used |= {k for k in a if k.startswith(("synthesis.", "storage.", "battery."))}
    rng_specs = _ranges(a, used)
    p, meta = _price_option(a, process["id"], price)
    rng = np.random.default_rng(int(seed))
    samples = {r["key"]: rng.triangular(r["low"], r["mode"], r["high"], size=int(n)) if r["high"] > r["low"]
               else np.full(int(n), r["mode"]) for r in rng_specs}
    lcox, npv, capex = [], [], []
    for i in range(int(n)):
        b = dict(a)
        for k, arr in samples.items():
            b[k] = float(arr[i])
        eco = engine.economics(sim, pv_mw, wind_mw, el_mw, b, process)
        if utilise is not None:
            eco = utilise(eco, b)        # v0.9: same capacity utilisation as the deterministic run
        lcox.append(eco["lcox"])
        capex.append(eco["capex_total_usd"])
        if p is not None:
            npv.append(npv_at(eco, b, p, extras=extras))   # v0.8: full-basis add-ons held at the base design
    lc = np.array(lcox)
    q = lambda arr: {"p10": float(np.percentile(arr, 10)), "p50": float(np.percentile(arr, 50)),
                     "p90": float(np.percentile(arr, 90)), "mean": float(arr.mean()),
                     "min": float(arr.min()), "max": float(arr.max())}
    hist_counts, hist_edges = np.histogram(lc, bins=20)
    out = {"n": int(n), "seed": int(seed), "method": "triangular(low, current value, high); hourly dispatch held at the base design",
           "inputs": rng_specs, "flagged_ranges": [r["key"] for r in rng_specs if r["flagged"]],
           "lcox": q(lc), "capex_usd": q(np.array(capex)),
           "histogram": {"counts": hist_counts.tolist(), "edges": hist_edges.tolist()},
           "price": p, "price_option": meta, "npv_usd": None, "p_npv_positive": None, "p_in_band": None}
    if band:
        out["p_in_band"] = float(((lc >= band["low"]) & (lc <= band["high"])).mean())
    if npv:
        nv = np.array(npv)
        out["npv_usd"] = q(nv)
        out["p_npv_positive"] = float((nv > 0).mean())
    return out


# ------------------------------------------------------------------ HSE / environment screen
def environment(eco, sim, a, process, production):
    hse = a.get("_hse") or {}
    water_m3 = eco["h2_t"] * 1000 * a["water.l_per_kg_h2"] / 1000
    grid_t = sim["grid_mwh"] * a["grid.co2_kg_per_mwh"] / 1000
    out = {"water_m3_yr": water_m3,
           "water_m3_per_t_product": water_m3 / eco["product_t"] if eco["product_t"] else None,
           "water_src": a["_meta"]["water.l_per_kg_h2"]["src"],
           "grid_co2_t_yr": grid_t,
           "grey_reference_tco2_per_t": None, "co2_avoided_t_yr": None, "items": []}
    items = []
    if process["synthesis"]:
        g = (hse.get("grey_nh3_tco2_per_t") or {})
        if g:
            out["grey_reference_tco2_per_t"] = g["v"]
            out["grey_reference_src"] = g.get("src")
            out["co2_avoided_t_yr"] = eco["product_t"] * g["v"] - grid_t
        sev = hse.get("seveso_t") or {}
        buf = sim["buffer_t"]
        if sev.get("H2"):
            lo, hi = sev["H2"]
            tier = "upper tier" if buf >= hi else ("lower tier" if buf >= lo else "below threshold")
            items.append({"item": "H2 buffer inventory", "value_t": buf, "thresholds_t": [lo, hi], "status": tier,
                          "note": f"Seveso III: hydrogen {lo} t lower / {hi} t upper tier; the buffer alone is {tier}.",
                          "src": sev.get("src")})
        if sev.get("NH3"):
            lo, hi = sev["NH3"]
            day = eco["product_t"] / 365.0
            items.append({"item": "NH3 product storage (not sized by the model)", "value_t": day,
                          "thresholds_t": [lo, hi], "status": "upper tier" if day >= hi else ("lower tier" if day >= lo else "below threshold"),
                          "note": f"One day of output is {day:,.0f} t against the {hi} t upper-tier threshold: any realistic NH3 tank farm makes this an upper-tier (major-hazard) site.",
                          "src": sev.get("src")})
        nh3 = hse.get("nh3")
        if nh3:
            items.append({"item": "NH3 toxicity and flammability", "value_t": None, "thresholds_t": None, "status": "hazard",
                          "note": f"IDLH {nh3['idlh_ppm']} ppm, OSHA PEL {nh3['osha_pel_ppm']} ppm, NIOSH REL {nh3['niosh_rel_ppm']} ppm; flammable {nh3['lel_pct']}-{nh3['uel_pct']}% in air. Toxic release, not fire, is the governing scenario for layout and siting.",
                          "src": nh3.get("src")})
    out["items"] = items
    return out


# ------------------------------------------------------------------ v0.9 project financing (gap 3)
REPAYMENT = ("annuity", "equal_principal")


def _tax_series(taxable, rate, lcf, hol):
    """Income tax per operation year from the taxable income list, with the SAME rules as cash_flows (tax holiday
    first, then loss carry-forward of lcf years, oldest first). Kept identical on purpose: test_v09_financing checks
    that zero debt reproduces the project tax line exactly."""
    out, losses = [], []
    for k, tx_base in enumerate(taxable, start=1):
        if k <= hol:
            out.append(0.0)
            continue
        if lcf > 0:
            losses = [l for l in losses if k - l[0] <= lcf and l[1] > 0]
            if tx_base < 0:
                losses.append([k, -tx_base])
                base = 0.0
            else:
                base = tx_base
                for l in losses:
                    use = min(base, l[1])
                    l[1] -= use
                    base -= use
                    if base <= 0:
                        break
            out.append(max(0.0, base) * rate)
        else:
            out.append(max(0.0, tx_base) * rate)
    return out


def kd_real(a):
    return (1.0 + a["financing.kd_nominal"]) / (1.0 + a["financing.inflation"]) - 1.0


def wacc_parts(a, ke=None):
    """WACC identity (after tax, real): WACC = E/V x ke + D/V x kd x (1 - t). With ke None the cost of equity is the
    one IMPLIED by the WACC on file (plant.wacc), so the project and equity views stay consistent."""
    D = float(a["financing.debt_frac"])
    E = 1.0 - D
    kd = kd_real(a)
    t = float(a["finance.tax_rate"])
    w = float(a["plant.wacc"])
    if ke is None:
        ke_v = (w - D * kd * (1 - t)) / E if E > 0 else None
        mode = "implied"
    else:
        ke_v = float(ke)
        w = E * ke_v + D * kd * (1 - t)
        mode = "from_components"
    return {"mode": mode, "debt_frac": D, "equity_frac": E, "kd_nominal": a["financing.kd_nominal"],
            "inflation": a["financing.inflation"], "kd_real": kd, "tax_rate": t, "ke": ke_v, "wacc": w,
            "check": E * (ke_v or 0) + D * kd * (1 - t),
            "warning": ("Implied cost of equity (%.1f%%) is below the cost of debt (%.1f%%): the WACC on file is too low "
                        "for this debt share." % ((ke_v or 0) * 100, kd * 100)) if ke_v is not None and ke_v < kd else None}


def financing(rows, a, extras, cfg=None):
    """Debt + equity view of the project cash flows (rows = cash_flows() rows on the full basis).

    Loan = debt_frac x (FCI + WC), drawn in step with the spending (construction years, then WC at start-up);
    interest during construction is capitalised into the loan (no cash interest before start-up); after `grace_yr`
    interest-only years the balance is repaid over `tenor_yr` years (annuity or equal principal). Rates are REAL
    (the model is in constant dollars): kd_real = (1 + kd_nominal) / (1 + inflation) - 1.
    Interest is tax-deductible (PwC Oman: bank interest deductible); the tax is recomputed with interest under the
    same holiday and loss rules, and the interest tax shield = unlevered tax - levered tax, year by year (so a shield
    lost inside a tax holiday is not counted).
    Equity cash flow = project cash flow + draw - interest paid - principal + tax shield.
    The project (unlevered) NPV at the WACC stays the decision metric; the equity NPV is at the cost of equity."""
    cfg = dict(cfg or {})
    rep = cfg.get("repayment", "annuity")
    if rep not in REPAYMENT:
        raise ValueError("financing.repayment must be annuity or equal_principal")
    parts = wacc_parts(a, cfg.get("ke"))
    D = parts["debt_frac"]
    kd = parts["kd_real"]
    n = max(1, int(round(a["financing.tenor_yr"])))
    g = max(0, int(round(a["financing.grace_yr"])))
    ex = extras or {}
    lcf = int(ex.get("loss_cf_years", 0) or 0)
    hol = int(ex.get("cit_holiday_yr", 0) or 0)
    t = float(a["finance.tax_rate"])
    ops = [r for r in rows if r["phase"] == "operation"]
    taxable0 = [r["revenue"] - r["opex"] - r["depreciation"] for r in ops]
    tax_u = _tax_series(taxable0, t, lcf, hol)

    sched, bal, k_op = [], 0.0, 0
    balloon = False
    first_op = next(i for i, r in enumerate(rows) if r["phase"] == "operation")
    pay = None
    interest_ops = []
    for i, r in enumerate(rows):
        draw = D * (r.get("capex", 0.0) + max(0.0, r.get("wc", 0.0)) if r["phase"] != "operation" else 0.0)
        opening = bal
        if r["phase"] != "operation":
            # interest during construction / start-up is capitalised: added to the balance, not paid
            idc = opening * kd
            bal = opening + idc + draw
            sched.append({"year": r["year"], "phase": r["phase"], "opening": opening, "draw": draw, "interest": idc,
                          "interest_paid": 0.0, "interest_capitalised": idc, "principal": 0.0, "closing": bal})
            continue
        k_op += 1
        interest = opening * kd
        if k_op <= g:
            principal = 0.0
        elif k_op <= g + n:
            left = g + n - k_op + 1
            if rep == "equal_principal":
                if pay is None:
                    pay = opening / n
                principal = min(opening, pay)
            else:
                if pay is None:
                    pay = opening * kd / (1 - (1 + kd) ** -n) if kd > 0 else opening / n
                principal = min(opening, pay - interest) if left > 1 else opening
        else:
            principal = 0.0
        if k_op == len([x for x in rows if x["phase"] == "operation"]) and opening - principal > 1e-6:
            principal = opening          # loan outlives the plant: the balance is repaid in the last year (balloon)
            balloon = True
        bal = opening - principal
        interest_ops.append(interest)
        sched.append({"year": r["year"], "phase": "operation", "opening": opening, "draw": 0.0, "interest": interest,
                      "interest_paid": interest, "interest_capitalised": 0.0, "principal": principal, "closing": bal})
    taxable1 = [x - ip for x, ip in zip(taxable0, interest_ops)]
    tax_l = _tax_series(taxable1, t, lcf, hol)
    shield = [u - l for u, l in zip(tax_u, tax_l)]
    eq, cfads_l = [], []
    j = 0
    for r, s in zip(rows, sched):
        if r["phase"] == "operation":
            s["tax_unlevered"], s["tax_levered"], s["tax_shield"] = tax_u[j], tax_l[j], shield[j]
            cfads = r["revenue"] - r["opex"] - tax_l[j]
            ds = s["interest_paid"] + s["principal"]
            s["cfads"], s["debt_service"] = cfads, ds
            s["dscr"] = cfads / ds if ds > 1e-9 else None
            j += 1
        e = r["cash_flow"] + s["draw"] - s["interest_paid"] - s["principal"] + s.get("tax_shield", 0.0)
        s["project_cf"] = r["cash_flow"]
        s["equity_cf"] = e
        eq.append(e)
    ke = parts["ke"]
    pcf = [r["cash_flow"] for r in rows]
    dscr = [s["dscr"] for s in sched if s.get("dscr") is not None]
    cum, c = [], 0.0
    for e in eq:
        c += e
        cum.append(c)
    return {
        "method": "Loan = debt share x (FCI + working capital), drawn with the spending; interest during construction "
                  "capitalised; %s repayment over %d yr after %d grace yr; real rates; interest deductible, tax recomputed "
                  "with the same holiday and loss rules; equity CF = project CF + draw - interest - principal + tax shield."
                  % (rep.replace("_", " "), n, g),
        "repayment": rep, "tenor_yr": n, "grace_yr": g, **parts,
        "loan_usd": sum(s["draw"] for s in sched), "idc_usd": sum(s["interest_capitalised"] for s in sched),
        "total_interest_usd": sum(s["interest"] for s in sched),
        "tax_shield_usd": sum(shield), "tax_shield_pv_usd": sum(s.get("tax_shield", 0.0) / (1 + a["plant.wacc"]) ** s["year"] for s in sched),
        "min_dscr": min(dscr) if dscr else None, "avg_dscr": sum(dscr) / len(dscr) if dscr else None,
        "equity_invested_usd": sum(-e for e, r in zip(eq, rows) if r["phase"] != "operation"),
        "equity_npv_usd": _npv(eq, ke) if ke is not None and ke > -0.99 else None,
        "equity_irr": _irr(eq),
        "equity_payback_yr": _payback(cum, next(i for i, r in enumerate(rows) if r["phase"] == "start-up")),
        "project_npv_usd": _npv(pcf, a["plant.wacc"]), "project_irr": _irr(pcf),
        "schedule": sched,
        "warnings": ([("Grace + tenor (%d yr) is longer than the %d operating years: the remaining balance is repaid in the "
                       "last year (balloon)." % (g + n, len(ops)))] if balloon else [])
                    + ([("Lowest DSCR %.2f is below 1: in that year the plant's cash does not cover the debt service (year 1 "
                         "runs at the ramp-up output); lenders would need a debt-service reserve or a longer grace."
                         % min(dscr))] if dscr and min(dscr) < 1 else []),
        "src": {k: a["_meta"][k]["src"] for k in ("financing.debt_frac", "financing.kd_nominal", "financing.inflation",
                                                  "financing.tenor_yr", "financing.grace_yr")},
        "flagged": [k for k in ("financing.debt_frac", "financing.kd_nominal", "financing.inflation", "financing.tenor_yr",
                                "financing.grace_yr") if a["_meta"][k]["status"] == "flagged"],
    }
