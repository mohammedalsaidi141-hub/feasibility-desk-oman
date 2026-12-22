# -*- coding: utf-8 -*-
"""Report-quality figures (matplotlib, PNG 200 dpi + PDF) from engine results.

    python figures.py                  # uses results/results.json written by run.py
Functions take results dicts from feasibility.evaluate(), so the UI can reuse them.
"""
import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt   # noqa: E402
import numpy as np                # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "results", "figures")

# Validated categorical order (dataviz reference palette, light mode), fixed per entity.
SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#4a3aa7", "#e34948"]
INK, INK2, MUTED, GRID, AXIS = "#0b0b0b", "#52514e", "#898781", "#e1e0d9", "#c3c2b7"
UP, DOWN = "#e34948", "#2a78d6"     # tornado: cost up (red) / cost down (blue)

plt.rcParams.update({
    "font.family": ["Segoe UI", "DejaVu Sans"], "font.size": 9.5,
    "axes.edgecolor": AXIS, "axes.labelcolor": INK2, "axes.titlecolor": INK,
    "axes.titlesize": 11, "axes.titleweight": "semibold", "axes.titlelocation": "left",
    "xtick.color": MUTED, "ytick.color": MUTED, "axes.grid": True, "grid.color": GRID,
    "grid.linewidth": 0.6, "axes.spines.top": False, "axes.spines.right": False,
    "axes.axisbelow": True, "figure.facecolor": "white", "savefig.bbox": "tight",
    "legend.frameon": False,
})


def _save(fig, name):
    os.makedirs(OUT, exist_ok=True)
    paths = []
    for ext in ("png", "pdf"):
        p = os.path.join(OUT, f"{name}.{ext}")
        fig.savefig(p, dpi=200)
        paths.append(p)
    plt.close(fig)
    return paths[0]


def _site_colors(results):
    names = sorted(r["site"]["name"] for r in results)       # fixed by name, not rank
    return {n: SERIES[i % len(SERIES)] for i, n in enumerate(names)}


def monthly_h2(results, name="fig_monthly_h2"):
    """Monthly H2 output per GW of electrolyser, one line per site (Khareef effect)."""
    col = _site_colors(results)
    fig, axes = plt.subplots(3, 1, figsize=(7.2, 7.4), sharex=True,
                             gridspec_kw={"height_ratios": [1.6, 1, 1]})
    months = [m["month"] for m in results[0]["monthly"]]
    x = np.arange(12)
    panels = [("h2", "H$_2$, kt/month per GW$_{el}$", "(a) Hydrogen output at each site's cost-optimal design"),
              ("pv_cf", "PV capacity factor", "(b) Solar PV (single-axis tracking), monthly mean"),
              ("wind_cf", "Wind capacity factor", "(c) Wind (reference turbine, net of losses), monthly mean")]
    for ax, (key, ylab, title) in zip(axes, panels):
        ax.axvspan(4.5, 8.5, color="#f0efec", zorder=0, lw=0)
        for r in sorted(results, key=lambda r: r["site"]["name"]):
            scale = 1000.0 / r["design"]["el_mw"]
            if key == "h2":
                y = [m["h2_t"] * scale / 1000 for m in r["monthly"]]
                lab = f"{r['site']['name']}  (PV {r['design']['pv_mw']*scale/1000:.1f} / wind {r['design']['wind_mw']*scale/1000:.1f} GW per GW$_{{el}}$)"
            else:
                y = [m[key] for m in r["monthly"]]
                lab = None
            ax.plot(x, y, color=col[r["site"]["name"]], lw=2, marker="o", ms=3.5, label=lab)
        ax.set_ylabel(ylab)
        ax.set_ylim(bottom=0)
        ax.set_title(title, fontsize=10)
    axes[0].text(6.5, 0.03, "Khareef (Jun-Sep)", transform=axes[0].get_xaxis_transform(),
                 ha="center", va="bottom", color=MUTED, fontsize=8.5)
    axes[-1].set_xticks(x, months)
    axes[0].legend(loc="lower left", fontsize=7.8, ncol=2, bbox_to_anchor=(0, 1.13))
    fig.tight_layout()
    return _save(fig, name)


def cost_waterfall(r, name="fig_cost_waterfall"):
    """Cost build-up to the LCOx for one result."""
    items = [(k, v) for k, v in r["breakdown_per_unit"].items() if abs(v) >= 0.5]
    items.sort(key=lambda kv: -kv[1])
    fig, ax = plt.subplots(figsize=(7.2, 3.8))
    base = 0.0
    for i, (k, v) in enumerate(items):
        ax.bar(i, v, bottom=base, color=SERIES[0], width=0.62, edgecolor="white", linewidth=1)
        ax.text(i, base + v + r["lcox"]["value"] * 0.012, f"{v:,.0f}", ha="center", va="bottom", fontsize=8, color=INK2)
        if i < len(items) - 1:
            ax.plot([i + 0.31, i + 0.69], [base + v] * 2, color=AXIS, lw=0.8)
        base += v
    n = len(items)
    ax.bar(n, base, color=INK, width=0.62)
    ax.text(n, base * 1.012, f"{base:,.0f}", ha="center", va="bottom", fontsize=8.5, color=INK, weight="semibold")
    ax.set_xticks(range(n + 1), [k for k, _ in items] + ["LCOH" if r["product"] == "H2" else "LCOA"],
                  rotation=30, ha="right")
    ax.set_ylabel(r["lcox"]["unit"])
    ax.set_title(f"Cost build-up - {r['site']['name']}, {r['night_power_mode']} night power")
    return _save(fig, name)


