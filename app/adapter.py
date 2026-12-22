# -*- coding: utf-8 -*-
"""Thin adapter between the web app and the feasibility engine.

Built against ENGINE.md (v0.2 contract): it calls ONLY the public `feasibility` module
(list_processes / list_sites / assumptions / evaluate), never engine.py internals.

Nothing here invents a number. Every figure returned is read from a feasibility.evaluate()
result. The one thing the adapter adds is plant SCALE: the engine optimises a 1 GW-electrolyser
reference plant, and the adapter then asks the engine to evaluate the same design scaled to the
user's target capacity (a second engine run, so the capacity-scale numbers are engine numbers,
not a multiplication done here).

The public functions -- meta(), evaluate(config), compare_sites(config), scenario() -- are the
contract the UI (server.py) and the AI layer (ai.py) depend on.
"""
import copy
import glob
import hashlib
import json
import os
import re
import sys
import threading

APP_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(APP_DIR)
if PROJECT_DIR not in sys.path:
    sys.path.insert(0, PROJECT_DIR)

import feasibility as F  # noqa: E402  (public engine API, ENGINE.md)

REF_EL_MW = 1000.0
# v0.8: the product library lives in products.json (Power-to-X presets, factored presets, custom). Default capacity
# for green ammonia = the FYP capacity decision (600 t/d x 365 x load factor 0.80 = 175,200 t/yr).
PRODUCTS = F.list_products()
DEFAULT_CAPACITY = {k: p["default_capacity"] for k, p in PRODUCTS.items()}  # t product / yr
CAPACITY_PRESETS = {k: p.get("capacity_presets", []) for k, p in PRODUCTS.items()}
HIDDEN_PROCESSES = set()       # v0.8: every product is offered (green hydrogen un-hidden)
DEFAULT_MARGIN = 0.20          # markup on cost, P = BE x (1 + m)
MAX_MARGIN = 2.0
FACTORED_KEY_INPUTS = ["plant.wacc", "factored.capex_mult", "factored.maintenance_frac", "finance.tax_rate"]


def is_factored(pid):
    return (PRODUCTS.get(pid) or {}).get("engine") == "factored"
NIGHT_MODES = [
    {"id": "battery", "label": "Battery", "hint": "battery sized to keep the synthesis loop powered overnight"},
    {"id": "grid", "label": "Grid", "hint": "grid power at night, priced and carbon-counted"},
    {"id": "ideal", "label": "Ideal", "hint": "loop power assumed buffered at zero cost (optimistic, v0.1 behaviour)"},
]

LABELS = {
    "plant.wacc": "WACC", "plant.life_yr": "Plant life", "plant.hub_height_m": "Hub height",
    "plant.wind_shear_alpha": "Wind shear exponent",
    "pv.capex_usd_per_kw": "PV capex", "pv.opex_usd_per_kw_yr": "PV O&M", "pv.tracking": "Single-axis tracking",
    "pv.tracker_max_deg": "Tracker max angle", "pv.albedo": "Ground albedo", "pv.noct_c": "Module NOCT",
    "pv.temp_coeff_per_c": "Power temp. coefficient", "pv.system_losses": "PV system losses", "pv.inverter_eff": "Inverter efficiency",
    "wind.capex_usd_per_kw": "Wind capex", "wind.opex_usd_per_kw_yr": "Wind O&M", "wind.losses": "Wind losses",
    "wind.cut_in_ms": "Cut-in speed", "wind.rated_ms": "Rated speed", "wind.cut_out_ms": "Cut-out speed",
    "electrolyser.capex_usd_per_kw": "Electrolyser capex", "electrolyser.opex_frac": "Electrolyser O&M",
    "electrolyser.kwh_per_kg_h2": "Electrolyser energy use", "electrolyser.min_load_frac": "Electrolyser min load",
    "electrolyser.stack_life_h": "Stack life", "electrolyser.stack_replacement_frac": "Stack replacement cost",
    "synthesis.capex_usd_per_tpa": "Synthesis capex", "synthesis.opex_frac": "Synthesis O&M",
    "synthesis.kwh_per_t_nh3": "Synthesis power", "synthesis.min_load_frac": "Loop minimum load",
    "synthesis.h2_t_per_t_nh3": "H2 per t NH3",
    "storage.h2_buffer_usd_per_kg": "H2 buffer cost", "storage.h2_buffer_opex_frac": "H2 buffer O&M",
    "battery.capex_usd_per_kwh": "Battery capex", "battery.opex_frac": "Battery O&M", "battery.rte": "Battery round-trip eff.",
    "battery.life_yr": "Battery life", "grid.price_usd_per_mwh": "Grid power price", "grid.co2_kg_per_mwh": "Grid carbon intensity",
    "water.l_per_kg_h2": "Water use", "water.usd_per_m3": "Water cost",
    "finance.tax_rate": "Corporate tax rate", "finance.construction_yr": "Construction time",
    "finance.first_year_capacity_frac": "First-year output", "finance.working_capital_frac": "Working capital (of TCI)",
    "finance.depreciation_yr": "Depreciation period", "finance.salvage_frac": "Salvage value (of FCI)",
    "finance.marr": "MARR",
    "taxes.vat_rate": "VAT rate", "taxes.customs_duty_rate": "Customs duty rate", "taxes.loss_cf_years": "Loss carry-forward period",
    "factored.capex_mult": "Plant build cost multiplier", "factored.maintenance_frac": "Maintenance (of FCI per year)",
    "financing.debt_frac": "Debt share of capital", "financing.kd_nominal": "Loan interest rate (nominal)",
    "financing.inflation": "Inflation (to make the loan rate real)", "financing.tenor_yr": "Loan repayment period",
    "financing.grace_yr": "Grace period after start-up",
    "plant.utilisation": "Capacity utilisation", "factored.feed_price_mult": "Raw-material and utility prices (x)",
}
KEY_INPUTS = {
    "green_ammonia": ["electrolyser.capex_usd_per_kw", "pv.capex_usd_per_kw", "wind.capex_usd_per_kw",
                      "plant.wacc", "electrolyser.kwh_per_kg_h2", "synthesis.capex_usd_per_tpa"],
    "green_hydrogen": ["electrolyser.capex_usd_per_kw", "pv.capex_usd_per_kw", "wind.capex_usd_per_kw",
                       "plant.wacc", "electrolyser.kwh_per_kg_h2"],
}
LOCKED = {"synthesis.h2_t_per_t_nh3", "pv.tracking"}
# Sanity bounds for overrides: out of range is REJECTED (not clamped) so a typo can't produce a
# plausible-looking answer. Unlisted keys only need to be >= 0 (temp coefficient may be negative).
BOUNDS = {
    "plant.wacc": (0.0, 0.30), "plant.life_yr": (5, 50), "electrolyser.kwh_per_kg_h2": (39.4, 90),
    "electrolyser.min_load_frac": (0.0, 0.9), "synthesis.min_load_frac": (0.0, 0.99), "wind.losses": (0.0, 0.6),
    "pv.system_losses": (0.0, 0.6), "pv.inverter_eff": (0.5, 1.0), "battery.rte": (0.3, 1.0), "pv.albedo": (0.0, 1.0),
    "pv.temp_coeff_per_c": (-0.01, 0.0), "plant.wind_shear_alpha": (0.0, 0.5), "battery.life_yr": (1, 40),
    "finance.tax_rate": (0.0, 0.6), "finance.construction_yr": (0, 6), "finance.first_year_capacity_frac": (0.1, 1.0),
    "finance.working_capital_frac": (0.0, 0.5), "finance.depreciation_yr": (1, 40), "finance.salvage_frac": (0.0, 0.5),
    "finance.marr": (0.0, 0.6),
    "taxes.vat_rate": (0.0, 0.5), "taxes.customs_duty_rate": (0.0, 0.5), "taxes.loss_cf_years": (0, 30),
    "factored.capex_mult": (0.2, 5.0), "factored.maintenance_frac": (0.0, 0.3),
    "financing.debt_frac": (0.0, 0.9), "financing.kd_nominal": (0.0, 0.3), "financing.inflation": (-0.05, 0.3),
    "financing.tenor_yr": (1, 30), "financing.grace_yr": (0, 10),
    "plant.utilisation": (0.05, 1.0), "factored.feed_price_mult": (0.1, 10.0),
}
TAX_KEYS = {"loss_carry_forward": bool, "input_vat_recoverable": bool, "customs_duty": bool, "sales": str}

