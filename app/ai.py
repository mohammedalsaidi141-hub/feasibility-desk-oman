# -*- coding: utf-8 -*-
"""The AI layer: an LLM that READS engine outputs and explains them. It never computes.

Two jobs:
  report(result)            -> plain-language feasibility report (verdict, drivers, risks,
                               what would change the answer), written from a FACTS packet.
  chat(config, messages)    -> "what if electrolyser capex drops 30%?" -- the LLM calls the
                               run_scenario tool, the ENGINE re-runs, the LLM explains.

Guarantee that numbers come only from the engine:
  1. The model only ever sees engine outputs (FACTS / tool results) and is told not to do maths.
  2. number_guard() extracts every number from the model's text and checks it against the
     numbers the engine actually produced (with rounding tolerance). Anything unmatched is
     returned as `unverified` so the UI can flag it -- nothing slips through silently.
  3. Scenario cards in the UI are rendered from the engine's result dicts, not the LLM text.

Routing (cost policy): cheapest tool-calling model via the repo's scripts/llm_router.py
(pinned to openai:gpt-4o-mini, router falls back if it fails). Keys are read by the router's
own .env loader and are never logged. When the repo router is absent (a public deploy), a
minimal OpenAI-compatible client reads OPENAI_API_KEY from the host's secret env -- and only
if ANSUH_LLM=on. With the LLM off, a deterministic template report is produced instead.
"""
import json
import threading
import os
import re
import sys
import urllib.request

import adapter

APP_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_SCRIPTS = os.path.normpath(os.path.join(APP_DIR, "..", "..", "..", "scripts"))
MODEL_TASK = os.environ.get("ANSUH_LLM_TASK", "openai:gpt-4o-mini")

_router = None
if os.path.exists(os.path.join(REPO_SCRIPTS, "llm_router.py")):
    try:
        sys.path.insert(0, REPO_SCRIPTS)
        import llm_router as _router  # noqa: E402
    except Exception:  # pragma: no cover - router import problems degrade to template mode
        _router = None


# ------------------------------------------------------------------ LLM plumbing
def llm_mode():
    """'router' (local repo), 'direct' (deployed, server-side key), or 'off'."""
    flag = os.environ.get("ANSUH_LLM", "").lower()
    if flag == "off":
        return "off"
    if _router is not None:
        try:
            if _router.available():
                return "router"
        except Exception:
            pass
    if flag == "on" and os.environ.get("OPENAI_API_KEY"):
        return "direct"
    return "off"


AI_TIMEOUT_S = float(os.environ.get("ASSISTANT_TIMEOUT_S", "20"))


def _bounded(fn, timeout):
    """Run fn() in a daemon thread and give up after `timeout` s (v0.9 demo robustness: a slow or hung provider can
    never hold a request longer than this; the caller then falls back to the deterministic answer)."""
    box = {}

    def go():
        try:
            box["v"] = fn()
        except BaseException as e:  # noqa: BLE001 - re-raised in the caller's thread
            box["e"] = e
    t = threading.Thread(target=go, daemon=True)
    t.start()
    t.join(timeout)
    if t.is_alive():
        raise TimeoutError(f"AI did not answer within {timeout:g} s")
    if "e" in box:
        raise box["e"]
    return box["v"]


# Set by assistant.py: (check, charge). Puts the report/what-if calls under the same persistent daily USD cap
# as the assistant, so the deployed key has ONE hard spend ceiling.
_budget_hook = None


