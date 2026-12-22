# -*- coding: utf-8 -*-
"""Qualitative site-factor matrix (location justification), v0.5.

Internal module: callers use feasibility.site_matrix(). Deterministic, no network, no LLM.
Data: assumptions.json "site_factors" (facts with source, url, year, verified flag; 1-5 scores and
weights that are judgements, editable by the user). One factor is computed, not judged: the tool's
own levelised cost per site, mapped linearly to the 1-5 scale (cheapest 5, dearest 1).

    weighted total (1-5) = sum(w_f x s_f) / sum(w_f)      rank = descending weighted total
"""
import math


def _lcoa_scores(lcox_by_site, lo_s, hi_s):
    vals = {k: v for k, v in (lcox_by_site or {}).items() if v is not None and math.isfinite(v)}
    if not vals:
        return {}
    lo, hi = min(vals.values()), max(vals.values())
    if hi - lo < 1e-9:
        return {k: float(hi_s) for k in vals}
    return {k: hi_s - (hi_s - lo_s) * (v - lo) / (hi - lo) for k, v in vals.items()}


def site_matrix(a, sites, lcox_by_site=None, weights=None, scores=None):
    """a = engine.load_assumptions(); sites = list of site names (sites.json order);
    lcox_by_site = {site: LCOx} from the site comparison (None -> the LCOA factor is left out);
    weights = {factor_id: w >= 0} overrides; scores = {site: {factor_id: 1..5}} overrides."""
    sf = a.get("_site_factors") or {}
    lo_s, hi_s = sf.get("scale", {}).get("min", 1), sf.get("scale", {}).get("max", 5)
    facts = sf.get("facts", [])
    fact_by_id = {f["id"]: f for f in facts}
    weights, scores = weights or {}, scores or {}
    factors = []
    for f in sf.get("factors", []):
        if f.get("computed") and not lcox_by_site:
            continue
        w = weights.get(f["id"], f.get("weight", 1))
        w = float(w)
        if not math.isfinite(w) or w < 0:
            raise ValueError(f"weight for '{f['id']}' must be a number >= 0")
        factors.append({"id": f["id"], "label": f["label"], "weight": w, "default_weight": f.get("weight", 1),
                        "computed": bool(f.get("computed"))})
    wsum = sum(f["weight"] for f in factors)
    if wsum <= 0:
        raise ValueError("at least one weight must be above zero")
    lcoa_s = _lcoa_scores(lcox_by_site, lo_s, hi_s)
    rows = []
    for site in sites:
        base = (sf.get("scores") or {}).get(site, {})
        user = scores.get(site, {}) if isinstance(scores.get(site), dict) else {}
        cells = []
        total = 0.0
        for f in factors:
            fid = f["id"]
            if f["computed"]:
                v = lcoa_s.get(site)
                cell = {"factor": fid, "score": v, "default": v, "user": False,
                        "why": (f"LCOA {lcox_by_site.get(site):,.0f} (cheapest {min(lcox_by_site.values()):,.0f})"
                                if site in (lcox_by_site or {}) else "no LCOA"),
                        "facts": [], "status": "computed"}
            else:
                spec = base.get(fid) or {}
                d = spec.get("v")
                v = user.get(fid, d)
                if v is not None:
                    v = float(v)
                    if not (lo_s <= v <= hi_s):
                        raise ValueError(f"score for {site} / {fid} must be between {lo_s} and {hi_s}")
                fl = [fact_by_id[i] for i in spec.get("facts", []) if i in fact_by_id]
                verified = any(x.get("verified") for x in fl)
                cell = {"factor": fid, "score": v, "default": d, "user": fid in user,
                        "why": spec.get("why", ""), "facts": [x["id"] for x in fl],
                        "status": "sourced" if verified else "flagged"}
            if cell["score"] is None:
                raise ValueError(f"no score for {site} / {fid}")
            total += f["weight"] * cell["score"]
            cells.append(cell)
        rows.append({"site": site, "cells": cells, "weighted_total": total / wsum,
                     "lcox": (lcox_by_site or {}).get(site)})
    order = sorted(rows, key=lambda r: -r["weighted_total"])
    for i, r in enumerate(order, 1):
        r["rank"] = i
    lcoa_rank = sorted([r for r in rows if r["lcox"] is not None], key=lambda r: r["lcox"])
    for i, r in enumerate(lcoa_rank, 1):
        r["lcoa_rank"] = i
    site_facts = [f for f in facts if f["site"] == "all" or f["site"] in sites]
    flagged_cells = [f"{r['site']} / {c['factor']}" for r in rows for c in r["cells"] if c["status"] == "flagged"]
    return {
        "factors": factors, "rows": rows, "ranking": [r["site"] for r in order],
        "scale": {"min": lo_s, "max": hi_s},
        "facts": site_facts,
        "unverified_facts": [f["id"] for f in site_facts if not f.get("verified")],
        "flagged_cells": flagged_cells,
        "method": "weighted total = sum(weight x score) / sum(weights), scores 1-5 (5 = best). " + sf.get("lcoa_scoring", ""),
        "weights_src": sf.get("weights_src", ""),
        "note": sf.get("_README", ""),
        "researched": sf.get("researched"),
    }