LIMITATIONS = [
    "One weather year of NASA POWER hourly data (8760 h); change the year to see inter-annual spread.",
    "Some inputs (and the PV / wind Monte Carlo ranges) still have no verified source - they are listed under 'Inputs with no published source yet' and flagged wherever they are used.",
    "The one-time start-up cost (about 9% of FCI, flagged) is reported but not in the cash flows or the break-even.",
    "Constant (real) dollars: no inflation path; the loan rate is converted to real with one year's CPI. No export logistics model (port, shipping) beyond the textbook distribution-and-selling factor.",
    "The selling price is derived (break-even + margin), not a market forecast; the verdict is break-even vs a published market price.",
    "Capex is a capacity-factored AACE Class 5 estimate (accuracy about -30 to -50% / +30 to +50%, Towler): no equipment list, no location factor for Oman.",
    "Location data: Dhofar and Rural-Areas (Duqm, Masirah) electricity tariffs, Dhofar water tariffs, free-zone land rates and electricity connection charges are not published; they are listed and NOT costed. Gas has no published industrial tariff (one 2026 contract price used, flagged). Renewable-field land (Hydrom blocks) is not costed.",
    "Tax holidays: the new SEZ / free-zone law (RD 38/2025) gives 10 years to a new enterprise; the 25-30-year legacy holidays are shown as a regime option only. Losses inside a holiday are not carried forward (conservative).",
    "Monte Carlo varies cost and finance inputs only; the hourly physics is held at the base design.",
    "The optimiser searches PV and wind at 0.1 MW-per-MW steps up to 3x the electrolyser; plant scale is assumed near-linear.",
]

LIMITATIONS_FACTORED = [
    "Factored estimate (AACE Class 5, about -30 to -50% / +30 to +50%): CAPEX from one reference plant by the six-tenths rule (or a typed FCI), no equipment list.",
    "Raw materials and utilities are fixed quantities per tonne of product at fixed prices: no mass or energy balance is solved.",
    "Location data: some tariffs and land rates are not published (listed per site and NOT costed, so such a site can look cheaper than it is); gas has no published industrial tariff (one 2026 contract price used, flagged).",
    "The selling price is derived (break-even + margin), not a market forecast; the verdict is break-even vs a published market price.",
    "No Monte Carlo for factored products; the tornadoes move WACC, CAPEX, maintenance, feed prices, utilisation, tax and the selling price by +/-20%.",
    "No location factor: the reference plant cost (e.g. US Gulf Coast) is not converted to Oman, and dollar years are mixed (CAPEX escalated by CEPCI to 2023; feedstock and market prices are 2024-2026 quotes).",
    "The one-time start-up cost (about 9% of FCI, flagged) is reported but not in the cash flows or the break-even.",
    "Constant (real) dollars; the debt share default comes from an ambiguous press figure (flagged).",
]

_lock = threading.Lock()
_cache = {}


class ConfigError(ValueError):
    pass


# ------------------------------------------------------------------ discovery
def _processes():
    """Every product the app offers, as {id: {id, label, product, unit}} (Power-to-X from processes.py, the rest
    from products.json)."""
    ptx = {p["id"]: p for p in F.list_processes()}
    out = {}
    for pid, p in PRODUCTS.items():
        if p["engine"] == "ptx":
            if pid in ptx:
                out[pid] = ptx[pid]
        else:
            out[pid] = {"id": pid, "label": f"{p['name']} ({p.get('chain', 'factored estimate')})",
                        "product": p.get("formula", pid), "unit": p["unit"]}
    for pid, p in ptx.items():
        out.setdefault(pid, p)
    return out


def _sites():
    """v0.9: every site (Power-to-X sites + location-only sites for factored products)."""
    return F.list_all_sites()


def cached_years():
    """NASA POWER years cached for EVERY site (so a public deploy never needs the network)."""
    per_site = []
    for s in F.list_sites().values():      # Power-to-X sites only: the location-only sites need no weather data
        pat = os.path.join(PROJECT_DIR, "data", "nasa_power", f"{s['lat']:.4f}_{s['lon']:.4f}_*.json")
        per_site.append({int(re.search(r"_(\d{4})\.json$", p).group(1)) for p in glob.glob(pat)})
    years = sorted(set.intersection(*per_site)) if per_site else []
    return years or [F.DEFAULT_YEAR]


def default_year():
    ys = cached_years()
    return F.DEFAULT_YEAR if F.DEFAULT_YEAR in ys else ys[-1]


def label(key):
    if key.startswith("product:"):
        parts = key.split(":")
        if len(parts) == 4:
            return f"{parts[2]} {'quantity per tonne' if parts[3] == 'qty' else 'price'}"
        return {"capex": "CAPEX basis (reference plant cost)", "n_np": "Number of processing steps (labour)",
                "utilities": "Utilities not costed"}.get(parts[-1], parts[-1])
    return LABELS.get(key) or key.split(".", 1)[-1].replace("_", " ").capitalize()


def _param_meta(process):
    """Assumptions that apply to this product: factored products drop every renewables / electrolyser /
    synthesis input; Power-to-X products drop the factored-only inputs."""
    allm = F.assumptions(process)
    if is_factored(process):
        keep = set(F.factored_param_keys(allm))
        return {k: m for k, m in allm.items() if k in keep}
    return {k: m for k, m in allm.items() if not k.startswith("factored.")}


def parameters(process="green_ammonia"):
    out = []
    keys = FACTORED_KEY_INPUTS if is_factored(process) else KEY_INPUTS.get(process, [])
    for key, m in _param_meta(process).items():
        src = str(m.get("src", ""))
        out.append({"key": key, "group": key.split(".")[0], "label": label(key), "value": m["v"],
                    "unit": m.get("unit", ""), "src": src, "year": m.get("year"),
                    "placeholder": m.get("status") == "flagged",
                    "key_input": key in keys, "locked": key in LOCKED})
    return out