def _direct_call(messages, tools=None, json_mode=False, max_tokens=900):
    if _budget_hook:
        _budget_hook[0]()
    body = {"model": "gpt-4o-mini", "messages": messages, "temperature": 0.2, "max_tokens": max_tokens}
    if tools:
        body["tools"] = tools
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    req = urllib.request.Request(
        "https://api.openai.com/v1/chat/completions", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer " + os.environ["OPENAI_API_KEY"]})
    resp = json.loads(urllib.request.urlopen(req, timeout=AI_TIMEOUT_S).read())
    msg = resp["choices"][0]["message"]
    msg["_router"] = {"provider": "openai", "model": "gpt-4o-mini", "usage": resp.get("usage")}
    if _budget_hook:
        _budget_hook[1]("gpt-4o-mini", resp.get("usage"), messages, msg.get("content") or "")
    return msg


def _call(messages, tools=None, json_mode=False, max_tokens=900, timeout=None):
    """Returns an assistant message dict {content, tool_calls?, _router}. Hard-bounded by `timeout`
    (default AI_TIMEOUT_S): raises TimeoutError instead of hanging."""
    to = float(timeout or AI_TIMEOUT_S)
    return _bounded(lambda: _call_inner(messages, tools, json_mode, max_tokens, to), to)


def _call_inner(messages, tools, json_mode, max_tokens, to):
    mode = llm_mode()
    if mode == "router":
        if tools:
            return _router.chat(messages, task=MODEL_TASK, tools=tools, max_tokens=max_tokens, retries=1, timeout=to)
        txt = _router.chat(messages, task=MODEL_TASK, json=False, max_tokens=max_tokens, retries=1, timeout=to)
        return {"role": "assistant", "content": txt, "_router": {"model": MODEL_TASK}}
    if mode == "direct":
        return _direct_call(messages, tools=tools, json_mode=json_mode, max_tokens=max_tokens)
    raise RuntimeError("LLM is off")


# ------------------------------------------------------------------ facts packet
def _r(x, nd=0):
    return int(round(float(x))) if nd == 0 else round(float(x), nd)


def facts(res):
    """Compact, rounded view of an engine result. This is ALL the model sees."""
    d, p = res["design"], res["production"]
    fact = res.get("engine") == "factored"
    pr = res.get("pricing") or {}
    mv = res.get("market_verdict") or {}
    out = {
        "process": res["process"]["name"],
        "product": res["process"]["product"],
        "engine": "factored estimate (any chemical)" if fact else "hourly Power-to-X engine",
        "site": res["config"]["site"],
        "weather_year": None if fact else res["config"]["year"],
        "night_power_mode": res["night_power"],
        "capacity_t_product_per_yr": _r(p["product_t_yr"]),
        "levelised_cost": _r(res["lcox"]), "unit": res["unit"],
        "published_band": [res["band"]["low"], res["band"]["high"]],
        "verdict": res["verdict"]["label"],
        "position_in_band_pct": _r(res["verdict"]["band_pos"] * 100),
        "breakeven_price": _r(pr["breakeven_price"]) if pr.get("breakeven_price") is not None else None,
        "breakeven_basis": pr.get("basis"),
        "accounting_breakeven_tpc_per_t": _r(pr["accounting_breakeven_price"]) if pr.get("accounting_breakeven_price") is not None else None,
        "margin_pct": _r(pr["margin"] * 100, 1) if pr.get("margin") is not None else None,
        "selling_price_excl_vat": _r(pr["price"], 2) if pr.get("price") is not None else None,
        "selling_price_incl_vat": _r(pr["price_incl_vat"], 2) if pr.get("price_incl_vat") is not None else None,
        "market_reference_price": _r(mv["market_price"], 1) if mv.get("market_price") is not None else None,
        "market_verdict": mv.get("label"),
        "tax_method": "CHPE5412 ch.6 (tax = t x (R - COM - d)); Oman CIT 15%, VAT 5%, customs 5% with zone exemptions, zone tax holiday",
        "cost_breakdown_per_unit": {b["item"]: _r(b["per_unit"]) for b in res["breakdown"]},
        "cost_share_pct": {b["item"]: _r(b["share"] * 100) for b in res["breakdown"]},
        "total_capex_usd_bn": _r(res["capex_total_usd"] / 1e9, 2),
        "lcoh_usd_per_kg": _r(res["lcoh_usd_per_kg"], 2) if res.get("lcoh_usd_per_kg") else None,
        "tornado_plus_minus_20pct": [{"input": t["input"], "cost_at_minus20": _r(t["low"]),
                                      "cost_at_plus20": _r(t["high"]), "span": _r(t["span"])}
                                     for t in (res["tornado"] or {}).get("rows", [])],
        "changed_inputs": [{"input": c["label"], "default": c["base"], "now": c["value"]} for c in res["changed_inputs"]],
        "flagged_inputs_count": len(res["flagged_inputs"]),
        "engine_warnings": res["warnings"],
        "limitations": res["limitations"],
    }
    if not fact:
        out["design"] = {"pv_mw": _r(d["pv_mw"]), "wind_mw": _r(d["wind_mw"]), "electrolyser_mw": _r(d["el_mw"]),
                         "battery_mwh": _r(d.get("battery_mwh") or 0), "h2_buffer_t": _r(d.get("h2_buffer_t") or 0),
                         "pv_mw_per_mw_electrolyser": _r(d["pv_ratio"], 2), "wind_mw_per_mw_electrolyser": _r(d["wind_ratio"], 2),
                         "sizing": "optimiser (grid search, min cost)" if d["mode"] == "optimise" else "fixed by user"}
        out["electrolyser_capacity_factor_pct"] = _r(p["el_cf"] * 100)
        out["curtailed_pct"] = _r(p["curtail_frac"] * 100)
        out["grid_share_pct"] = _r((p.get("grid_share") or 0) * 100)
    else:
        out["product_flags"] = [f["label"] for f in res.get("product_flags") or []]
    if p.get("synth_cf") is not None:
        out["synthesis_loop_capacity_factor_pct"] = _r(p["synth_cf"] * 100)
    return out


# ------------------------------------------------------------------ number guard
_NUM = re.compile(r"(?<![A-Za-z])[-+]?\d[\d,]*(?:\.\d+)?")


def _collect(obj, out):
    if isinstance(obj, bool):
        return
    if isinstance(obj, (int, float)):
        out.add(float(obj))
    elif isinstance(obj, dict):
        for v in obj.values():
            _collect(v, out)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _collect(v, out)
    elif isinstance(obj, str):
        for m in _NUM.findall(obj):
            try:
                out.add(float(m.replace(",", "")))
            except ValueError:
                pass


def number_guard(text, *sources, user_text=""):
    """Return numbers in `text` that do not match any engine number (or the user's own words).
    Tolerance: 1% relative or 0.51 absolute, and bn/M/k unit shifts, to allow rounding."""
    allowed = set()
    for s in sources:
        _collect(s, allowed)
    _collect(user_text, allowed)
    allowed |= {0.0, 1.0, 2.0, 3.0, 20.0, 100.0, 12.0, 24.0, 8760.0}  # structural (months, hours, +/-20%)
    bad = []
    for m in _NUM.finditer(text or ""):
        raw = m.group(0)
        try:
            v = abs(float(raw.replace(",", "")))
        except ValueError:
            continue
        if 1900 <= v <= 2100 and float(v).is_integer():   # years
            continue
        ok = False
        for a in allowed:
            a = abs(a)
            for scale in (1, 1e3, 1e6, 1e9, 1e-3, 1e-6, 1e-9, 100, 0.01):
                t = a / scale
                if abs(t - v) <= max(0.51, 0.01 * max(t, v)):
                    ok = True
                    break
            if ok:
                break
        if not ok:
            bad.append(raw)
    return sorted(set(bad))


# ------------------------------------------------------------------ report
REPORT_SYSTEM = """You write the feasibility report for a chemical-process screening tool.
You are given FACTS produced by a deterministic techno-economic engine.
Rules:
- Use ONLY numbers that appear in FACTS, copied as written (you may round to fewer digits). Never compute new numbers, never add numbers from your own knowledge.
- Plain language for an engineering student and a professor. Every bullet is a full sentence that says WHY, not just a label and a number. No hype, no filler.
- Units: the levelised cost and every cost line are in FACTS "unit" (e.g. USD/t NH3). Tornado "span" is the cost range across -20%..+20% of that input.
- Be honest about uncertainty: FACTS say how many inputs are flagged as unsourced, and list engine warnings and limitations. Mention the flagged inputs.
Return ONLY a JSON object with keys:
 "headline": one sentence verdict (include the levelised cost with its unit and the published band),
 "drivers": 3 bullet strings on the main cost drivers (use cost_breakdown and cost_share_pct),
 "risks": 3 bullet strings on the biggest risks to the answer (use the tornado and limitations),
 "what_changes": 3 bullet strings on what would change the answer (use tornado spans),
 "bottom_line": one sentence."""


def template_report(res):
    """Deterministic report used when the LLM is off or fails. Same facts, no model."""
    f = facts(res)
    brk = sorted(f["cost_breakdown_per_unit"].items(), key=lambda kv: -kv[1])
    share = f["cost_share_pct"]
    t = f["tornado_plus_minus_20pct"]
    lo, hi = f["published_band"]
    u = f["unit"]
    risks = [f"{r['input']} is the most sensitive input: +/-20% moves the cost from {r['cost_at_minus20']:,} to {r['cost_at_plus20']:,} {u}." for r in t[:1]]
    risks.append(f"{f['flagged_inputs_count']} inputs are still flagged as unsourced, so this answer is provisional.")
    risks += f["engine_warnings"][:1] or [res["limitations"][0]]
    band = f" against a published band of {lo:,}-{hi:,} {u}. Verdict: {f['verdict']}" if lo is not None else \
        " (no published cost range on file for this product)"
    be = f.get("breakeven_price")
    mk = f.get("market_reference_price")
    price_line = ""
    if be is not None:
        price_line = (f" Break-even price {be:,} {u}; at a {f['margin_pct']}% margin it sells for "
                      f"{f['selling_price_excl_vat']:,} {u} before VAT.")
        price_line += (f" Market reference {mk:,} {u}: {f['market_verdict']}." if mk is not None
                       else " No sourced market price to compare with.")
    if "electrolyser_capacity_factor_pct" in f:
        bottom = (f"The electrolyser runs at a {f['electrolyser_capacity_factor_pct']}% capacity factor with "
                  f"{f['curtailed_pct']}% of renewable output curtailed")
    else:
        bottom = f"This is a factored estimate with {f['flagged_inputs_count']} unsourced inputs"
    return {
        "headline": f"{f['site']}: {f['levelised_cost']:,} {u}{band}.{price_line}",
        "drivers": [f"{k} contributes {v:,} {u}, {share[k]}% of the total." for k, v in brk[:3] if v > 0],
        "risks": risks,
        "what_changes": [f"{r['input']}: a 20% change either way swings the cost across {r['span']:,} {u}." for r in t[:3]],
        "bottom_line": bottom + (f"; {t[0]['input'].lower()} is the input to pin down first." if t else "."),
        "source": "template", "unverified": [],
    }


def report(config):
    res = adapter.evaluate(config)
    if llm_mode() == "off":
        return template_report(res)
    f = facts(res)
    msgs = [{"role": "system", "content": REPORT_SYSTEM},
            {"role": "user", "content": "FACTS:\n" + json.dumps(f, indent=1)}]
    try:
        msg = _call(msgs, json_mode=True, max_tokens=900)
        text = msg.get("content") or ""
        m = re.search(r"\{.*\}", text, re.S)
        rep = json.loads(m.group(0) if m else text)
        for k in ("drivers", "risks", "what_changes"):
            v = rep.get(k) or []
            rep[k] = [str(x) for x in (v if isinstance(v, list) else [v])][:4]
        rep["headline"] = str(rep.get("headline", ""))
        rep["bottom_line"] = str(rep.get("bottom_line", ""))
        flat = " ".join([rep["headline"], rep["bottom_line"], *rep["drivers"], *rep["risks"], *rep["what_changes"]])
        rep["unverified"] = number_guard(flat, f)
        rep["source"] = "llm"
        rep["model"] = (msg.get("_router") or {}).get("model", MODEL_TASK)
        return rep
    except Exception as e:
        rep = template_report(res)
        rep["note"] = "LLM unavailable (%s) - showing the deterministic template report." % type(e).__name__
        return rep



# ------------------------------------------------------------------ chat with tool calling
CHAT_SYSTEM = """You are the assistant inside a general chemical-plant feasibility screening tool (Oman sites). The current product is in CURRENT FACTS ("process", "engine").
A deterministic engine computes everything. You NEVER compute or estimate numbers yourself.
- The selling price is NOT an input: it is the break-even price x (1 + margin). To test a price change, change "margin" (a fraction, 20% = 0.2).
- For any what-if question, call run_scenario with the parameter changes. Use mode "pct" for relative changes ("drops 30%" -> value -30) and "set" for absolute values.
- WACC is a fraction (9% = 0.09, use mode "set"). Other keys: margin, capacity_tpa (t product/yr), site (one of: {sites}), year (one of {years}), night_power (battery|grid|ideal; Power-to-X only).
- After the tool returns, explain in 2-4 short sentences: new levelised cost vs baseline (with unit), the verdict, and which cost line moved most. Quote numbers exactly as the tool returned them.
- For questions about the current result, answer from CURRENT FACTS without calling the tool. If something is outside the model (market prices, policy), say the engine does not model it.
Parameter keys: {keys}"""

TOOLS = [{
    "type": "function",
    "function": {
        "name": "run_scenario",
        "description": "Re-run the feasibility engine with changed inputs; returns the new levelised cost, verdict and cost breakdown vs the current baseline.",
        "parameters": {
            "type": "object",
            "properties": {
                "changes": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "key": {"type": "string", "description": "parameter key, or capacity_tpa, site, year, night_power"},
                            "mode": {"type": "string", "enum": ["pct", "set"]},
                            "value": {"type": ["number", "string"], "description": "percent change (pct) or new absolute value / site name / mode (set)"},
                        },
                        "required": ["key", "mode", "value"],
                    },
                },
                "label": {"type": "string", "description": "short scenario name, e.g. 'Electrolyser capex -30%'"},
            },
            "required": ["changes"],
        },
    },
}]


