# -*- coding: utf-8 -*-
"""Rank Oman sites by optimised LCOx; write results/ (results.json, summary.md, figures/).

    python run.py                          # all sites, green ammonia, battery night power
    python run.py --site Duqm --mode grid  # one site (substring), grid night power
    python run.py --process green_hydrogen
    python run.py --years 2019 2020 2021 2022 2023   # inter-annual spread (optimum per year)
"""
import argparse
import json
import os

import feasibility as F
import figures

OUT = os.path.join(F.HERE, "results")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default="")
    ap.add_argument("--process", default="green_ammonia")
    ap.add_argument("--mode", default="battery", choices=["battery", "grid", "ideal"])
    ap.add_argument("--year", type=int, default=F.DEFAULT_YEAR)
    ap.add_argument("--years", type=int, nargs="*", help="also report LCOx for these years")
    ap.add_argument("--no-figs", action="store_true")
    args = ap.parse_args()

    names = [n for n in F.list_sites() if args.site.lower() in n.lower()]
    cfg = F.default_config(args.process)
    cfg["night_power"] = {"mode": args.mode}
    cfg["year"] = args.year
    results = F.compare_sites(cfg, names)
    bad = [r for r in results if not r["ok"]]
    if bad:
        raise SystemExit(f"engine error: {bad[0]['error']}")

    modes = {}
    for m in ("ideal", "grid", "battery"):
        if m == args.mode:
            continue
        c = dict(cfg, night_power={"mode": m}, sensitivity=False)
        modes[m] = {r["site"]["name"]: r["lcox"]["value"] for r in F.compare_sites(c, names)}

    years = {}
    for y in args.years or []:
        c = dict(cfg, year=y, sensitivity=False)
        years[y] = {r["site"]["name"]: r["lcox"]["value"] for r in F.compare_sites(c, names)}

    os.makedirs(OUT, exist_ok=True)
    unit = results[0]["lcox"]["unit"]
    lines = [f"# {results[0]['process']} in Oman - site screening (engine {F.VERSION})", "",
             f"NASA POWER hourly {args.year}, 8760 h; night power for the loop: **{args.mode}**; "
             f"wind scaled to Global Wind Atlas where available.", "",
             f"| Rank | Site | LCOx {unit} | PV MW/GW EL | Wind MW/GW EL | Battery MWh | H2 buffer t | EL CF | Loop CF | Curtailed | Verdict |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for i, r in enumerate(results, 1):
        d, p = r["design"], r["production"]
        lines.append(f"| {i} | {r['site']['name']} | {r['lcox']['value']:.0f} | {d['pv_mw']:.0f} | {d['wind_mw']:.0f} | "
                     f"{d['battery_mwh']:.0f} | {d['h2_buffer_t']:.0f} | {p['el_cf']:.0%} | "
                     f"{(p['synth_cf'] or 0):.0%} | {p['curtail_frac']:.0%} | {r['benchmark'].get('verdict', '-')} |")
    if modes:
        lines += ["", "Night-power option (same sites, re-optimised):", "",
                  "| Site | " + " | ".join([args.mode] + list(modes)) + " |", "|---" * (len(modes) + 2) + "|"]
        for r in results:
            n = r["site"]["name"]
            lines.append(f"| {n} | {r['lcox']['value']:.0f} | " + " | ".join(f"{modes[m][n]:.0f}" for m in modes) + " |")
    if years:
        lines += ["", "Inter-annual spread (optimum re-found each year):", "",
                  "| Site | " + " | ".join(str(y) for y in years) + " |", "|---" * (len(years) + 1) + "|"]
        for r in results:
            n = r["site"]["name"]
            lines.append(f"| {n} | " + " | ".join(f"{years[y][n]:.0f}" for y in years) + " |")
    for r in results:
        d = r["design"]
        lines += ["", f"## {r['site']['name']}", "",
                  "Cost breakdown (" + unit + "): " + ", ".join(f"{k} {v:.0f}" for k, v in r["breakdown_per_unit"].items() if abs(v) >= 0.5),
                  f"Output per GW electrolyser: {r['production']['product_t_yr']:,.0f} t/yr; capex USD {r['capex_total_usd']/1e9:.2f} bn; "
                  f"wind mean at 100 m used {r['data_source']['ws100_used_mean_ms']} m/s (NASA {r['data_source']['nasa_ws100_mean_ms']}, scale {r['data_source']['wind_scale']})",
                  "", f"Sensitivity (+/-{r['sensitivity']['swing']:.0%}, fixed design):", ""]
        lines += [f"- {t['input']}: {t['low']:.0f} to {t['high']:.0f}" for t in r["sensitivity"]["rows"]]
        if r["warnings"]:
            lines += ["", "Warnings: " + "; ".join(r["warnings"])]
    fl = results[0]["flagged_inputs"]
    lines += ["", f"**Flagged (unsourced) inputs ({len(fl)}):** " + (", ".join(fl) or "none"),
              "", "Limitations: one weather year per run (see inter-annual table); NASA POWER is ~0.5 deg "
              "reanalysis (Salalah and Thumrait share a solar cell); no ramp limits on the loop; no export "
              "logistics; no electrolyser efficiency degradation; synthesis loop sized for full H2 conversion."]

    figs = {}
    if not args.no_figs and len(results) > 1:
        best = results[0]
        figs["monthly_h2"] = figures.monthly_h2(results)
        figs["cost_waterfall"] = figures.cost_waterfall(best)
        figs["tornado"] = figures.tornado(best)
        figs["site_comparison"] = figures.site_comparison(results)
        rh, hh = F.hourly(dict(cfg, site=best["site"]["name"], sensitivity=False))
        if hh:
            figs["dispatch_week"] = figures.dispatch_week(rh, hh)
        lines += ["", "Figures: " + ", ".join(os.path.relpath(p, OUT) for p in figs.values())]

    with open(os.path.join(OUT, "summary.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    with open(os.path.join(OUT, "results.json"), "w", encoding="utf-8") as f:
        json.dump({"sites": results, "night_modes": modes, "years": {str(k): v for k, v in years.items()},
                   "figures": figs}, f, indent=1)
    print("\n".join(lines[:6 + len(results)]))
    if modes:
        print("\n".join(lines[6 + len(results):6 + len(results) + 4 + len(results)]))
    print(f"\nwrote {OUT}")


if __name__ == "__main__":
    main()