def _base_values(process):
    return {k: m["v"] for k, m in _param_meta(process).items()}


def sites_for(process):
    """Candidate sites for a process (engine v0.6 F.sites_for); every site for a factored product (the map then
    does site selection only: a factored estimate has no site-dependent input)."""
    if is_factored(process):
        return list(_sites())
    fn = getattr(F, "sites_for", None)  # Power-to-X: sites with cached weather
    try:
        return list(fn(process)) if fn else list(_sites())
    except ValueError:
        return list(_sites())


def market_options(pid):
    """Sourced market reference prices (read-only) for the BE-vs-market verdict."""
    a = F.engine.load_assumptions()
    mk = (a.get("_market") or {}).get((PRODUCTS.get(pid) or {}).get("market") or "") or {}
    return {"default": mk.get("default"),
            "options": [{"id": k, **o} for k, o in (mk.get("prices") or {}).items()]}


def _proc_entry(p):
    pm = PRODUCTS.get(p["id"]) or {}
    fact = pm.get("engine") == "factored"
    entry = {**p, "chain": pm.get("chain") or (p["label"].split("(", 1)[-1].rstrip(")") if "(" in p["label"] else p["label"]),
             "name": pm.get("name") or p["label"].split(" (")[0], "formula": pm.get("formula", p["product"]),
             "engine": pm.get("engine", "ptx"), "capabilities": pm.get("capabilities", []),
             "cost_label": pm.get("cost_label", "LCOX"), "default_capacity": DEFAULT_CAPACITY.get(p["id"], 1e5),
             "capacity_src": pm.get("capacity_src", ""), "default_sales": pm.get("default_sales", "export"),
             "presets": CAPACITY_PRESETS.get(p["id"], []),
             "key_inputs": FACTORED_KEY_INPUTS if fact else KEY_INPUTS.get(p["id"], []),
             "sites": sites_for(p["id"]), "preview": False, "market": market_options(p["id"])}
    if fact:
        spec = F.factored.spec_for(p["id"])
        entry["definition"] = {k: spec.get(k) for k in ("raw_materials", "utilities", "byproducts", "capex", "n_np", "n_p",
                                                        "n_np_src", "utilities_note", "template_used")}
    return entry


def _locations_meta():
    """v0.9: per-site zone, regimes and every location value with its source (for the location panel)."""
    out = {}
    for name in F.location.site_names():
        try:
            r = F.location.resolve(name, {})
        except Exception:  # pragma: no cover
            continue
        out[name] = {"zone": r["zone"], "power_system": r["power_system"], "default_regime": r["regime_id"],
                     "regimes": r["regime_options"], "items": r["items"], "incentives": r["incentives"],
                     "flagged": r["flagged"], "missing": r["missing"]}
    return out


def meta():
    procs = _processes()
    params = {pid: parameters(pid) for pid in procs}
    a = F.engine.load_assumptions()
    tm = a.get("_tax_method") or {}
    return {
        "engine": f"v{F.VERSION} - NASA POWER hourly, 8760 h (Power-to-X); factored estimate (any chemical)",
        "engine_version": F.VERSION,
        "processes": [_proc_entry(p) for p in procs.values()],
        "preview": {"processes": [], "parameters": {}, "prices": {}},
        "sites_by_process": {pid: sites_for(pid) for pid in procs},
        "depreciation_methods": [{"id": "straight_line", "label": "Straight line"},
                                 {"id": "macrs7", "label": "MACRS 7-year"}],
        "sites": [{"name": n, "lat": s["lat"], "lon": s["lon"], "note": s.get("note", ""),
                   "location_only": n not in F.list_sites()} for n, s in _sites().items()],
        "locations": _locations_meta(),
        "parameters": params,
        "years": cached_years(), "default_year": default_year(),
        "night_modes": NIGHT_MODES,
        "markets": {pid: market_options(pid) for pid in procs},
        "pricing": {"default_margin": DEFAULT_MARGIN, "margin_max": MAX_MARGIN, "slider_max": 0.5,
                    "definition": "markup on cost: P = BE x (1 + m), m >= 0",
                    "breakeven_rates": ["wacc", "marr"]},
        "tax_method": {**{k: tm.get(k) for k in ("id", "status", "banner", "cit", "output_vat", "input_vat", "customs_duty",
                                                "local_taxes", "classification_src")},
                       "defaults": {**(tm.get("defaults") or {}), "customs_duty": True}},   # v0.9 app default (normalise)
        "scenarios": F.list_scenarios(),
        "default_site": F.DEFAULT_SITE if F.DEFAULT_SITE in _sites() else next(iter(_sites())),
        "limitations": LIMITATIONS,
        "limitations_factored": LIMITATIONS_FACTORED,
    }