def _scenario_summary(base, new, label):
    def brk(r):
        return {b["item"]: _r(b["per_unit"]) for b in r["breakdown"]}
    return {
        "label": label, "unit": new["unit"],
        "baseline_cost": _r(base["lcox"]), "scenario_cost": _r(new["lcox"]),
        "change": _r(new["lcox"] - base["lcox"]),
        "change_pct": _r((new["lcox"] / base["lcox"] - 1) * 100, 1),
        "baseline_verdict": base["verdict"]["label"], "scenario_verdict": new["verdict"]["label"],
        "site": new["config"]["site"],
        "baseline_breakdown": brk(base), "scenario_breakdown": brk(new),
        "scenario_design": {"pv_mw_per_mw_el": _r(new["design"]["pv_ratio"], 2),
                            "wind_mw_per_mw_el": _r(new["design"]["wind_ratio"], 2)},
        "baseline_breakeven": _r((base.get("pricing") or {}).get("breakeven_price") or 0),
        "scenario_breakeven": _r((new.get("pricing") or {}).get("breakeven_price") or 0),
        "scenario_price": _r((new.get("pricing") or {}).get("price") or 0, 2),
        "scenario_market_verdict": ((new.get("market_verdict") or {}).get("label")),
        "scenario_config": new["config"],
    }


