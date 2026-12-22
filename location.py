# -*- coding: utf-8 -*-
"""Location-specific conditions (v0.9, gap 1 + 2). Internal module; callers use feasibility.py.

Data: locations.json (every value carries v, unit, src, url, accessed, conditions, status). A value whose status is
not "verified" is never used silently: it is either left out of the cost (and listed as missing) or used and listed as
FLAGGED, exactly like the rest of the database.

What a site changes, for ANY product:
    electricity tariff  -> PtX: grid.price_usd_per_mwh (night power / backstop); factored: every raw-material or
                           utility row tagged "tariff": "electricity" (price per kWh)
    water tariff        -> factored rows tagged "water" (per m3). PtX keeps its own seawater-desalination cost
                           (water.usd_per_m3), because a plant of that size desalinates its own water.
    natural gas price   -> factored rows tagged "gas" (per GJ)
    land lease          -> a new total-product-cost line "Rent (land lease)", Peters fixed charges (land is leased,
                           so it is not in the FCI and nothing is bought: no double counting)
    infrastructure      -> one-time site connection / development cost, capitalised with the FCI (depreciated);
                           only when a verified figure (or the user's own quote) exists
    incentives          -> corporate income-tax holiday (years from the start of operation), customs exemption on
                           imported equipment, special-zone VAT treatment (applied in finance.py)
"""
import copy
import json
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))
TARIFF_KINDS = ("electricity", "water", "gas")
TARIFF_UNITS = {"electricity": "USD/kWh", "water": "USD/m3", "gas": "USD/GJ"}


def load(path=os.path.join(HERE, "locations.json")):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _ok(spec):
    """A value is usable when it has a number and its status is verified (or the user typed it)."""
    return isinstance(spec, dict) and spec.get("v") is not None and spec.get("status") in ("verified", "user", "indicative")


def _indicative(spec):
    return isinstance(spec, dict) and spec.get("status") == "indicative"


def _entry(spec, label, unit=None):
    spec = spec or {}
    return {"label": label, "v": spec.get("v"), "unit": unit or spec.get("unit"), "src": spec.get("src", ""),
            "url": spec.get("url", ""), "accessed": spec.get("accessed"), "conditions": spec.get("conditions", ""),
            "status": spec.get("status", "missing") if spec else "missing"}


def regimes():
    return load()["regimes"]


def site_names():
    return [k for k in load()["sites"]]


def site_info(name):
    d = load()
    if name not in d["sites"]:
        return None
    return d["sites"][name]


