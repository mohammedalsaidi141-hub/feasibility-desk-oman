# -*- coding: utf-8 -*-
"""Downloadable preliminary feasibility report (v0.9, gap 5): one PDF built from the same engine results the app shows.

    build(config) -> (pdf bytes, filename)

Deterministic: no LLM call, no network. Every number is read from adapter.evaluate / compare_sites / scenarios
(cached engine runs); every assumption is printed with its source; unverified values are marked.
"""
import datetime as _dt
import hashlib
import io
import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from reportlab.lib import colors  # noqa: E402
from reportlab.lib.enums import TA_LEFT  # noqa: E402
from reportlab.lib.pagesizes import A4  # noqa: E402
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet  # noqa: E402
from reportlab.lib.units import mm  # noqa: E402
from reportlab.platypus import (CondPageBreak, Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer,  # noqa: E402
                                Table, TableStyle)

import adapter  # noqa: E402

INK = colors.HexColor("#1b2430")
MUTED = colors.HexColor("#5b6675")
LINE = colors.HexColor("#c9d1db")
ACCENT = colors.HexColor("#1f5fa8")
FLAG = colors.HexColor("#b26a00")

_ss = getSampleStyleSheet()
H1 = ParagraphStyle("h1", parent=_ss["Heading1"], fontName="Helvetica-Bold", fontSize=16, leading=19, textColor=INK, spaceAfter=4)
H2 = ParagraphStyle("h2", parent=_ss["Heading2"], fontName="Helvetica-Bold", fontSize=11.5, leading=14, textColor=ACCENT,
                    spaceBefore=8, spaceAfter=3)
P = ParagraphStyle("p", parent=_ss["BodyText"], fontName="Helvetica", fontSize=8.6, leading=11, textColor=INK, alignment=TA_LEFT)
SM = ParagraphStyle("sm", parent=P, fontSize=7.2, leading=9, textColor=MUTED)
CELL = ParagraphStyle("cell", parent=P, fontSize=7.2, leading=8.8)
CELLB = ParagraphStyle("cellb", parent=CELL, fontName="Helvetica-Bold")


def _esc(s):
    return str(s if s is not None else "-").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _n(v, d=0):
    if v is None:
        return "-"
    try:
        return f"{v:,.{d}f}"
    except (TypeError, ValueError):
        return str(v)


def _m(v, d=1):
    return "-" if v is None else f"{v / 1e6:,.{d}f}"


def _pct(v, d=1):
    return "-" if v is None else f"{v * 100:.{d}f}%"


def _table(rows, widths, header=True, font=7.2, zebra=True):
    data = [[Paragraph(_esc(c) if not isinstance(c, Paragraph) else c.text, CELLB if (header and i == 0) else CELL)
             if not isinstance(c, Paragraph) else c for c in r] for i, r in enumerate(rows)]
    t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    st = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, 0), 0.6, INK),
          ("LINEBELOW", (0, 1), (-1, -1), 0.25, LINE), ("LEFTPADDING", (0, 0), (-1, -1), 3),
          ("RIGHTPADDING", (0, 0), (-1, -1), 3), ("TOPPADDING", (0, 0), (-1, -1), 1.6), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.6)]
    if zebra:
        for i in range(2, len(data), 2):
            st.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#f3f5f8")))
    t.setStyle(TableStyle(st))
    return t


def _fig(fig, w_mm=170, h_mm=None):
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=170, bbox_inches="tight")
    plt.close(fig)
    buf.seek(0)
    img = Image(buf)
    r = img.imageHeight / img.imageWidth
    img.drawWidth = w_mm * mm
    img.drawHeight = (h_mm * mm) if h_mm else w_mm * mm * r
    return img