# ------------------------------------------------------------------ config handling
def normalise(config):
    """Validate a UI config and fill defaults. Returns a clean copy (safe to hash)."""
    c = dict(config or {})
    procs = _processes()
    process = c.get("process") or "green_ammonia"
    if process not in procs:
        raise ConfigError(f"unknown process '{process}'. Available: {', '.join(procs)}")
    sites = _sites()
    site = c.get("site") or F.DEFAULT_SITE
    if site not in sites:
        m = [n for n in sites if str(site).lower() in n.lower()]
        if len(m) != 1:
            raise ConfigError(f"unknown site '{site}'. Sites: {', '.join(sites)}")
        site = m[0]
    try:
        raw_cap = c.get("capacity_tpa")
        if isinstance(raw_cap, bool):
            raise ConfigError("capacity_tpa must be a number")
        cap = float(DEFAULT_CAPACITY.get(process, 1e5) if raw_cap in (None, "") else raw_cap)
        year = int(c.get("year") or default_year())
    except (TypeError, ValueError):
        raise ConfigError("capacity_tpa and year must be numbers")
    if not (1_000 <= cap <= 20_000_000):
        raise ConfigError("capacity must be between 1,000 and 20,000,000 t/yr")
    if year not in cached_years():
        raise ConfigError(f"year {year} not available; cached years: {cached_years()}")
    if not is_factored(process) and site not in F.list_sites():
        raise ConfigError(f"{site} has no cached weather data: it is offered for factored products only")
    night = c.get("night_power") or "battery"
    if isinstance(night, dict):
        night = night.get("mode", "battery")
    if night not in {m["id"] for m in NIGHT_MODES}:
        raise ConfigError("night_power must be battery, grid or ideal")

    # v0.8: no selling-price input. The price is the break-even plus a margin (professor's feedback 2026-11-24).
    if c.get("price") not in ("", None):
        raise ConfigError("price is not an input any more: the selling price = break-even x (1 + margin). "
                          "Send 'margin' (e.g. 0.2 for 20%) instead")
    margin = c.get("margin", DEFAULT_MARGIN)
    if margin in ("", None):
        margin = DEFAULT_MARGIN
    if isinstance(margin, bool):
        raise ConfigError("margin must be a number (0.2 = 20% markup on the break-even price), not true/false")
    try:
        margin = float(margin)
    except (TypeError, ValueError):
        raise ConfigError("margin must be a number (0.2 = 20% markup on the break-even price)")
    if margin != margin or margin < 0:
        raise ConfigError("margin must be 0 or more: a negative margin would price the product below break-even")
    if margin > MAX_MARGIN:
        raise ConfigError(f"margin must be at most {MAX_MARGIN:g} ({MAX_MARGIN * 100:g}%)")
    be_rate = c.get("breakeven_rate") or "wacc"
    if be_rate not in ("wacc", "marr"):
        raise ConfigError("breakeven_rate must be 'wacc' or 'marr'")
    tx_in = c.get("taxes") or {}
    if not isinstance(tx_in, dict):
        raise ConfigError("taxes must be an object")
    taxes = {}
    for k, v in tx_in.items():
        if k not in TAX_KEYS:
            raise ConfigError(f"unknown tax switch '{k}'. Known: {', '.join(TAX_KEYS)}")
        if TAX_KEYS[k] is bool:
            if not isinstance(v, bool):
                raise ConfigError(f"taxes.{k} must be true or false")
        elif v not in ("export", "domestic"):
            raise ConfigError("taxes.sales must be 'export' or 'domestic'")
        taxes[k] = v
    if "customs_duty" not in taxes:
        taxes["customs_duty"] = True        # v0.9: assessed at 5%, then exempted by the site's regime (location)
    loc_in = c.get("location") or {}
    if not isinstance(loc_in, dict):
        raise ConfigError("location must be an object")
    loc = {"apply": True}
    for k, v in loc_in.items():
        if k not in ("apply", "regime", "land_m2", "infra_usd", "holiday"):
            raise ConfigError(f"unknown location field '{k}'. Known: apply, regime, land_m2, infra_usd, holiday")
        if k in ("apply", "holiday"):
            if not isinstance(v, bool):
                raise ConfigError(f"location.{k} must be true or false")
            loc[k] = v
        elif k == "regime":
            if v in (None, ""):
                continue
            info = F.location.site_info(site)
            if not info or v not in info["regimes"]:
                raise ConfigError(f"regime '{v}' is not available at {site}"
                                  + (f". Available: {', '.join(info['regimes'])}" if info else ""))
            loc[k] = v
        else:
            if v in (None, ""):
                continue
            if isinstance(v, bool):
                raise ConfigError(f"location.{k} must be a number")
            try:
                v = float(v)
            except (TypeError, ValueError):
                raise ConfigError(f"location.{k} must be a number")
            hi = 1e8 if k == "land_m2" else 1e11
            if v != v or not (0 <= v <= hi):
                raise ConfigError(f"location.{k} = {v:g} is outside [0, {hi:g}]")
            loc[k] = v
    fin_in = c.get("financing") or {}
    if not isinstance(fin_in, dict):
        raise ConfigError("financing must be an object")
    financing = {}
    for k, v in fin_in.items():
        if k == "repayment":
            if v not in ("annuity", "equal_principal"):
                raise ConfigError("financing.repayment must be annuity or equal_principal")
            financing[k] = v
        elif k == "ke":
            if v in (None, ""):
                continue
            if isinstance(v, bool):
                raise ConfigError("financing.ke must be a number (0.12 = 12%)")
            try:
                v = float(v)
            except (TypeError, ValueError):
                raise ConfigError("financing.ke must be a number (0.12 = 12%)")
            if v != v or not (0.0 <= v <= 0.6):
                raise ConfigError("financing.ke (cost of equity) must be between 0 and 0.6")
            financing[k] = v
        else:
            raise ConfigError(f"unknown financing field '{k}'. Known: repayment, ke (debt share, rate, tenor and grace "
                              "are parameters: financing.debt_frac, financing.kd_nominal, financing.tenor_yr, financing.grace_yr)")
    if "sales" not in taxes:
        taxes["sales"] = (PRODUCTS.get(process) or {}).get("default_sales", "export")
    mkt = c.get("market_ref")
    if mkt not in (None, ""):
        if mkt not in {o["id"] for o in market_options(process)["options"]}:
            raise ConfigError(f"unknown market price option '{mkt}'")
    else:
        mkt = None
    product = None
    if process == "custom":
        if c.get("product") is not None:
            try:
                product = F.factored.validate_custom(c.get("product"))
            except ValueError as e:
                raise ConfigError(str(e))
    elif c.get("product") is not None:
        raise ConfigError("a product definition can only be sent with process 'custom'")

    base = _base_values(process)
    overrides = {}
    for k, v in (c.get("overrides") or {}).items():
        if k not in base:
            raise ConfigError(f"unknown parameter '{k}'")
        if k in LOCKED:
            raise ConfigError(f"'{k}' is fixed (physical constant or design choice)")
        try:
            v = float(v)
        except (TypeError, ValueError):
            raise ConfigError(f"parameter '{k}' must be a number")
        lo, hi = BOUNDS.get(k, (0.0, float("inf")))
        if v != v or not (lo <= v <= hi):
            raise ConfigError(f"{label(k)} = {v:g} is outside the allowed range [{lo:g}, {hi:g}]")
        if abs(v - float(base[k])) > 1e-12:
            overrides[k] = v

    d = c.get("design") or {}
    if d.get("mode") == "fixed":
        try:
            pv_r, w_r = float(d.get("pv_ratio", 0)), float(d.get("wind_ratio", 0))
        except (TypeError, ValueError):
            raise ConfigError("pv_ratio / wind_ratio must be numbers")
        if pv_r < 0 or w_r < 0 or pv_r + w_r <= 0 or pv_r > 5 or w_r > 5:
            raise ConfigError("PV and wind ratios must be 0-5 MW per MW and not both zero")
        design = {"mode": "fixed", "pv_ratio": round(pv_r, 3), "wind_ratio": round(w_r, 3)}
    else:
        design = {"mode": "optimise"}
    eco_in = c.get("economics") or {}
    if not isinstance(eco_in, dict):
        raise ConfigError("economics must be an object")
    dep = eco_in.get("depreciation") or "straight_line"
    if dep not in DEPRECIATION:
        raise ConfigError("economics.depreciation must be straight_line or macrs7")
    eco = {"depreciation": dep, "o2_credit": bool(eco_in.get("o2_credit", False))}
    out = {"process": process, "site": site, "year": year, "capacity_tpa": cap, "night_power": night,
           "overrides": dict(sorted(overrides.items())), "design": design, "economics": eco,
           "margin": margin, "breakeven_rate": be_rate, "taxes": dict(sorted(taxes.items())), "market_ref": mkt,
           "location": dict(sorted(loc.items())), "financing": dict(sorted(financing.items()))}
    if process == "custom":
        out["product"] = product
    return out


DEPRECIATION = ("straight_line", "macrs7")


def _hash(o):
    return hashlib.sha1(json.dumps(o, sort_keys=True).encode()).hexdigest()