def tornado(r, name="fig_tornado"):
    s = r["sensitivity"]
    rows = list(reversed(s["rows"]))
    base = s["base"]
    fig, ax = plt.subplots(figsize=(7.2, 0.42 * len(rows) + 1.3))
    for i, row in enumerate(rows):
        lo, hi = row["low"], row["high"]
        for val, label in ((lo, "-"), (hi, "+")):
            c = UP if val > base else DOWN
            ax.barh(i, val - base, left=base, color=c, height=0.6, edgecolor="white", linewidth=1)
        ax.text(max(lo, hi) + base * 0.01, i, f"{min(lo,hi):,.0f} - {max(lo,hi):,.0f}", va="center", fontsize=8, color=INK2)
    ax.axvline(base, color=INK, lw=1)
    ax.set_yticks(range(len(rows)), [row["input"] for row in rows])
    ax.grid(axis="y", visible=False)
    ax.set_xlabel(f"{r['lcox']['unit']}  (base {base:,.0f}; each input -/+{s['swing']:.0%})")
    ax.set_title(f"Sensitivity - {r['site']['name']}")
    from matplotlib.patches import Patch
    ax.legend(handles=[Patch(color=UP, label="LCOA rises"), Patch(color=DOWN, label="LCOA falls")],
              loc="lower right", fontsize=8)
    return _save(fig, name)


def site_comparison(results, name="fig_site_comparison"):
    """Stacked LCOx per site (cost categories), with the published benchmark band."""
    rs = sorted(results, key=lambda r: r["lcox"]["value"])
    groups = {"Solar PV": ["PV"], "Wind": ["Wind"], "Electrolyser (incl. stacks)": ["Electrolyser", "Electrolyser stacks"],
              "Synthesis loop": ["Synthesis"], "H$_2$ buffer": ["H2 buffer"],
              "Battery / grid / water": ["Battery", "Grid power", "Water"]}
    fig, ax = plt.subplots(figsize=(7.2, 3.9))
    bm = rs[0].get("benchmark") or {}
    if bm:
        ax.axhspan(bm["low"], bm["high"], color="#f0efec", zorder=0, lw=0)
        ax.text(len(rs) - 0.55, bm["high"], "published band", ha="right", va="top", fontsize=8, color=MUTED)
    x = np.arange(len(rs))
    bottom = np.zeros(len(rs))
    for gi, (g, keys) in enumerate(groups.items()):
        vals = np.array([sum(r["breakdown_per_unit"].get(k, 0.0) for k in keys) for r in rs])
        if vals.max() < 0.5:
            continue
        ax.bar(x, vals, bottom=bottom, color=SERIES[gi], width=0.58, label=g, edgecolor="white", linewidth=1.5)
        bottom += vals
    for i, r in enumerate(rs):
        ax.text(i, bottom[i] * 1.01, f"{r['lcox']['value']:,.0f}", ha="center", va="bottom", fontsize=9, color=INK, weight="semibold")
    ax.set_xticks(x, [r["site"]["name"] for r in rs], fontsize=8.5)
    ax.set_ylabel(rs[0]["lcox"]["unit"])
    ax.set_title("Levelised cost of ammonia by site (cost-optimal design each)")
    ax.legend(ncol=3, fontsize=8, loc="upper center", bbox_to_anchor=(0.5, -0.12))
    return _save(fig, name)


def dispatch_week(r, hourly, start_day=196, name="fig_dispatch_week"):
    """One week of hourly operation: supply, electrolyser, loop load and buffer level."""
    prof, sim = hourly["prof"], hourly["sim"]
    h0, h1 = start_day * 24, start_day * 24 + 7 * 24
    t = np.arange(h1 - h0) / 24.0
    d = r["design"]
    pv = d["pv_mw"] * prof["pv"][h0:h1]
    wd = d["wind_mw"] * prof["wind"][h0:h1]
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(7.2, 4.8), sharex=True, gridspec_kw={"height_ratios": [2, 1]})
    a1.fill_between(t, 0, pv, color=SERIES[3], alpha=0.55, lw=0, label="PV output")
    a1.fill_between(t, pv, pv + wd, color=SERIES[0], alpha=0.55, lw=0, label="Wind output")
    a1.plot(t, sim["el"][h0:h1], color=INK, lw=1.4, label="Electrolyser input")
    a1.set_ylabel("MW")
    a1.legend(ncol=3, fontsize=8, loc="lower left", bbox_to_anchor=(0, 1.0))
    a1.set_title(f"A week of hourly operation - {r['site']['name']} (day {start_day}-{start_day+7})", pad=22)
    level = np.cumsum(sim["h2"] - sim["r"])
    level = level - level.min()
    a2.plot(t, level[h0:h1], color=SERIES[2], lw=2, label="H$_2$ buffer level")
    a2.plot(t, sim["r"][h0:h1] * 24, color=SERIES[1], lw=1.4, label="Loop H$_2$ draw (t/day rate)")
    a2.set_ylabel("t H$_2$")
    a2.set_xlabel("days")
    a2.set_ylim(0, max(level[h0:h1].max(), (sim["r"][h0:h1] * 24).max()) * 1.45)
    a2.legend(ncol=2, fontsize=8, loc="upper left")
    return _save(fig, name)


if __name__ == "__main__":
    with open(os.path.join(HERE, "results", "results.json"), encoding="utf-8") as f:
        res = json.load(f)
    results = res["sites"]
    best = min(results, key=lambda r: r["lcox"]["value"])
    print(monthly_h2(results))
    print(cost_waterfall(best))
    print(tornado(best))
    print(site_comparison(results))