def _style_ax(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.tick_params(labelsize=7)
    ax.grid(axis="x", color="#e3e7ec", lw=0.6)
    ax.set_axisbelow(True)


# ------------------------------------------------------------------ charts
def chart_cashflow(rows):
    yrs = [r["year"] for r in rows]
    cf = [r["cash_flow"] / 1e6 for r in rows]
    cum = [r["cumulative"] / 1e6 for r in rows]
    dc = [r["discounted_cumulative"] / 1e6 for r in rows]
    fig, ax = plt.subplots(figsize=(7.2, 2.6))
    ax.bar(yrs, cf, color=["#c0392b" if v < 0 else "#2e7d5b" for v in cf], width=0.7, label="annual cash flow")
    ax.plot(yrs, cum, color="#1f5fa8", lw=1.6, label="cumulative")
    ax.plot(yrs, dc, color="#1f5fa8", lw=1.2, ls="--", label="discounted cumulative (WACC)")
    ax.axhline(0, color="#333", lw=0.6)
    ax.set_xlabel("year", fontsize=7)
    ax.set_ylabel("USD million", fontsize=7)
    _style_ax(ax)
    ax.grid(axis="y", color="#e3e7ec", lw=0.6)
    ax.legend(fontsize=6.5, frameon=False, ncol=3, loc="upper left")
    return fig


def chart_tornado(t, metric="npv"):
    rows = [r for r in t["rows"] if not (metric == "irr" and r["key"] == "plant.wacc")][:10][::-1]
    base = t["base_npv_usd"] / 1e6 if metric == "npv" else (t["base_irr"] or 0) * 100
    lo = [(r["npv_low"] / 1e6 if metric == "npv" else (r["irr_low"] or 0) * 100) for r in rows]
    hi = [(r["npv_high"] / 1e6 if metric == "npv" else (r["irr_high"] or 0) * 100) for r in rows]
    fig, ax = plt.subplots(figsize=(7.2, 0.28 * len(rows) + 0.7))
    y = range(len(rows))
    ax.barh(y, [l - base for l in lo], left=base, color="#7fb3e0", label="input -20%")
    ax.barh(y, [h - base for h in hi], left=base, color="#e3a64a", label="input +20%")
    ax.axvline(base, color="#333", lw=0.8)
    ax.set_yticks(list(y))
    ax.set_yticklabels([r["input"] for r in rows], fontsize=7)
    ax.set_xlabel("NPV at WACC, USD million" if metric == "npv" else "IRR, %", fontsize=7)
    _style_ax(ax)
    ax.legend(fontsize=6.5, frameon=False, loc="lower right")
    return fig


def chart_sites(cmp, unit, metric):
    rows = cmp["rows"][::-1]
    vals = [r[metric] for r in rows]
    fig, ax = plt.subplots(figsize=(7.2, 0.3 * len(rows) + 0.6))
    ax.barh([r["site"].split(" (")[0] for r in rows], vals,
            color=["#1f5fa8" if r.get("selected") else "#9db4cc" for r in rows])
    for i, v in enumerate(vals):
        ax.text(v, i, f" {v:,.0f}", va="center", fontsize=6.5)
    lo = min(vals)
    ax.set_xlim(lo * 0.9, max(vals) * 1.08)
    ax.set_xlabel(("break-even price, " if metric == "breakeven_price" else "levelised cost, ") + unit, fontsize=7)
    _style_ax(ax)
    ax.tick_params(axis="y", labelsize=7)
    return fig


def chart_scenarios(sc):
    rows = sc["rows"]
    fig, ax = plt.subplots(figsize=(7.2, 0.32 * len(rows) + 0.6))
    labels = [(r.get("case") or r["id"]).capitalize() for r in rows][::-1]
    vals = [(r["npv_usd"] or 0) / 1e6 for r in rows][::-1]
    ax.barh(labels, vals, color=["#2e7d5b" if v >= 0 else "#c0392b" for v in vals])
    ax.axvline(0, color="#333", lw=0.6)
    for i, v in enumerate(vals):
        ax.text(v, i, f" {v:,.0f}", va="center", fontsize=6.5)
    ax.set_xlabel("NPV at WACC at the realistic selling price, USD million", fontsize=7)
    _style_ax(ax)
    return fig


# ------------------------------------------------------------------ report
def kpis(r):
    """The Section 3 indicators, read from one adapter.evaluate result. Returns [(name, value, note)]."""
    p = r["profitability"] or {}
    pr = r["pricing"] or {}
    e = r["economics"] or {}
    tpc = e.get("total_product_cost") or {}
    items = tpc.get("items") or []
    P = r["production"]["product_t_yr"]
    var = sum(i["usd_yr"] for i in items if i["key"] in ("raw_materials", "utilities"))
    fixed = sum(i["usd_yr"] for i in items if i["key"] not in ("raw_materials", "utilities", "depreciation"))
    inc = e.get("income") or {}
    ops = [x for x in p.get("cash_flows") or [] if x["phase"] == "operation"]
    np_avg = (sum(x["revenue"] - x["opex"] - x["depreciation"] - x["tax"] for x in ops) / len(ops)) if ops else None
    u = r["unit"]
    return [
        ("Total capital investment (TCI)", "USD " + _m(p.get("tci_usd")) + " M",
         f"FCI {_m(p.get('fci_usd'))} M (incl. duty / site infrastructure / non-recoverable VAT if any) + working capital {_m(p.get('working_capital_usd'))} M"),
        ("Annual variable operating cost", "USD " + _m(var) + " M/yr", "raw materials + utilities at design output"),
        ("Annual fixed operating cost", "USD " + _m(fixed) + " M/yr", "every other total-product-cost line except depreciation"),
        ("Annual revenue", "USD " + _m(p.get("annual_revenue_usd")) + " M/yr", f"{_n(P)} t/yr x {_n(p.get('price'), 2)} {u}"),
        ("Net profit", "USD " + _m(inc.get("net_profit")) + " M/yr",
         f"steady state in a depreciation year; lifetime average {_m(np_avg)} M/yr (after holiday, tax, depreciation)"),
        ("Unit production cost", f"{_n(r['lcox'], 1)} {u}",
         f"levelised (capital recovery at WACC + O&M + feed); total product cost {_n(tpc.get('total', 0) / P if P else None, 1)} {u}"),
        ("Minimum selling price (MSP)", f"{_n(pr.get('breakeven_price'), 1)} {u}", "after-tax NPV = 0 at the WACC, full cost basis"),
        ("Selling price used", f"{_n(p.get('price'), 2)} {u}", pr.get("margin_definition", "")),
        ("Net present value (NPV)", "USD " + _m(p.get("npv_usd")) + " M", f"at WACC {_pct(p.get('assumptions', {}).get('plant.wacc'))}; at MARR {_m(p.get('npv_marr_usd'))} M"),
        ("Internal rate of return (IRR)", _pct(p.get("irr")), f"MARR {_pct(p.get('marr'))}: {p.get('marr_decision') or '-'}"),
        ("Return on investment (ROI)", _pct(p.get("roi")), "average net profit / TCI"),
        ("Simple payback", (_n(p.get("payback_yr"), 1) + " yr") if p.get("payback_yr") is not None else "never", "years after start-up"),
        ("Discounted payback", (_n(p.get("discounted_payback_yr"), 1) + " yr") if p.get("discounted_payback_yr") is not None else "never", "at the WACC"),
        ("Break-even production capacity", _pct(p.get("breakeven_operating_rate")),
         f"{_n(p.get('breakeven_output_t_yr'))} t/yr (fixed charges incl. capital recovery / unit margin)"),
        ("Market verdict", (r.get("market_verdict") or {}).get("label", "-"), (r.get("market_verdict") or {}).get("reason", "")),
    ]


def build(config):
    res = adapter.evaluate(config)
    cfg = res["config"]
    cmp = adapter.compare_sites(config)
    sc = adapter.scenarios(config)
    u = res["unit"]
    p = res["profitability"] or {}
    pr = res["pricing"] or {}
    loc = res.get("location") or {}
    fin = p.get("financing") or {}
    op = res.get("operating") or {}
    now = _dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    ref = hashlib.sha1(json.dumps(cfg, sort_keys=True).encode()).hexdigest()[:10]
    name = res["process"]["name"]
    story = []

    story.append(Paragraph(f"Preliminary feasibility report: {_esc(name)} plant, {_esc(res['site']['name'])}", H1))
    story.append(Paragraph(f"Feasibility Desk (CHPE5412, SQU), engine v{_esc(res['engine_version'])}. Generated {now}; run reference {ref}. "
                           "A screening-level (AACE Class 5) estimate for an investor deciding whether to fund a detailed study. "
                           "Not investment advice. Currency USD (OMR converted at the fixed peg 2.6008 USD/OMR).", SM))

    # 1 project specification
    story.append(Paragraph("1. Project specification and inputs", H2))
    spec = [["Item", "Value", "Note"],
            ["Product", f"{name} ({res['process']['formula']})", res["process"].get("chain", "")],
            ["Design capacity", f"{_n(cfg['capacity_tpa'])} t/yr", "annual design output"],
            ["Operating hours", (_n(op.get("hours")) + " h/yr") if op.get("hours") else "from the hourly simulation",
             op.get("basis_hours_src", "")],
            ["Capacity utilisation", _pct(op.get("utilisation"), 0), "of design output from year 2; year 1 at the ramp fraction"],
            ["Location", res["site"]["name"], f"{loc.get('zone', '-')}; regime: {loc.get('regime', 'no location data')}"],
            ["Project life / construction", f"{_n(p.get('assumptions', {}).get('plant.life_yr'))} yr / {_n(p.get('assumptions', {}).get('finance.construction_yr'))} yr",
             "CHPE5412 ch.6 cash-flow convention"],
            ["Discount rate (WACC) / MARR", f"{_pct(p.get('assumptions', {}).get('plant.wacc'), 2)} / {_pct(p.get('marr'))}", "real, after tax"],
            ["Selling price rule", f"break-even + {_pct(cfg['margin'], 0)} margin", "the price is never below break-even"],
            ["Sales / input VAT", f"{cfg['taxes'].get('sales')} / {'recoverable' if cfg['taxes'].get('input_vat_recoverable', True) else 'not recoverable'}", ""],
            ["Changed inputs", ", ".join(f"{c['label']} = {c['value']:g}" for c in res.get("changed_inputs") or []) or "none (all defaults)", ""]]
    story.append(_table(spec, [42 * mm, 55 * mm, 83 * mm]))

    # 2 KPIs
    story.append(Paragraph("2. Economic performance indicators", H2))
    story.append(_table([["Indicator", "Value", "Basis"]] + [list(k) for k in kpis(res)], [50 * mm, 38 * mm, 92 * mm]))
    if res.get("illustrative"):
        story.append(Paragraph("ILLUSTRATIVE ONLY: the CAPEX basis of this product is a placeholder.", ParagraphStyle("w", parent=P, textColor=FLAG)))

    # 3 cash flows
    story.append(CondPageBreak(55 * mm))
    story.append(Paragraph("3. Annual and cumulative cash flows", H2))
    rows = p.get("cash_flows") or []
    if rows:
        story.append(_fig(chart_cashflow(rows)))
        cft = [["Year", "Phase", "Capex+WC", "Revenue", "Opex", "Depr.", "Tax", "Cash flow", "Cumulative", "Disc. cum."]]
        for x in rows:
            cft.append([x["year"], x["phase"], _m(x.get("capex", 0) + x.get("wc", 0)), _m(x["revenue"]), _m(x["opex"]),
                        _m(x["depreciation"]), _m(x["tax"]), _m(x["cash_flow"]), _m(x["cumulative"]), _m(x["discounted_cumulative"])])
        story.append(Paragraph("USD million, constant (real) dollars; full total-product-cost basis.", SM))
        story.append(_table(cft, [11 * mm, 20 * mm] + [18.6 * mm] * 8, font=6.5))

    # 4 costs
    story.append(CondPageBreak(55 * mm))
    story.append(Paragraph("4. Capital and operating costs", H2))
    tpc = (res.get("economics") or {}).get("total_product_cost") or {}
    trows = [["Total product cost line", "USD M/yr", "Basis"]] + [[i["label"], _m(i["usd_yr"], 2), i["basis"]] for i in tpc.get("items") or []]
    trows.append(["Total product cost", _m(tpc.get("total"), 1), "incl. depreciation (straight line)"])
    story.append(_table(trows, [62 * mm, 18 * mm, 100 * mm]))
    cb = res.get("capex_basis") or {}
    if cb:
        story.append(Paragraph(f"CAPEX basis: {_esc(cb.get('equation', ''))}; {_esc(cb.get('src', ''))}", SM))

    # 5 location
    story.append(PageBreak())
    story.append(Paragraph("5. Location: site conditions, incentives and comparison", H2))
    if loc:
        lrows = [["Item", "Value", "Status", "Source (checked " + str((loc.get('items') or [{}])[0].get('accessed') or '-') + ")"]]
        for it in (loc.get("items") or []) + [loc["incentives"]["cit_holiday"], loc["incentives"]["customs"], loc["incentives"]["vat"]]:
            v = it.get("v")
            vv = ("yes" if v else "no") if isinstance(v, bool) else (f"{v:g} {it.get('unit') or ''}" if v is not None else "-")
            lrows.append([it["label"], vv, it.get("status"), (it.get("src") or "")[:260] + (" " + it["url"] if it.get("url") else "")])
        story.append(_table(lrows, [40 * mm, 26 * mm, 18 * mm, 96 * mm]))
        if loc.get("missing"):
            story.append(Paragraph("Not published, so NOT costed at this site: " + _esc(", ".join(loc["missing"])) + ".", SM))
    metric = cmp.get("rank_by") or "lcox"
    crow = [["Site", "Regime", "Holiday", "Land USD M/yr", "Lev. cost", "Break-even", "Data gaps"]]
    for x in cmp["rows"]:
        crow.append([x["site"], x.get("regime_short") or x.get("regime") or "-", f"{x['cit_holiday_yr']} yr" if x.get("cit_holiday_yr") else "none",
                     _m(x.get("land_usd_yr"), 2) if x.get("land_usd_yr") else "not costed", _n(x["lcox"]), _n(x.get("breakeven_price")),
                     ", ".join(x.get("missing") or []) or "none"])
    story.append(_fig(chart_sites(cmp, u, "breakeven_price" if cmp["rows"][0].get("breakeven_price") is not None else "lcox"), 165))
    story.append(_table(crow, [36 * mm, 28 * mm, 14 * mm, 18 * mm, 16 * mm, 18 * mm, 50 * mm]))
    story.append(Paragraph(_esc(cmp.get("note") or "Each site's own design (Power-to-X) or tariffs, land and incentives; "
                                                  "ranked by " + metric.replace("_", " ") + "."), SM))

    # 6 taxes + financing
    story.append(CondPageBreak(55 * mm))
    story.append(Paragraph("6. Taxes, incentives and financing", H2))
    tx = [["Tax", "Rate", "How it is counted", "USD M/yr", "USD M once"]]
    for t in pr.get("taxes") or []:
        tx.append([t["tax"], _pct(t["rate"]) if t.get("rate") is not None else "-", t["treatment"], _m(t.get("usd_yr"), 2), _m(t.get("usd_once"), 2)])
    story.append(_table(tx, [40 * mm, 12 * mm, 96 * mm, 16 * mm, 16 * mm]))
    story.append(Paragraph(_esc((pr.get("tax_method") or {}).get("banner", "")), SM))
    if fin:
        frows = [["Financing item", "Value"],
                 ["Debt / equity", f"{_pct(fin['debt_frac'], 0)} / {_pct(fin['equity_frac'], 0)}" + (" (debt share FLAGGED)" if fin.get("flagged") else "")],
                 ["Loan (incl. capitalised interest during construction)", "USD " + _m(fin["loan_usd"] + fin["idc_usd"]) + " M"],
                 ["Interest rate", f"{_pct(fin['kd_nominal'], 2)} nominal = {_pct(fin['kd_real'], 2)} real; {fin['repayment'].replace('_', ' ')} over {fin['tenor_yr']} yr, grace {fin['grace_yr']} yr"],
                 ["Cost of equity / WACC check", f"{_pct(fin['ke'])} ({fin['mode']}); E·ke + D·kd(1-t) = {_pct(fin['check'], 2)} vs WACC {_pct(fin['wacc'], 2)}"],
                 ["Interest tax shield", "USD " + _m(fin["tax_shield_usd"]) + f" M (PV {_m(fin['tax_shield_pv_usd'])} M)"],
                 ["Equity IRR / project IRR", f"{_pct(fin['equity_irr'])} / {_pct(fin['project_irr'])}"],
                 ["Equity NPV at ke / project NPV at WACC", f"USD {_m(fin['equity_npv_usd'])} M / USD {_m(fin['project_npv_usd'])} M"],
                 ["Lowest / average DSCR", f"{_n(fin['min_dscr'], 2)} / {_n(fin['avg_dscr'], 2)}"]]
        story.append(_table(frows, [70 * mm, 110 * mm]))
        story.append(Paragraph(_esc(fin["method"]), SM))

    # 7 scenarios + sensitivity
    story.append(PageBreak())
    story.append(Paragraph("7. Scenarios (optimistic, realistic, pessimistic)", H2))
    srow = [["Scenario", "Lev. cost", "Break-even", "NPV, USD M", "IRR", "NPV at market, USD M", "Sources"]]
    for x in sc["rows"]:
        am = x.get("at_market") or {}
        srow.append([x["label"], _n(x["lcox"]), _n(x["breakeven_price"]), _m(x["npv_usd"], 0), _pct(x["irr"]),
                     _m(am.get("npv_usd"), 0) if am else "-", (x.get("src") or "")[:160]])
    story.append(_fig(chart_scenarios(sc), 160))
    story.append(_table(srow, [44 * mm, 15 * mm, 17 * mm, 17 * mm, 12 * mm, 20 * mm, 55 * mm]))
    story.append(Paragraph(f"Every row sold at the realistic case's price ({_n(sc.get('price'), 2)} {u}) so NPV and IRR rank the scenarios.", SM))
    story.append(CondPageBreak(55 * mm))
    story.append(Paragraph("8. Sensitivity", H2))
    nt = res.get("npv_tornado")
    if nt:
        story.append(_fig(chart_tornado(nt, "npv"), 165))
        story.append(Paragraph(_esc(nt["basis"]), SM))
        story.append(_table([["Input (+/-20%)", "NPV low, USD M", "NPV high, USD M", "IRR low", "IRR high"]] +
                            [[x["input"], _m(x["npv_low"], 0), _m(x["npv_high"], 0), _pct(x["irr_low"]), _pct(x["irr_high"])] for x in nt["rows"]],
                            [62 * mm, 28 * mm, 28 * mm, 22 * mm, 22 * mm]))
    t = res.get("tornado")
    if t:
        story.append(Paragraph(f"Levelised-cost tornado ({u}): " + "; ".join(f"{_esc(x['input'])} {x['low']:,.0f} to {x['high']:,.0f}" for x in t["rows"][:8]) + ".", SM))

    # 9 assumptions + sources
    story.append(PageBreak())
    story.append(Paragraph("9. Assumptions and sources", H2))
    params = adapter.parameters(cfg["process"])
    arows = [["Input", "Value", "Unit", "Source"]]
    for q in params:
        v = cfg["overrides"].get(q["key"], q["value"])
        arows.append([("[unverified] " if q["placeholder"] else "") + q["label"], f"{v:g}" if isinstance(v, (int, float)) else str(v),
                      q["unit"], (q["src"] or "")[:300]])
    story.append(_table(arows, [44 * mm, 16 * mm, 24 * mm, 96 * mm]))
    vi = res.get("variable_items") or {}
    if vi:
        rm = [["Raw material / utility", "Per t", "Price", "Source"]]
        for g in ("raw_materials", "utilities", "byproducts"):
            for i in vi.get(g) or []:
                rm.append([("[unverified] " if i["flagged"] else "") + i["name"], f"{i['qty_per_t']:g} {i['unit']}",
                           f"{i['price']:.4g} {i['price_unit']}", (i["qty_src"] + " | " + i["price_src"])[:320]])
        story.append(_table(rm, [40 * mm, 22 * mm, 24 * mm, 94 * mm]))
    fl = res.get("flagged_inputs") or []
    story.append(Paragraph(f"Inputs with no verified source ({len(fl)}): " + _esc(", ".join(adapter.label(k) for k in fl)) + ".", SM))

    # 10 limitations
    story.append(CondPageBreak(55 * mm))
    story.append(Paragraph("10. Limitations and uncertainties", H2))
    lim = list(res.get("limitations") or []) + [w for w in res.get("warnings") or [] if "Location data" in w]
    for l in lim:
        story.append(Paragraph("- " + _esc(l), P))
    story.append(Spacer(1, 4))
    story.append(Paragraph("All numbers in this report are computed by the deterministic engine; no AI model wrote or changed any "
                           "figure. The engine's arithmetic was checked independently by hand (verification/hand_check.xlsx). "
                           "The data sources are listed with the date they were checked; values marked [unverified] or "
                           "'not published' are flagged, not guessed.", SM))

    buf = io.BytesIO()

    def footer(c, d):
        c.saveState()
        c.setFont("Helvetica", 6.5)
        c.setFillColor(MUTED)
        c.drawString(15 * mm, 8 * mm, f"Feasibility Desk preliminary report - {name}, {res['site']['name']} - ref {ref}")
        c.drawRightString(195 * mm, 8 * mm, f"page {d.page}")
        c.restoreState()

    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=13 * mm, bottomMargin=14 * mm,
                            title=f"Preliminary feasibility report - {name}", author="Feasibility Desk (CHPE5412)")
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    fn = f"feasibility-{cfg['process']}-{res['site']['name'].split(' (')[0].lower().replace(' ', '-')}-{ref}.pdf"
    return buf.getvalue(), fn