def chat(config, messages):
    """messages: [{role: user|assistant, content}] (UI history). Returns reply + engine scenarios."""
    hist = [m for m in messages if m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str)][-8:]
    if not hist or hist[-1]["role"] != "user":
        return {"reply": "Ask a what-if question, e.g. 'what if electrolyser capex drops 30%?'", "scenarios": []}
    last_q = hist[-1]["content"][:600]
    res = adapter.evaluate(config)
    if llm_mode() == "off":
        return _offline_chat(config, last_q)
    cfg = res["config"]
    keys = ", ".join(p["key"] for p in adapter.parameters(cfg["process"]) if not p["locked"])
    sysmsg = CHAT_SYSTEM.format(keys=keys, sites="; ".join(s for s in adapter.F.list_sites()),
                                years=adapter.cached_years())
    f = facts(res)
    msgs = [{"role": "system", "content": sysmsg}, {"role": "system", "content": "CURRENT FACTS:\n" + json.dumps(f)}]
    msgs += [{"role": m["role"], "content": m["content"][:600]} for m in hist]
    scenarios, payloads = [], []
    try:
        for _ in range(4):
            msg = _call(msgs, tools=TOOLS, max_tokens=500)
            calls = msg.get("tool_calls") or []
            if not calls:
                reply = (msg.get("content") or "").strip()
                return {"reply": reply, "scenarios": scenarios,
                        "unverified": number_guard(reply, f, *payloads, user_text=last_q),
                        "source": "llm", "model": (msg.get("_router") or {}).get("model", MODEL_TASK)}
            msgs.append({"role": "assistant", "content": msg.get("content"), "tool_calls": [
                {"id": c["id"], "type": "function", "function": c["function"]} for c in calls]})
            for c in calls[:3]:
                try:
                    args = json.loads(c["function"].get("arguments") or "{}")
                    base, new = adapter.scenario(config, args.get("changes") or [])
                    payload = _scenario_summary(base, new, str(args.get("label") or "Scenario")[:60])
                    scenarios.append(payload)
                except Exception as e:
                    payload = {"error": str(e)[:300]}
                payloads.append(payload)
                msgs.append({"role": "tool", "tool_call_id": c["id"], "content": json.dumps(payload)})
            for c in calls[3:]:
                msgs.append({"role": "tool", "tool_call_id": c["id"], "content": json.dumps({"error": "max 3 scenarios per turn"})})
        return {"reply": "I ran the scenarios above. Ask a narrower question for an explanation.",
                "scenarios": scenarios, "unverified": [], "source": "llm"}
    except adapter.ConfigError:
        raise
    except Exception as e:
        out = _offline_chat(config, last_q)
        out["note"] = "LLM unavailable (%s) - used the built-in parser instead." % type(e).__name__
        return out