def _engine_stamp():
    """Changes whenever the engine code or its inputs change, so the cache never serves stale numbers."""
    # v0.8 fix: watch EVERY engine file (economics, design checks, mechanical design, factored engine, site matrix,
    # NASA loader, simulation import) and the product library, not only the core four.
    names = ("engine.py", "feasibility.py", "finance.py", "processes.py", "economics.py", "design_checks.py",
             "mech_design.py", "factored.py", "site_matrix.py", "nasa_power.py", "gwa.py", "sim_import.py",
             "location.py", "assumptions.json", "sites.json", "products.json", "locations.json")
    return [os.path.getmtime(os.path.join(PROJECT_DIR, n)) if os.path.exists(os.path.join(PROJECT_DIR, n)) else 0
            for n in names]


CACHE_DIR = os.environ.get("FEAS_CACHE_DIR") or os.path.join(PROJECT_DIR, "data", "cache")
_inflight = {}          # key -> threading.Event: one engine run per key even when requests arrive together
CACHE_STATS = {"mem": 0, "disk": 0, "computed": 0, "waited": 0}


def _disk_get(k):
    """v0.9 demo robustness: results survive a server restart (the key already contains the engine stamp, so a
    code or data change can never serve a stale file)."""
    if os.environ.get("FEAS_DISK_CACHE", "1") == "0":
        return None
    path = os.path.join(CACHE_DIR, k + ".json")
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _disk_put(k, r):
    if os.environ.get("FEAS_DISK_CACHE", "1") == "0":
        return
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        tmp = os.path.join(CACHE_DIR, k + ".tmp%d" % threading.get_ident())
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(r, f)
        os.replace(tmp, os.path.join(CACHE_DIR, k + ".json"))
    except (OSError, TypeError, ValueError):
        pass


def _engine(cfg):
    """feasibility.evaluate with a memory + disk result cache and in-flight de-duplication.
    Raises ConfigError on an engine error."""
    k = _hash({"cfg": cfg, "stamp": _engine_stamp()})
    while True:
        with _lock:
            hit = _cache.get(k)
            if hit is not None:
                CACHE_STATS["mem"] += 1
                return hit
            ev = _inflight.get(k)
            if ev is None:
                ev = _inflight[k] = threading.Event()
                owner = True
            else:
                owner = False
        if not owner:
            CACHE_STATS["waited"] += 1
            ev.wait(600)
            continue
        try:
            r = _disk_get(k)
            if r is not None:
                CACHE_STATS["disk"] += 1
            else:
                r = F.evaluate(copy.deepcopy(cfg))
                if not r.get("ok"):
                    raise ConfigError("engine: " + str(r.get("error")))
                CACHE_STATS["computed"] += 1
                _disk_put(k, r)
            with _lock:
                if len(_cache) > 400:
                    _cache.clear()
                _cache[k] = r
            return r
        finally:
            with _lock:
                _inflight.pop(k, None)
            ev.set()


def warm(configs=None, log=None):
    """Precompute the demo path (default plant, site comparison, scenarios) for the main products so the first click
    on demo day is a cache hit. Returns {label: seconds}. Safe to run in a background thread."""
    import time as _t
    out = {}
    jobs = configs or [{}, {"process": "methanol"}]
    for cfg in jobs:
        name = cfg.get("process") or "green_ammonia"
        for what, fn in (("evaluate", evaluate), ("compare", compare_sites), ("scenarios", scenarios)):
            t0 = _t.time()
            try:
                fn(cfg)
            except Exception as e:  # warm-up must never take the server down
                if log:
                    log(f"warm {name} {what} failed: {e}")
            out[f"{name}:{what}"] = round(_t.time() - t0, 2)
            if log:
                log(f"warm {name} {what}: {out[f'{name}:{what}']} s")
    return out


def _engine_cfg(cfg, design, sensitivity):
    out = {"process": cfg["process"], "site": cfg["site"], "year": cfg["year"], "design": design,
           "night_power": {"mode": cfg["night_power"]}, "overrides": cfg["overrides"],
           "sensitivity": {"swing": 0.2} if sensitivity else False,
           "finance": {"price": None, "margin": cfg.get("margin", DEFAULT_MARGIN),
                       "breakeven_rate": cfg.get("breakeven_rate", "wacc"), "taxes": dict(cfg.get("taxes") or {}),
                       "market_ref": cfg.get("market_ref"), "financing": dict(cfg.get("financing") or {}),
                       "fixed_price": cfg.get("fixed_price")},
           "economics": dict(cfg.get("economics") or {"depreciation": "straight_line", "o2_credit": False}),
           "uncertainty": {"n": 500, "seed": 42} if sensitivity else False}
    if cfg.get("location"):
        out["location"] = dict(cfg["location"])
    if cfg["process"] == "custom" and cfg.get("product") is not None:
        out["product"] = cfg["product"]
    if is_factored(cfg["process"]):
        out["uncertainty"] = False
        out["mech_design"] = False
    return out


def _run(cfg, sensitivity=True):
    """Reference design at 1 GW (optimised or fixed ratios), then the same design re-evaluated
    by the engine at the scale that meets the target capacity. Factored products: one run at the capacity."""
    if is_factored(cfg["process"]):
        r = _engine(_engine_cfg(cfg, {"capacity_tpa": cfg["capacity_tpa"]}, sensitivity))
        return r, r
    if cfg["design"]["mode"] == "fixed":
        ref_design = {"el_mw": REF_EL_MW, "pv_mw": cfg["design"]["pv_ratio"] * REF_EL_MW,
                      "wind_mw": cfg["design"]["wind_ratio"] * REF_EL_MW}
    else:
        ref_design = {"el_mw": REF_EL_MW, "pv_mw": None, "wind_mw": None}
    ref = _engine(_engine_cfg(cfg, ref_design, False))
    prod = ref["production"]["product_t_yr"]
    if not prod:
        raise ConfigError("this design produces nothing - add PV or wind")
    # v0.9 audit fix: capacity = DESIGN output; utilisation lowers sales and variable costs, never upsizes the plant
    u = float((cfg.get("overrides") or {}).get("plant.utilisation", 1.0))
    k = cfg["capacity_tpa"] / (prod / u)
    d = ref["design"]
    scaled = {"el_mw": round(d["el_mw"] * k, 6), "pv_mw": round(d["pv_mw"] * k, 6), "wind_mw": round(d["wind_mw"] * k, 6)}
    return ref, _engine(_engine_cfg(cfg, scaled, sensitivity))


# ------------------------------------------------------------------ public API
def verdict_for(lcox, bm, unit):
    """Engine benchmark verdict (pass / below_band / above_band), split into lower/upper half of
    the published band for readability. Literature-relative: no market price is invented."""
    lo, hi = bm["low"], bm["high"]
    pos = (lcox - lo) / (hi - lo) if hi > lo else 0.5
    ev = bm.get("verdict")
    rng = f"{lo:,.0f}-{hi:,.0f} {unit}"
    if ev == "above_band":
        return {"code": "not_feasible", "label": "Not feasible at these assumptions", "band_pos": pos, "engine_verdict": ev,
                "reason": f"Levelised cost is above every published estimate ({rng})."}
    if ev == "below_band":
        return {"code": "check", "label": "Below the published range - check inputs", "band_pos": pos, "engine_verdict": ev,
                "reason": f"Cheaper than every published estimate ({rng}); an input is probably too optimistic."}
    if pos <= 0.5:
        return {"code": "feasible", "label": "Feasible - lower half of the published range", "band_pos": pos, "engine_verdict": ev,
                "reason": f"Inside the published range ({rng}), in its cheaper half."}
    return {"code": "marginal", "label": "Marginal - upper half of the published range", "band_pos": pos, "engine_verdict": ev,
            "reason": f"Inside the published range ({rng}) but in its costlier half."}