def resolve(site_name, cfg=None, default_land_m2=None):
    """The location block for one site. cfg = {"apply": bool, "regime": id, "land_m2": m2, "infra_usd": USD,
    "holiday": bool}. Returns None when the site has no location data or apply is False."""
    cfg = dict(cfg or {})
    if cfg.get("apply") is False:
        return None
    d = load()
    s = d["sites"].get(site_name)
    if s is None:
        return None
    fx = float(d["fx"]["usd_per_omr"]["v"])
    reg_id = cfg.get("regime") or s["default_regime"]
    if reg_id not in s["regimes"]:
        raise ValueError(f"regime '{reg_id}' is not available at {site_name}. Available: {', '.join(s['regimes'])}")
    reg = copy.deepcopy(d["regimes"][reg_id])
    out = {"site": site_name, "zone": s.get("zone", ""), "regime_id": reg_id, "regime": reg["label"],
           "regime_short": reg.get("short", reg["label"]),
           "regime_options": [{"id": r, "label": d["regimes"][r]["label"]} for r in s["regimes"]],
           "power_system": s.get("power_system", ""), "fx_usd_per_omr": fx, "fx_src": d["fx"]["usd_per_omr"]["src"],
           "items": [], "missing": [], "flagged": []}

    # ---- tariffs (stored in the source currency/unit; converted to USD here, the conversion shown)
    tariffs = {}
    for kind in TARIFF_KINDS:
        ref = s.get(kind)
        spec = d["tariffs"].get(ref) if isinstance(ref, str) else ref
        e = _entry(spec, {"electricity": "Electricity tariff", "water": "Water tariff", "gas": "Natural gas price"}[kind])
        if spec and spec.get("v") is not None:
            usd = float(spec["v"]) * (fx if str(spec.get("unit", "")).startswith("OMR") else 1.0) * float(spec.get("to_base", 1.0))
            e.update(usd=usd, usd_unit=TARIFF_UNITS[kind], tariff_id=ref if isinstance(ref, str) else None)
        if _ok(spec):
            tariffs[kind] = e
            if _indicative(spec):
                out["flagged"].append(e["label"] + " (indicative)")
        elif spec and spec.get("v") is not None:
            out["flagged"].append(e["label"])
        else:
            out["missing"].append(e["label"])
        out["items"].append(e)
    out["tariffs"] = tariffs

    # ---- land lease
    land_spec = (s.get("land_by_regime") or {}).get(reg_id) or s.get("land_lease")
    if isinstance(land_spec, str):
        land_spec = d["land"].get(land_spec)
    le = _entry(land_spec, "Land lease rate")
    area = cfg.get("land_m2")
    area_src = "user input"
    if area in (None, ""):
        area = default_land_m2
        area_src = "product default (FLAGGED judgement: plot area not from a source)"
    rate_usd = None
    if land_spec and land_spec.get("v") is not None:
        rate_usd = float(land_spec["v"]) * (fx if str(land_spec.get("unit", "")).startswith("OMR") else 1.0)
        le.update(usd=rate_usd, usd_unit="USD/m2/yr")
    land_usd_yr = 0.0
    if _ok(land_spec) and area:
        land_usd_yr = rate_usd * float(area)
        if _indicative(land_spec):
            out["flagged"].append("Land lease rate (indicative)")
    elif land_spec and land_spec.get("v") is not None:
        out["flagged"].append("Land lease rate")
    else:
        out["missing"].append("Land lease rate")
    out["items"].append(le)
    out["land"] = {"rate_usd_m2_yr": rate_usd, "area_m2": area, "area_src": area_src, "usd_yr": land_usd_yr,
                   "costed": land_usd_yr > 0}
    if area and area_src != "user input":
        out["flagged"].append("Plot area (land lease basis)")

    # ---- infrastructure / connection (one-time, capitalised)
    infra_spec = s.get("infrastructure") or {}
    ie = _entry(infra_spec, "Water connection fee (one-time)")
    infra = cfg.get("infra_usd")
    if infra not in (None, ""):
        infra_usd, ie["status"], ie["src"] = float(infra), "user", "user input (e.g. a quote from the zone authority)"
        ie["v"], ie["unit"] = infra_usd, "USD"
    elif _ok(infra_spec):
        infra_usd = float(infra_spec["v"]) * (fx if str(infra_spec.get("unit", "")).startswith("OMR") else 1.0)
        out["missing"].append("Site infrastructure / electricity connection")
    else:
        infra_usd = 0.0
        out["missing"].append("Site infrastructure / utility connection")
    ie["usd"] = infra_usd
    if infra not in (None, ""):
        ie["label"] = "Site infrastructure quote (one-time)"
    out["items"].append(ie)
    out["infra_usd"] = infra_usd

    # ---- incentives
    hol = reg["cit_holiday_yr"]
    hol_v = int(hol.get("v") or 0) if cfg.get("holiday", True) else 0
    out["incentives"] = {
        "cit_holiday_yr": hol_v, "cit_holiday": _entry(hol, "Corporate income-tax holiday", "yr"),
        "holiday_switched_off": cfg.get("holiday", True) is False,
        "customs_exempt": bool((reg.get("customs_exempt") or {}).get("v")),
        "customs": _entry(reg.get("customs_exempt"), "Customs duty exemption on imported equipment"),
        "vat_special_zone": bool((reg.get("vat_special_zone") or {}).get("v")),
        "vat": _entry(reg.get("vat_special_zone"), "Special-zone VAT treatment"),
        "notes": reg.get("notes", ""),
    }
    for k in ("cit_holiday", "customs", "vat"):
        e = out["incentives"][k]
        if e["status"] not in ("verified", "user"):
            out["flagged"].append(e["label"])
    return out


def apply_tariffs_to_items(items, tariffs):
    """Replace the price of every row tagged "tariff": kind with the site's tariff (USD per the row's base unit).
    Returns (new items, list of changes). A row whose price_unit does not match the tariff unit is left alone."""
    out, changes = [], []
    for it in items or []:
        it = dict(it)
        kind = it.get("tariff")
        t = tariffs.get(kind) if kind else None
        if t is not None and t.get("usd") is not None:
            if str(it.get("price_unit", "")).replace(" ", "") != TARIFF_UNITS[kind].replace(" ", ""):
                changes.append({"item": it["name"], "skipped": f"price unit {it.get('price_unit')} is not {TARIFF_UNITS[kind]}"})
            else:
                changes.append({"item": it["name"], "kind": kind, "from": float(it["price"]), "to": t["usd"],
                                "unit": TARIFF_UNITS[kind]})
                it["price"] = t["usd"]
                pre = "FLAGGED (indicative): " if t.get("status") == "indicative" else ""
                it["price_src"] = f"{pre}site tariff ({t['label']}, {t.get('usd', 0):.4g} {TARIFF_UNITS[kind]}): {t['src']}"
        out.append(it)
    return out, changes


def land_item(loc):
    """The TPC line for the land lease (Peters fixed charges: rent). None when not costed."""
    if not loc or not loc["land"]["costed"]:
        return None
    L = loc["land"]
    return {"key": "land_lease", "label": "Rent (land lease, %s)" % loc["site"], "group": "fixed",
            "usd_yr": L["usd_yr"],
            "basis": f"{L['area_m2']:,.0f} m2 x {L['rate_usd_m2_yr']:.3f} USD/m2/yr ({L['area_src']})",
            "src": next((i["src"] for i in loc["items"] if i["label"] == "Land lease rate"), ""),
            "in_engine_lcox": False}


def ptx_grid_override(loc):
    t = (loc or {}).get("tariffs", {}).get("electricity")
    return None if t is None else t["usd"] * 1000.0      # USD/kWh -> USD/MWh


def is_finite(x):
    return x is not None and isinstance(x, (int, float)) and math.isfinite(x)