# ------------------------------------------------------------------ offline fallback parser
_ALIASES = [
    (r"electroly[sz]er\s+(capex|cost|price)", "electrolyser.capex_usd_per_kw"),
    (r"electroly[sz]er\s+(energy|efficiency|power|consumption)", "electrolyser.kwh_per_kg_h2"),
    (r"\b(pv|solar)\b.*?(capex|cost|price)|\b(capex|cost|price)\b.*?\b(pv|solar)\b", "pv.capex_usd_per_kw"),
    (r"\bwind\b.*?(capex|cost|price)", "wind.capex_usd_per_kw"),
    (r"\b(synthesis|haber|loop)\b.*?(capex|cost)", "synthesis.capex_usd_per_tpa"),
    (r"\bbattery\b.*?(capex|cost|price)", "battery.capex_usd_per_kwh"),
    (r"\b(wacc|interest|discount|cost of capital)\b", "plant.wacc"),
    (r"\bwater\b.*?(cost|price)", "water.usd_per_m3"),
    (r"\bmargin\b|\bmark-?up\b", "margin"),
    (r"\b(capex|build cost|plant cost|capital cost|fci)\b", "factored.capex_mult"),
    (r"\bmaintenance\b", "factored.maintenance_frac"),
]


def _offline_chat(config, q):
    """Deterministic what-if parser for when no LLM is available (public deploy with the LLM off)."""
    ql = q.lower()
    for name in adapter.F.list_sites():
        if name.split(" ")[0].lower() in ql:
            base, new = adapter.scenario(config, [{"key": "site", "mode": "set", "value": name}])
            s = _scenario_summary(base, new, f"Move to {name}")
            return {"reply": _offline_text(s), "scenarios": [s], "unverified": [], "source": "parser"}
    pct = re.search(r"(\d+(?:\.\d+)?)\s*%", ql)
    fact = adapter.is_factored((config or {}).get("process") or "green_ammonia")
    key = next((k for pat, k in _ALIASES if re.search(pat, ql) and (fact or not k.startswith("factored."))), None)
    if key and pct:
        v = float(pct.group(1))
        if key == "plant.wacc" and not re.search(r"\bby\b", ql):
            change, lbl = {"key": key, "mode": "set", "value": v / 100}, f"WACC {v:g}%"
        elif key == "margin" and not re.search(r"\bby\b", ql):
            change, lbl = {"key": key, "mode": "set", "value": v / 100}, f"Margin {v:g}%"
        else:
            if re.search(r"drop|fall|cut|lower|decreas|reduc|cheaper|less|down", ql):
                v = -v
            change, lbl = {"key": key, "mode": "pct", "value": v}, f"{adapter.label(key)} {'+' if v > 0 else ''}{v:g}%"
        base, new = adapter.scenario(config, [change])
        s = _scenario_summary(base, new, lbl)
        return {"reply": _offline_text(s), "scenarios": [s], "unverified": [], "source": "parser"}
    return {"reply": "The language model is off on this deployment, so only simple what-ifs are understood, "
                     "e.g. 'electrolyser capex drops 30%', 'WACC 9%', 'PV cost up 20%' or 'Salalah instead'.",
            "scenarios": [], "unverified": [], "source": "parser"}


def _offline_text(s):
    moves = sorted(((k, s["scenario_breakdown"].get(k, 0) - s["baseline_breakdown"].get(k, 0))
                    for k in set(s["scenario_breakdown"]) | set(s["baseline_breakdown"])), key=lambda kv: -abs(kv[1]))
    k, dv = moves[0] if moves else ("-", 0)
    return (f"Engine re-run: {s['baseline_cost']:,} to {s['scenario_cost']:,} {s['unit']} ({s['change_pct']:+}%). "
            f"Verdict: {s['scenario_verdict']}. Largest move: {k} ({dv:+,} {s['unit']})."
            + (f" Break-even {s['baseline_breakeven']:,} to {s['scenario_breakeven']:,}; selling price now "
               f"{s['scenario_price']:,} {s['unit']}." if s.get("scenario_breakeven") else ""))