def _reference_line(lcox, bm, unit):
    """Factored products (v0.8a): the published production-cost range is context, not a verdict - the one verdict is
    break-even vs market. Neutral code 'reference'."""
    lo, hi = bm["low"], bm["high"]
    pos = (lcox - lo) / (hi - lo) if hi > lo else 0.5
    where = "inside" if lo <= lcox <= hi else ("above" if lcox > hi else "below")
    return {"code": "reference", "label": f"Reference only: published production cost {lo:,.0f}-{hi:,.0f} {unit}",
            "band_pos": pos, "engine_verdict": bm.get("verdict"),
            "reason": f"Your levelised cost {lcox:,.0f} {unit} is {where} the published range. Shown for context only: the "
                      "feasibility verdict for this product is the break-even price against the market price."}


def evaluate(config):
    cfg = normalise(config)
    ref, r = _run(cfg, sensitivity=True)
    lcox, unit = r["lcox"]["value"], r["lcox"]["unit"]
    bm = r.get("benchmark") or {}
    brk = r["breakdown_per_unit"]
    breakdown = sorted(({"item": k, "per_unit": v, "share": v / lcox} for k, v in brk.items() if v and v > 1e-9),
                       key=lambda x: -x["per_unit"])
    d = r["design"]
    fact = is_factored(cfg["process"])
    base = _base_values(cfg["process"])
    site = _sites()[cfg["site"]]
    proc = _processes()[cfg["process"]]
    pm = PRODUCTS.get(cfg["process"]) or {}
    pdef = r.get("product_def") or {}
    name = pdef.get("name") or pm.get("name") or proc["label"].split(" (")[0]
    if fact:
        design = {"mode": "factored", "capacity_tpa": cfg["capacity_tpa"], "pv_mw": 0, "wind_mw": 0, "el_mw": 0,
                  "pv_ratio": 0, "wind_ratio": 0, "battery_mwh": 0, "h2_buffer_t": 0}
    else:
        design = {**d, "mode": cfg["design"]["mode"],
                  "pv_ratio": d["pv_mw"] / d["el_mw"] if d["el_mw"] else 0,
                  "wind_ratio": d["wind_mw"] / d["el_mw"] if d["el_mw"] else 0}
    pr = r.get("pricing") or {}
    return {
        "config": cfg,
        "engine_version": r["engine_version"],
        "engine": "factored" if fact else "ptx",
        "process": {"id": proc["id"], "name": name, "product": r["product"], "unit": unit,
                    "formula": pdef.get("formula") or pm.get("formula") or r["product"],
                    "engine": "factored" if fact else "ptx", "capabilities": pm.get("capabilities", []),
                    "cost_label": pm.get("cost_label", "LCOX"), "chain": pdef.get("chain") or pm.get("chain", "")},
        "site": {"name": cfg["site"], "lat": site["lat"], "lon": site["lon"], "note": site.get("note", "")},
        "lcox": lcox, "unit": unit, "lcoh_usd_per_kg": r.get("lcoh_usd_per_kg"),
        "band": {"low": bm.get("low"), "high": bm.get("high"), "src": bm.get("src", ""), "unit": bm.get("unit", unit)},
        # cost verdict: levelised cost vs the published range (unchanged); the headline verdict since v0.8 is
        # market_verdict = break-even vs the market reference price
        "verdict": (_reference_line(lcox, bm, unit) if fact else verdict_for(lcox, bm, unit)) if bm
        else {"code": "check", "label": "No benchmark band", "reason": "", "band_pos": 0.5},
        "market_verdict": pr.get("verdict"),
        # a flagged CAPEX basis (e.g. the urea placeholder) makes every price figure illustrative only
        "illustrative": any(f.get("key") == "product:capex" for f in (r.get("product_flags") or [])),
        "pricing": pr or None,
        "breakdown": breakdown,
        "design": design,
        "production": r["production"],
        "capex_usd": r["capex_usd"], "capex_total_usd": r["capex_total_usd"],
        "capex_basis": r.get("capex_basis"),
        "product_def": pdef or None, "product_flags": r.get("product_flags") or [],
        "variable_items": r.get("variable_items"),
        "annual_total_usd": sum(r["annual_usd"].values()),
        "tornado": r["sensitivity"],
        "npv_tornado": r.get("npv_tornado"),
        "opex": r["opex"], "capex_estimate": r["capex_estimate"], "profitability": r["profitability"],
        "uncertainty": r["uncertainty"], "environment": r["environment"],
        "economics": r.get("economics"),
        "location": r.get("location"),
        # ASME VIII / B31.3 / API 620-625 mechanical design (engine v0.7+); None on an older engine
        "mech_design": r.get("mech_design"),
        "monthly": r["monthly"],
        "flagged_inputs": r["flagged_inputs"],
        "warnings": r["warnings"],
        "data_source": r["data_source"],
        "night_power": r.get("night_power_mode", cfg["night_power"]) if not fact else None,
        "operating": _operating(r, pm, fact),
        "changed_inputs": [{"key": k, "label": label(k), "base": base[k], "value": v} for k, v in cfg["overrides"].items()],
        "limitations": LIMITATIONS_FACTORED if fact else LIMITATIONS,
    }


def _operating(r, pm, fact):
    """v0.9 project specification: operating hours and capacity utilisation. The design capacity is the annual
    output at the product's basis hours; utilisation (plant.utilisation) scales output and variable costs."""
    a_used = r.get("assumptions_used") or {}
    u = (a_used.get("plant.utilisation") or {}).get("v", 1.0)
    out = {"utilisation": u, "basis_hours": pm.get("basis_hours"), "basis_hours_src": pm.get("basis_hours_src", ""),
           "hours": pm["basis_hours"] * u if pm.get("basis_hours") else None}
    if not fact:
        prod = r.get("production") or {}
        out["electrolyser_full_load_h"] = prod.get("electrolyser_full_load_h")
        out["synth_cf"] = prod.get("synth_cf")
    return out


def compare_sites(config):
    """Same project at every site; each site gets its own optimised (or fixed-ratio) design."""
    cfg = normalise(config)
    rows, bm = [], {}
    names = sites_for(cfg["process"])
    if cfg["site"] not in names:
        names = names + [cfg["site"]]
    if is_factored(cfg["process"]):
        # v0.9: every site is its own run - tariffs, land lease, infrastructure and the zone's tax holiday / customs /
        # VAT treatment move the break-even even when the levelised cost is the same. Ranked by break-even price.
        for name in names:
            c = dict(cfg, site=name, location={k: v for k, v in (cfg.get("location") or {}).items() if k != "regime"})
            _, r = _run(c, sensitivity=False)
            bm = r.get("benchmark") or bm
            rows.append(_site_row(name, r, cfg["site"]))
        rows.sort(key=lambda x: (x["breakeven_price"] is None, x["breakeven_price"] or 0))
        return {"band": {"low": bm.get("low"), "high": bm.get("high"), "unit": bm.get("unit")}, "rows": rows,
                "site_independent": False, "rank_by": "breakeven_price",
                "note": "Same plant at every site; each site's own tariffs, land lease, infrastructure and incentives "
                        "(default regime per site). Ranked by break-even price (after-tax NPV = 0)."}
    for name in names:
        c = dict(cfg, site=name)
        _, r = _run(c, sensitivity=False)
        bm = r.get("benchmark") or bm
        row = _site_row(name, r, cfg["site"])
        row.update({"pv_ratio": r["design"]["pv_mw"] / r["design"]["el_mw"],
                    "wind_ratio": r["design"]["wind_mw"] / r["design"]["el_mw"],
                    "pv_cf": r["production"]["pv_cf"], "wind_cf": r["production"]["wind_cf"],
                    "el_cf": r["production"]["el_cf"]})
        rows.append(row)
    rows.sort(key=lambda x: x["lcox"])
    return {"band": {"low": bm.get("low"), "high": bm.get("high"), "unit": bm.get("unit")}, "rows": rows,
            "site_independent": False}


def _site_row(name, r, selected):
    """One location-comparison row (v0.9): cost, break-even, NPV/IRR at the row's own price, and what the site
    contributed (regime, holiday, land lease, tariffs used)."""
    p = r.get("profitability") or {}
    pr = r.get("pricing") or {}
    loc = r.get("location") or {}
    inc = loc.get("incentives") or {}
    return {"site": name, "lcox": r["lcox"]["value"], "unit": r["lcox"]["unit"],
            "breakeven_price": pr.get("breakeven_price"), "price": p.get("price"),
            "npv_usd": p.get("npv_usd"), "irr": p.get("irr"), "tci_usd": p.get("tci_usd"),
            "regime": loc.get("regime"), "regime_short": loc.get("regime_short"), "cit_holiday_yr": inc.get("cit_holiday_yr"),
            "customs_exempt": inc.get("customs_exempt"), "land_usd_yr": (loc.get("land") or {}).get("usd_yr"),
            "infra_usd": loc.get("infra_usd"),
            "tariffs_used": {k: v.get("usd") for k, v in (loc.get("tariffs") or {}).items()},
            "flagged": loc.get("flagged") or [], "missing": loc.get("missing") or [],
            "pv_ratio": None, "wind_ratio": None, "pv_cf": None, "wind_cf": None, "el_cf": None,
            "verdict": (r.get("benchmark") or {}).get("verdict"), "selected": name == selected}


def _scen_row(sid, label_, src, overrides, r):
    p = r.get("profitability") or {}
    pr = r.get("pricing") or {}
    v = pr.get("verdict") or {}
    return {"id": sid, "label": label_, "src": src, "overrides": overrides,
            "lcox": r["lcox"]["value"], "unit": r["lcox"]["unit"], "capex_total_usd": r["capex_total_usd"],
            "verdict": (r.get("benchmark") or {}).get("verdict"),
            "price": p.get("price"), "price_label": (p.get("price_option") or {}).get("label"),
            "npv_usd": p.get("npv_usd"), "irr": p.get("irr"), "payback_yr": p.get("payback_yr"),
            "breakeven_price": pr.get("breakeven_price", p.get("breakeven_price")),
            "market_price": v.get("market_price"), "market_verdict": v.get("code"),
            "marr": p.get("marr"), "npv_marr_usd": p.get("npv_marr_usd"), "marr_decision": p.get("marr_decision"),
            "at_market": pr.get("at_market"), "roi": p.get("roi"), "discounted_payback_yr": p.get("discounted_payback_yr"),
            "tci_usd": p.get("tci_usd")}


def _factored_scenarios():
    """v0.9 optimistic / realistic / pessimistic sets (assumptions.json scenario_sets.factored, each sourced)."""
    sets = (F.engine.load_assumptions().get("_scenario_sets") or {}).get("factored") or []
    return [(x["id"], x["label"], x["src"], x["overrides"], x["case"]) for x in sets]


def scenarios(config):
    """Named scenarios (assumptions.json) on the user's plant at the target capacity, design held fixed.
    v0.8: the price in each row is that row's own break-even + the margin (a scenario 'price' option, e.g. grey
    ammonia, becomes that row's MARKET reference instead); factored products get the CAPEX +/-30% and WACC rows."""
    cfg = normalise(config)
    if is_factored(cfg["process"]):
        _, base = _run(cfg, sensitivity=False)
        price = (base.get("profitability") or {}).get("price")
        rows = []
        for sid, lab, src, ov, case in _factored_scenarios():
            c = copy.deepcopy(cfg)
            mult = ("factored.capex_mult", "factored.feed_price_mult")
            c["overrides"] = {**c["overrides"], **{k: (c["overrides"].get(k, 1.0) * v if k in mult else v)
                                                    for k, v in ov.items()}}
            c["fixed_price"] = price
            _, r = _run(c, sensitivity=False)
            row = _scen_row(sid, lab, src, ov, r)
            row["case"] = case
            rows.append(row)
        return {"ok": True, "process": cfg["process"], "site": cfg["site"], "rows": rows, "price": price,
                "note": "same plant size in every row; every row is sold at the realistic case's selling price "
                        "(its break-even + your margin), so NPV and IRR rank the scenarios"}
    _, scaled = _run(cfg, sensitivity=False)
    d = scaled["design"]
    s = F.scenarios(_engine_cfg(cfg, {"el_mw": d["el_mw"], "pv_mw": d["pv_mw"], "wind_mw": d["wind_mw"]}, False))
    if not s.get("ok"):
        raise ConfigError("engine: " + str(s.get("error")))
    return s


DESIGN_BOUNDS = {
    # out of range -> rejected, not clamped. Exponent bounds = course ch.6 slide 28 (0.3 < n < 1.2).
    "nameplate_tpd": (1, 20_000), "load_factor": (0.05, 1.0), "ref_cost_usd": (1e5, 1e12), "ref_capacity": (1e-3, 1e6),
    "new_capacity": (1e-3, 1e6), "exponent": (0.3, 1.2), "cepci_ref": (1, 1e5), "cepci_new": (1, 1e5),
    "fixed_opex_frac": (0.0, 0.2), "basis_tpd": (1, 20_000),
}
SIM_KEYS = ("mass_in", "mass_out", "h2", "power_el", "power_loop", "loop_heat")


def _design_inputs(raw):
    out, sim = {}, {}
    for k, v in (raw or {}).items():
        if k == "sim":
            for sk, sv in (v or {}).items():
                if sk not in SIM_KEYS:
                    raise ConfigError(f"unknown simulation value '{sk}'")
                if sv in ("", None):
                    continue
                try:
                    sv = float(sv)
                except (TypeError, ValueError):
                    raise ConfigError(f"simulation value '{sk}' must be a number")
                if sv != sv or not (0 < sv < 1e9):
                    raise ConfigError(f"simulation value '{sk}' must be positive")
                sim[sk] = sv
            continue
        if k not in DESIGN_BOUNDS:
            raise ConfigError(f"unknown design-check input '{k}'")
        if v in ("", None):
            continue
        try:
            v = float(v)
        except (TypeError, ValueError):
            raise ConfigError(f"design-check input '{k}' must be a number")
        lo, hi = DESIGN_BOUNDS[k]
        if v != v or not (lo <= v <= hi):
            raise ConfigError(f"{k} = {v:g} is outside the allowed range [{lo:g}, {hi:g}]")
        out[k] = v
    if sim:
        out["sim"] = sim
    return out


def _site_inputs(raw):
    """Validate user weights / scores for the site-factor matrix (out of range -> rejected)."""
    raw = raw or {}
    if not isinstance(raw, dict):
        raise ConfigError("site_matrix must be an object")
    fids = set(_site_factor_defs())
    weights, scores = {}, {}
    for k, v in (raw.get("weights") or {}).items():
        if k not in fids:
            raise ConfigError(f"unknown site factor '{k}'")
        try:
            v = float(v)
        except (TypeError, ValueError):
            raise ConfigError(f"weight for '{k}' must be a number")
        if v != v or not (0 <= v <= 10):
            raise ConfigError(f"weight for '{k}' must be between 0 and 10")
        weights[k] = v
    sites = _sites()
    for s, row in (raw.get("scores") or {}).items():
        if s not in sites:
            raise ConfigError(f"unknown site '{s}'")
        for k, v in (row or {}).items():
            if k not in fids or k == "lcoa":
                raise ConfigError(f"'{k}' is not a scored site factor")
            try:
                v = float(v)
            except (TypeError, ValueError):
                raise ConfigError(f"score for {s} / {k} must be a number")
            if v != v or not (1 <= v <= 5):
                raise ConfigError(f"score for {s} / {k} must be between 1 and 5")
            scores.setdefault(s, {})[k] = v
    if weights and sum(weights.get(f, 1.0) for f in fids) <= 0:
        raise ConfigError("at least one weight must be above zero")
    return {"weights": weights, "scores": scores}


def _site_factor_defs():
    return [f["id"] for f in (F.site_matrix(None).get("factors") or [])] + ["lcoa"]


def _scored_sites_in(lcox):
    """Sites that have judged factor scores AND a cost in this comparison. A process's own site list (e.g. hydrogen:
    no Masirah) can leave a scored site without a cost, which the matrix cannot rank, so it is left out."""
    base = F.site_matrix(None)
    scored = [r["site"] for r in base.get("rows") or []] if base.get("ok") else []
    names = [s for s in scored if s in lcox]
    return names or None


def site_matrix(body):
    """Qualitative site-factor matrix for the user's plant: the four sites' LCOA from compare_sites (cached
    engine runs) plus the sourced facts / judged scores in assumptions.json. body = {"config", "site_matrix"}."""
    body = body or {}
    cmp = compare_sites(body.get("config") or {})
    si = _site_inputs(body.get("site_matrix"))
    lcox = {r["site"]: r["lcox"] for r in cmp["rows"] if r["site"] in F.list_sites()}
    out = F.site_matrix(lcox, si["weights"], si["scores"], sites=_scored_sites_in(lcox))
    if not out.get("ok"):
        raise ConfigError("engine: " + str(out.get("error")))
    return out


def design_checks(body):
    """Plant-design project checks on the user's plant at the target capacity (feasibility.design_checks).
    body = {"config": <UI config>, "inputs": {...}, "site_matrix": {"weights", "scores"}}; every number comes
    from the engine or assumptions.json. The report map includes the site-factor matrix."""
    body = body or {}
    cfg = normalise(body.get("config") or {})
    if cfg["process"] != "green_ammonia":
        raise ConfigError("design checks are built for the green_ammonia plant")
    inputs = _design_inputs(body.get("inputs"))
    si = _site_inputs(body.get("site_matrix"))
    _, r = _run(cfg, sensitivity=False)
    cmp = compare_sites(cfg)
    out = F.design_checks(inputs=inputs, result=r, site_lcox={x["site"]: x["lcox"] for x in cmp["rows"]},
                          site_inputs=si)
    if not out.get("ok"):
        raise ConfigError("engine: " + str(out.get("error")))
    out["defaults"] = F.design_defaults()
    out["config"] = cfg
    return out


MAX_SIM_BYTES = 5 * 1024 * 1024


def sim_import(body):
    """Parse an uploaded simulation export. body = {"filename", "content_b64", "mapping"?: {key: [item ids]}}."""
    import base64
    body = body or {}
    name = str(body.get("filename") or "").strip()
    if not name:
        raise ConfigError("filename is required")
    try:
        data = base64.b64decode(body.get("content_b64") or "", validate=True)
    except (ValueError, TypeError):
        raise ConfigError("content_b64 must be base64")
    if not data:
        raise ConfigError("the file is empty")
    if len(data) > MAX_SIM_BYTES:
        raise ConfigError("file too large (max 5 MB)")
    mapping = body.get("mapping")
    if mapping is not None:
        if not isinstance(mapping, dict) or any(k not in SIM_KEYS or not isinstance(v, list) for k, v in mapping.items()):
            raise ConfigError("mapping must be {key: [item ids]} with keys " + ", ".join(SIM_KEYS))
    out = F.parse_simulation(data, name, mapping)
    if not out.get("ok"):
        raise ConfigError(str(out.get("error")).split(": ", 1)[-1])
    return out


def sim_template():
    return F.simulation_template()


def scenario(config, changes):
    """Apply parameter changes on top of a config -> (baseline_result, scenario_result).
    change = {key, mode: 'pct'|'set', value}; key may also be capacity_tpa, site, year, night_power."""
    base = evaluate(config)
    cfg = copy.deepcopy(base["config"])
    p = _base_values(cfg["process"])
    for ch in changes or []:
        key, mode = ch.get("key"), ch.get("mode", "set")
        if key in ("site", "night_power", "process"):
            cfg[key] = ch.get("value")
            continue
        try:
            val = float(ch.get("value"))
        except (TypeError, ValueError):
            raise ConfigError(f"value for '{key}' must be a number")
        if key in ("capacity_tpa", "year"):
            cfg[key] = cfg[key] * (1 + val / 100) if mode == "pct" else val
            continue
        if key == "margin":
            cfg["margin"] = cfg["margin"] * (1 + val / 100) if mode == "pct" else val
            continue
        if key == "price":
            raise ConfigError("the selling price is derived (break-even x (1 + margin)); change 'margin' instead")
        if key not in p:
            raise ConfigError(f"unknown parameter '{key}'")
        cur = cfg["overrides"].get(key, p[key])
        cfg["overrides"][key] = cur * (1 + val / 100) if mode == "pct" else val
    return base, evaluate(cfg)
