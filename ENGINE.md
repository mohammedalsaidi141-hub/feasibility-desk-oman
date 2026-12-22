# ENGINE.md - API contract for the feasibility engine (v0.3 + v0.4/v0.5/v0.6/v0.7 additions, all backward compatible)

`engine_version` stays "0.3.0" (the core contract did not break); v0.6 = new `economics` key, `sites_for`, 6 sites;
v0.7 = new `mech_design` key (ASME VIII-1 / B31.3 mechanical design).

Status: stable. Signatures and result keys below are implemented and tested (test_engine.py). UI/AI layers must call ONLY `feasibility.py`
(never `engine.py` internals, which may change).

The engine is deterministic: same config in -> same numbers out. No network at
evaluate() time once the NASA POWER cache exists (`data/nasa_power/`). No LLM inside.

## Entry points (module `feasibility`)

```python
import feasibility as F

F.list_processes()          # -> [{"id": "green_ammonia", "product": "NH3", "unit": "USD/t NH3", "label": ...}, ...]
F.list_sites()              # -> {"Duqm (Al Wusta)": {"lat": .., "lon": .., "note": ..}, ...}
F.default_config(process="green_ammonia", site="Duqm (Al Wusta)")   # -> config dict (edit + pass back)
F.assumptions(process="green_ammonia")  # -> {"pv.capex_usd_per_kw": {"v", "unit", "src", "year", "status"}, ...}
F.evaluate(config)          # -> results dict (below). Never raises on bad input: returns {"ok": False, "error": str}
F.compare_sites(config, sites=None)     # -> list of results dicts, sorted by LCOx ascending
F.price_options(process="green_ammonia")  # -> {"default": id|None, "options": [{"id","v","unit","label","src","year"}]}
F.list_scenarios()          # -> [{"id","label","overrides","price","process","src"}]  (assumptions.json "scenarios")
F.scenarios(config, ids=None)           # -> {"ok","design","note","rows":[{"id","label","lcox","unit","capex_total_usd",
                                        #     "verdict","price","price_label","npv_usd","irr","payback_yr","breakeven_price","src",
                                        #     "marr","npv_marr_usd","marr_decision"}]}   (marr keys: v0.5)
                                        #    base config evaluated first; each scenario re-runs THAT design. Never raises.
F.design_defaults()        # -> assumptions.json "design_checks" block (sourced defaults of the v0.4 checks)
F.design_checks(config=None, inputs=None, result=None, site_lcox=None, site_inputs=None)
                            # -> {"ok", "capacity", "capex_scaling", "balance", "constraints", "report_markdown",
                            #     ("site_matrix")}
                            #    v0.4 plant-design checks on one evaluated plant (pass result= to reuse an evaluate()).
                            #    inputs: nameplate_tpd, load_factor, ref_cost_usd, ref_capacity, new_capacity, exponent,
                            #    cepci_ref, cepci_new, fixed_opex_frac, basis_tpd, sim{mass_in,mass_out,h2,power_el,
                            #    power_loop,loop_heat}. v0.5: site_lcox {site: LCOx} adds "site_matrix" and the factor
                            #    table to the report map; site_inputs {"weights","scores"}. capex_scaling.engine/.scaled
                            #    also carry npv_marr_usd and marr_decision. Never raises.
# v0.5 additions (2026-11-11)
F.site_matrix(lcox_by_site=None, weights=None, scores=None, sites=None)
                            # -> {"ok", "factors": [{"id","label","weight","default_weight","computed"}],
                            #     "rows": [{"site","cells": [{"factor","score","default","user","why","facts","status"}],
                            #               "weighted_total","rank","lcoa_rank","lcox"}], "ranking": [site, ...],
                            #     "facts": [{"id","site","factor","fact","src","url","year","verified"}],
                            #     "unverified_facts", "flagged_cells", "method", "weights_src", "scale"}
                            #    Qualitative location matrix (assumptions.json "site_factors"). Scores 1-5 and weights are
                            #    judgements (editable); cell status "sourced" only if a verified fact backs it, else
                            #    "flagged"; the "lcoa" factor is computed: 5 - 4 (LCOA - min)/(max - min).
                            #    weighted_total = sum(w s)/sum(w). Never raises.
F.parse_simulation(data: bytes, filename, mapping=None)
                            # -> {"ok", "format": "template"|"workbook", "sheets", "items": [{"id","stream","kind",
                            #     "property","raw","unit","value","sheet","assumed_unit"}], "mapping": [{"key","label",
                            #     "kind","unit","items","value","status": auto|check|user|missing,"note"}],
                            #     "values": {key: value}, "warnings", "method"}
                            #    Reads an Aspen HYSYS workbook / stream-table export (.xlsx, .xls, .csv) or the template
                            #    CSV; values in kg/h (mass) and MW (energy), sign ignored. mapping {key: [item ids]}
                            #    overrides the automatic name-based mapping for those keys. `values` -> design_checks
                            #    inputs["sim"]. Never raises.
F.simulation_template()     # -> template CSV text (key, value, unit, description) for parse_simulation
# v0.6 additions (2026-11-16)
F.sites_for(process="green_ammonia")
                            # -> [site name, ...] candidate sites for the process (sites.json "process_sites"):
                            #    green_ammonia: Duqm, Salalah, Sohar, Sur, Thumrait, Masirah (all 6);
                            #    green_hydrogen: Duqm, Sohar, Thumrait, Salalah. Raises ValueError on unknown process.
                            #    compare_sites(config) with sites=None now uses sites_for(config process).
                            #    site_matrix(): sites without judged factor scores (Sohar, Sur today) are left out
                            #    by default and listed in the new key "not_scored"; their LCOx is not used in the
                            #    LCOA scaling.
```

## Config (all keys optional except none - defaults fill the rest)

```python
{
  "process": "green_ammonia",          # or "green_hydrogen" (H2 at the electrolyser outlet, no synthesis)
  "site": "Duqm (Al Wusta)",           # key of list_sites(), OR {"name": str, "lat": float, "lon": float}
  "year": 2023,                        # NASA POWER hourly year (2001-2024 cached on demand)
  "design": {                          # null/absent pv_mw or wind_mw -> the optimiser picks them
    "el_mw": 1000.0,                   # electrolyser size (model is ~linear in scale; 1 GW is the reference)
    "pv_mw": None,
    "wind_mw": None
  },
  "optimise": {"step": 0.1, "max_ratio": 3.0},   # grid search of PV and wind MW per MW electrolyser
  "night_power": {"mode": "battery"},  # "battery" | "grid" | "ideal" (v0.1 behaviour: loop power assumed buffered)
  "wind_correction": "gwa",            # "gwa" (scale NASA wind to Global Wind Atlas mean) | "none" | float factor
  "overrides": {"pv.capex_usd_per_kw": 550},     # any key from assumptions(); unknown keys -> warning, ignored
  "sensitivity": {"swing": 0.2},       # or False to skip (faster)
  "finance": {"price": None},          # None = process default price option (green_ammonia: "h2global_net"),
                                       # a number in USD per t product, or an option id; False = skip the DCF
  "uncertainty": {"n": 500, "seed": 42}, # Monte Carlo (10..20000 runs); False to skip
  "economics": {"depreciation": "straight_line",  # v0.6: "straight_line" | "macrs7" (cash_flow_table + income NPV)
                "o2_credit": False},              # v0.6: add the O2 by-product credit to revenue (price is flagged = 0)
                                                  # economics: False skips the block (result["economics"] = None)
  "mech_design": {"use_for_capex": False,         # v0.7: True = re-run with the H2 buffer unit cost from the ASME vessels
                  "overrides": {}},               # v0.7: {mech_design input: value}; False skips the block (None)
}
```

## Results dict (JSON-serialisable: only str / float / int / bool / list / dict)

```python
{
  "ok": True,
  "engine_version": "0.2.0",
  "process": "green_ammonia", "product": "NH3",
  "site": {"name", "lat", "lon"},
  "lcox": {"value": 812.3, "unit": "USD/t NH3"},
  "lcoh_usd_per_kg": 4.1,                          # H2 cost at electrolyser outlet share (info)
  "design": {"pv_mw", "wind_mw", "el_mw", "battery_mwh", "battery_mw",
             "synth_capacity_tpa", "h2_buffer_t"},
  "production": {"h2_t_yr", "product_t_yr", "el_cf", "pv_cf", "wind_cf",
                 "curtail_frac", "synth_cf", "synth_min_load_frac", "grid_mwh_yr", "grid_share"},
  "capex_usd": {"PV": .., "Wind": .., "Electrolyser": .., "Synthesis": .., "H2 buffer": .., "Battery": ..},
  "capex_total_usd": 3.1e9,
  "annual_usd": {... same keys + "Water", "Grid power"},
  "breakdown_per_unit": {... USD per t product, same keys},   # sums to lcox.value
  "opex": {"items_usd_yr": {"PV O&M", ..., "Water", "Grid power"}, "fixed_usd_yr", "variable_usd_yr", "total_usd_yr",
           "capital_charge_usd_yr", "replacements_annualised_usd_yr",   # opex + capital + replacements = sum(annual_usd)
           "replacements": [{"item", "year", "usd"}], "per_unit": {"opex", "capital"}},
  "capex_estimate": {"class": 5, "label", "methodology", "low_pct": [-30, -50], "high_pct": [30, 50],
                     "point_usd", "range_best_usd": [lo, hi], "range_worst_usd": [lo, hi], "src", "next_class"},
  "profitability": {"price", "price_option": {"id", "label", "src"}, "unit", "breakeven_price",   # price at NPV = 0
                    "npv_usd", "irr", "payback_yr", "discounted_payback_yr", "roi", "tci_usd", "fci_usd",
                    "marr", "marr_rule", "npv_marr_usd", "marr_decision": "accept"|"reject", "breakeven_price_marr",  # v0.5
                    "working_capital_usd", "annual_revenue_usd", "breakeven_output_t_yr", "breakeven_operating_rate",
                    "assumptions": {...}, "cash_flows": [{"year", "phase", "capex", "revenue", "opex", "depreciation",
                    "tax", "cash_flow", "cumulative", "discounted_cumulative", ("wc"), ("salvage")}]},
                    # price None (no sourced price, e.g. green_hydrogen) -> only breakeven_price is filled
  "economics": {...},          # v0.6 textbook economics block, see "Economics block (v0.6)" below; None if skipped
  "mech_design": {...},        # v0.7 ASME mechanical design, see "Mechanical design block (v0.7)" below; None if skipped
  "uncertainty": {"n", "seed", "method", "inputs": [{"key","low","mode","high","src","flagged"}], "flagged_ranges",
                  "lcox": {"p10","p50","p90","mean","min","max"}, "capex_usd": {...}, "histogram": {"counts","edges"},
                  "price", "npv_usd": {...}|None, "p_npv_positive", "p_in_band"},        # None if skipped
  "environment": {"water_m3_yr", "water_m3_per_t_product", "grid_co2_t_yr", "grey_reference_tco2_per_t",
                  "co2_avoided_t_yr", "items": [{"item", "value_t", "thresholds_t", "status", "note", "src"}]},
  "monthly": [{"month": "Jan", "h2_t", "pv_cf", "wind_cf", "el_cf", "curtail_frac"}, ... x12],
  "sensitivity": {"swing": 0.2, "base": 812.3,
                  "rows": [{"key", "input", "low", "high", "span"}, ...]},   # sorted by span desc; None if skipped
  "benchmark": {"low": .., "high": .., "unit": .., "src": .., "verdict": "pass" | "below_band" | "above_band"},
  "assumptions_used": {key: {"v", "unit", "src", "year", "status": "sourced"|"flagged"|"override"}},
  "flagged_inputs": ["pv.tracker_max_deg", ...],   # inputs without a verified source (8 as of v0.6) - say so in any report
  "data_source": {"resource": "NASA POWER hourly ...", "year": 2023, "hours": 8760, "wind_scale": 1.18},
  "warnings": [str, ...]
}
```

On failure: `{"ok": False, "error": "unknown site 'X'", "engine_version": "0.3.0"}`.

## Finance conventions (v0.3, `finance.py`)
- Cash flows follow the course deck (CHPE5412 ch.6): year 0 = start of construction, FCI spread evenly over
  `finance.construction_yr`; working capital (`finance.working_capital_frac` of TCI) invested at start-up and
  recovered in the last year; operation year 1 at `finance.first_year_capacity_frac`; straight-line
  depreciation over `finance.depreciation_yr`; tax = max(0, revenue - cash cost - depreciation) x
  `finance.tax_rate` (no loss carry-forward); stack/battery replacements in the year they fall due.
- **MARR (v0.5).** `finance.marr` (default 16%/yr, Peters Table 8-1, "new process technology", low end) is the
  investment hurdle: `npv_marr_usd` = the same cash flows discounted at MARR, `marr_decision` = accept if IRR >=
  MARR (NPV at MARR >= 0 when there is no IRR), `breakeven_price_marr` = price for NPV at MARR = 0. MARR never
  changes the LCOx, `npv_usd` or `breakeven_price`, which stay at WACC.
- Discounting at `plant.wacc` (real), to year 0. **Identity (tested):** with tax 0, construction 0, ramp 1,
  WC 0 and salvage 0, `breakeven_price == lcox.value` exactly.
- Break-even operating rate = (capital recovery + fixed O&M + annualised replacements) / ((price - variable
  cost per t) x design output); > 1 means the plant cannot break even at that price.
- Monte Carlo: triangular(low, current value, high) on the cost/finance inputs in `assumptions.json
  "uncertainty"`; the hourly dispatch is held at the base design (costs do not change the physics, except
  the loop/buffer trade-off, which is small). Seeded, so deterministic. Ranges without a source are listed in
  `uncertainty.flagged_ranges` and in `warnings`.
- CAPEX estimate class: AACE Class 5 (capacity-factored), +/-30..50% (Towler 2021 printed p.242).

## Economics block (v0.6, `economics.py`) - `result["economics"]`

Built from the same `eco` as the LCOx and the same cash flows as `profitability`. **It changes no existing
number** (LCOx, CAPEX, profitability, opex are identical with `economics: False`; tested). All money USD/yr at
full design output unless stated. Every factor is an `economics.*` input in `assumptions.json` (overridable).

```python
"economics": {
  "depreciation_method": "straight_line" | "macrs7",
  "total_product_cost": {
      "items": [{"key", "label", "group": "direct"|"fixed"|"overhead"|"general", "usd_yr", "basis", "src"}],
          # + "in_engine_lcox": bool (False = textbook item added on top of the engine cost basis)
          # keys: raw_materials (water), utilities (grid power), operating_labour, supervision, maintenance_process,
          # om_power_blocks, replacements, operating_supplies, lab_charges, royalties | depreciation, local_taxes,
          # insurance | plant_overhead | administration, distribution_selling, rnd
      "direct_production_usd_yr", "fixed_charges_usd_yr", "plant_overhead_usd_yr",
      "manufacturing_cost", "general_expenses", "total", "total_excl_depreciation",   # sum(items) == total
      "per_unit": {"total", "manufacturing_cost", "general_expenses"},                  # USD/t product
      "labour": {"n_np", "n_ol_per_shift", "positions", "operators", "wage_usd_yr", "col_usd_yr", "equation"},
      "fci_split": {"process_fci_usd", "power_fci_usd", "process_blocks", "power_blocks", "rule"},
      "engine_cash_cost_usd_yr", "added_over_engine_usd_yr",   # textbook items the engine's O&M does not carry
      "reconciliation": {"lcox_usd_per_t", "tpc_usd_per_t", "tpc_capital_recovery_basis_usd_per_t",
                         "ratio_tpc_to_lcox", "ratio_tpc_crf_to_lcox",
                         "lines": [{"line", "tpc_usd_yr", "lcox_usd_yr", "diff_usd_yr", "diff_usd_per_t"}],
                         "check", "note"},   # TPC - LCOx x output == sum(diff_usd_yr), tested
      "turton_com_d": {"value_usd_yr", "equation", "inputs": {"fci","c_ol","c_ut","c_wt","c_rm"},
                       "ratio_to_tpc_excl_dep", "src", "note"},
      "method"},
  "income": None | {                                  # None when there is no price (e.g. green_hydrogen default)
      "price", "product_t_yr", "sales_revenue_usd_yr", "by_product_credit_usd_yr", "total_revenue",
      "total_product_cost", "gross_profit", "tax_rate", "tax", "net_profit", "cash_flow_usd_yr",
      "cash_flow_table": [{"year", "phase", "capex", "wc", "salvage", "revenue", "tpc_cash", "depreciation",
                           "taxable_income", "tax", "net_profit", "cash_flow", "cumulative_cf",
                           "discounted_cf", "cumulative_discounted_cf"}],
      "cash_flow_table_basis", "npv_usd", "npv_matches_profitability",  # True for straight line, O2 off
      "npv_with_full_tpc_usd", "irr_with_full_tpc"},  # same DCF with all textbook TPC additions as cash costs
  "breakeven_chart": None | {
      "fixed_charges_usd_yr", "variable_cost_usd_per_t", "revenue_usd_per_t",
      "fixed_charges_parts": {"capital_recovery", "fixed_om", "replacements_annualised"},
      "capacity_t_yr", "breakeven_output_t_yr", "breakeven_operating_rate",   # == profitability.breakeven_*
      "series": [{"output_t_yr", "tr_usd_yr", "tc_usd_yr"}] x 21 (0 .. capacity),
      "basis", "textbook_tpc": {"fixed_usd_yr", "variable_usd_per_t", "breakeven_output_t_yr", "basis"}},
  "fci_breakdown": {
      "basis", "src", "isbl_osbl_src",
      "items": [{"item", "group": "direct"|"indirect", "pct_of_delivered_equipment", "frac_of_fci", "usd",
                 "scope": "ISBL"|"OSBL"|"indirect"}],               # sum(usd) == fci_usd
      "fci_usd", "direct_usd", "indirect_usd", "isbl_usd", "osbl_usd", "delivered_equipment_usd",
      "contingency": {"usd", "frac_of_fci", "frac_of_direct", "min_frac_of_direct", "min_src", "meets_minimum",
                      "inside_capex": True},
      "working_capital_usd", "working_capital_frac_of_tci", "working_capital_src", "tci_usd",   # == profitability
      "tci_matches_profitability", "startup_cost_usd", "startup_frac_fci", "startup_status", "startup_src",
      "tci_with_startup_usd", "note"},
  "o2_credit": {"enabled", "kg_o2_per_kg_h2": 7.936, "ratio_src", "o2_t_yr", "price_usd_per_t", "price_status",
                "price_src", "credit_usd_yr", "credit_usd_per_t_product", "note"},
  "metrics": None | {
      "npv_usd", "irr", "npv_marr_usd", "pv_investment_usd", "pv_inflows_usd", "pvr", "crf", "horizon_yr",
      "eaw_usd_yr", "eac_usd_yr",
      "depreciation": {"selected", "methods": {"straight_line"|"macrs7": {"npv_usd", "irr", "npv_marr_usd", "pvr",
                       "schedule"}}, "straight_line_src", "macrs7_src", "note"},
      "definitions": {"pvr", "eaw", "eac"}},
  "note"                                              # only when income/metrics are None
}
```

Conventions and decisions
- **TPC structure** = Peters (course Ch.6 slide 52): manufacturing cost (direct production + fixed charges +
  plant overhead) + general expenses. **Factors**: Sinnott 2005 Table 6.6 (supervision 20% OL, supplies 10%
  maintenance, lab 20-23% OL -> 21.5%, royalties 1% FCI, insurance 1% FCI, plant overhead 50% OL; local taxes 1-2%
  FCI -> 1.5%) and the Turton-style table reproduced in LibreTexts ch.6 (admin 0.177 COL + 0.009 FCI,
  distribution 0.11, R&D 0.05). **Peters Table 6-17 itself was not on file and is not cited.**
- **Scope of the chemical-plant factors (v0.6.1):** every %-of-FCI and %-of-maintenance factor (royalties, local
  taxes, insurance, supplies, admin FCI term) is applied **only to the process-section FCI** (electrolyser, synthesis
  loop incl. ASU, H2 buffer). PV, wind and battery carry only the engine's sourced all-in O&M (no double count).
  Distribution and R&D are fractions of the **process-section cash manufacturing cost** (all manufacturing items
  except depreciation and power-block O&M), **not of TPC**, so nothing compounds.
- **Maintenance = the engine's sourced fixed O&M** (process blocks and power blocks shown separately) + replacements
  averaged over the life. The labour / overhead / insurance / tax / royalty / general items are **additions**
  (`in_engine_lcox: false`). `npv_with_full_tpc_usd` shows their effect; LCOx does not include them.
- **Reconciliation**: TPC - LCOx x output = (depreciation FCI/7 - capital recovery FCI x CRF) + (undiscounted -
  annualised replacements) + the added textbook items; O&M, water and grid are identical. Tested exactly, and
  tested to sit in a band for 3 sites: on the capital-recovery basis 1.0-1.4 x LCOx (Sinnott p.261: overheads,
  R&D and sales add ~20-30% to direct production cost); in the depreciation-year view 1.0-2.0 x LCOx (1/7 vs
  CRF 0.090 on the capital share).
- **Operating labour**: N_OL = (6.29 + 31.7 P^2 + 0.23 N_np)^0.5 with P = 0 (Alkhayat-Gerrard, via LibreTexts),
  rounded up, x 4.5 operators per position, rounded up, x wage. N_np and the wage are **flagged** (judgement /
  no Oman source).
- **Depreciation in the TPC** = straight line FCI / `finance.depreciation_yr` (a depreciation-year view).
- **Income**: gross_profit = TR - TPC (TPC includes depreciation); tax = max(0, GP) x tax rate; net = GP - tax;
  cash_flow_usd_yr = net + depreciation.
- **cash_flow_table** = `finance.cash_flows` on the engine cost basis with the selected depreciation schedule and
  the O2 credit (if on). With straight line and O2 off, NPV == `profitability.npv_usd` (tested), rows == profitability
  rows. `net_profit = taxable_income - tax` (negative in loss years; tax is never negative, no loss carry-forward).
- **MACRS 7-yr**: IRS Pub 946 Table A-1 half-year (8 tax years). Because losses are not carried forward, write-off
  falling in the year-1 ramp loss is lost, so MACRS can give a LOWER NPV than straight line here. Oman tax
  depreciation is not modelled.
- **Break-even chart**: exactly the split `profitability` already used: fixed = FCI x CRF + fixed O&M + annualised
  replacements, variable = water + grid; TR(q) = (price + O2 credit/t) q, TC(q) = fixed + variable q; TR = TC at
  the BEP (tested). `textbook_tpc` gives the same chart on the TPC split.
- **FCI breakdown**: the engine CAPEX total is taken as the FCI and split with Peters **Table 6-9** (fluid processing
  plant, % of delivered equipment, verified on course deck slide 41; the brief named Table 6-3, which is not on file).
  **Contingency is inside the existing CAPEX (not added)**: 44/504 = 8.7% of FCI = 12.2% of direct cost, which meets
  the 10%-of-direct minimum (Sinnott Table 6.1 f12; Towler p.241). ISBL = equipment, installation, I&C, piping,
  electrical; OSBL = buildings, yard, service facilities (mapping is a judgement). TCI = FCI + WC == profitability.
  Start-up cost (9% FCI, **flagged**) is reported in `tci_with_startup_usd` only.
- **O2 credit**: 7.936 kg O2/kg H2 from stoichiometry; **off by default**; the price input is **flagged at 0**, so
  the credit is 0 until a sourced price is typed (`overrides["economics.o2_price_usd_per_t"]`). It is revenue only
  (no O2 compression or storage is costed) and does not enter profitability or the LCOx.
- **PVR** = PV(operating cash flow after tax + WC recovery + salvage) / PV(FCI + WC), at plant.wacc
  (PV inflows - PV investment == NPV, tested). **EAW** = NPV x CRF(wacc, construction + operating years);
  **EAC** = PV(all outflows) x the same CRF.

## Mechanical design block (v0.7, `mech_design.py`) - `result["mech_design"]`

**Scope.** ASME governs MECHANICAL design only: BPVC Section VIII Div. 1 (vessels), Section II-D (allowable stress),
B31.3 (process piping). Cost estimation is not an ASME subject: the cost here is the Towler weight-based purchased-cost
correlation + Hand / Lang factors (AACE-style factorial). ASME text and II-D tables are copyrighted and are **not**
reproduced: the code uses the equations taught in every vessel-design text, with the clause number, and the
allowable stresses are inputs with a source (flagged where the page was not read). Preliminary sizing only: no
nozzles / reinforcement, supports, wind / seismic, external pressure or fatigue analysis.

**It changes no existing number** unless `config.mech_design.use_for_capex = True` (tested). Inputs:
`assumptions.json` "mech_design" (51 scalars + the pipe-dimension table, 37 flagged), overridable with
`config.mech_design.overrides`. Its flagged inputs are listed in `mech_design.flagged_inputs`, not in the top-level
`flagged_inputs` (they move no LCOx); with `use_for_capex` they are added there as `mech_design.<key>`.

```python
"mech_design": {
  "scope": str,
  "vessels": [   # green_ammonia: h2_buffer, nh3_converter, nh3_separator, nh3_storage; green_hydrogen: []
    {"key", "label", "service", "code": "ASME BPVC VIII-1 (II-D allowable stress)", "orientation",
     "n_vessels", "id_m", "tt_length_m", "volume_m3_each",
     "p_op_mpa", "p_design_mpa", "p_design_rule", "t_op_c", "t_design_c", ("mdmt_c"),
     "material", "s_mpa", "s_key", "s_status", "joint_eff", "ca_mm",
     "shell": {"t_circ_mm", "t_long_mm", "t_required_mm", "governing", "ug27_valid", "t_ug16_min_mm",
               "t_practical_min_mm", "t_nominal_mm", "equation"},
     "head": {"type": "2:1 ellipsoidal (seamless, E = 1)", "t_required_mm", "t_nominal_mm", "equation"},
     "weight": {"shell_kg", "heads_kg", "each_kg", "total_kg", "basis"},
     "cost": {"ce_basis_usd_each", "material_factor", "purchased_usd_each", "purchased_usd", "installed_hand_usd",
              "fci_lang_usd", "in_correlation_range", "equation"},
     "sizing": {...},          # per vessel: how the volume / diameter came from the engine design point
     "notes": [str]},
    {"key": "nh3_storage", "code": "API 625 / API 620 Annex R - NOT ASME VIII", "n_vessels", "t_op_c", "p_op_mpa",
     "stored_t", "stored_t_each", "volume_m3_each", "diameter_m", "liquid_height_m", "material", "cost": None, "notes"}],
  "piping": [    # h2_header (both processes), loop_gas, nh3_liquid (per converter train)
    {"key", "label", "service", "code": "ASME B31.3 304.1.2", "material", "s_mpa", "e", "w", "y", "c_mm", "mill_tol",
     "p_op_mpa", "p_design_mpa", "mass_flow_kg_s", "density_kg_m3", "vol_flow_m3_s", "velocity_limit_ms",
     "d_required_mm", "pick": {"nps_in", "od_mm", "schedule", "wall_mm", "id_mm", "n_parallel", "velocity_ms",
     "t_pressure_mm", "t_min_nominal_mm", "t_lt_d_over_6"} | None, "equation", "notes"}],
  "cost": {"cepci_basis", "cepci_to", "cost_year", "escalation", "hand_factor", "lang_factor", "lang_src",
           "purchased_total_usd", "installed_hand_total_usd", "fci_lang_total_usd"},
  "comparison": [{"item", "engine_block", "engine_usd", "mech_purchased_usd", "mech_installed_usd", "diff_usd",
                  "ratio", "like_for_like", ("mech_usd_per_kg_stored", "engine_usd_per_kg_stored"), "note"}],
  "use_for_capex": bool, ("substituted": {"key", "usd_per_kg", "pass1_lcox", "pass1_capex_total_usd"}),
  "capex_hook": {"storage.h2_buffer_usd_per_kg": float} | None,
  "inputs": {key: {"v", "unit", "src", "year", "status"}}, "flagged_inputs": [key, ...]
}
```

Methods and decisions
- **Design point** = the engine's own: buffer volume = `design.h2_buffer_t` / (rho(Pmax) - rho(Pmin)), 8-100 bar (the
  envelope of the buffer cost, Papadias 2021), H2 density from Z = 1 + kP fitted to two NIST WebBook points at 40 C;
  converter trains = ceil(synthesis t/d / 3,000), catalyst = t/d / productivity, shell = catalyst / 0.5; separator one
  per train, gas = converter feed - condensed NH3 from a 2-composition balance, Sinnott eqs 10.10-10.11 + Fig 10.51a,
  10-min hold-up; NH3 tanks = 14 days of average output at -33.4 C.
- **Design pressure** = max(1.10 P_op, P_op + 0.1 MPa) (Sinnott p.810 for the 10%; the 0.1 MPa floor flagged).
  **Design temperature** = T_op + 25 C (flagged). **E** = 1.0 (double-welded butt, full RT; UW-12 / Sinnott Table
  13.3). **CA** = 2 mm (Sinnott p.813).
- **Shell**: UG-27(c)(1) circumferential and (c)(2) longitudinal, the larger governs; when P > 0.385 SE or t > R/2,
  Appendix 1-2 thick shell. **Head**: UG-32(d) 2:1 ellipsoidal, E = 1 (seamless). **Nominal** = ceil to 1 mm of max(t +
  CA, UG-16(b) 1.6 mm + CA, Sinnott p.814 practical minimum by diameter).
- **Materials**: H2 buffer and separator SA-516 Gr 70 (separator impact-tested, MDMT note UCS-66); converter SA-387
  Gr 22 Cl 2 (2.25Cr-1Mo) because of high-temperature hydrogen attack - the note gives the inlet H2 partial pressure to
  read the API RP 941 Nelson curve; cold-wall shell assumed (design T 275 C).
- **Weight** = mean-diameter cylinder + exact 2:1 head surface x nominal thickness x 7,850 kg/m3; no nozzles,
  supports or internals.
- **Piping**: B31.3 304.1.2 t = PD/(2(SEW + PY)), + c, / (1 - 12.5% mill tolerance), smallest NPS 2-24 with a Sch
  40/80/160 wall that meets it and a velocity <= 20 m/s gas, 2 m/s liquid (Sinnott p.218); parallel lines above NPS
  24. H2 lines: B31.12 performance factor Mf not applied (noted).
- **Cost**: Ce = a + b S^n, S = shell + heads mass (kg), a 11,600, b 34, n 0.85 (vertical CS vessel, Jan 2010, CEPCI
  532.9 - all flagged), x CEPCI 2023 (797.9, on file) / 532.9, x material factor (Cr-Mo 1.3, flagged); installed = x
  Hand factor 4 (flagged); FCI view = x 5.04 (Peters Table 6-9, fluid plant). Masses outside 160-250,000 kg are
  extrapolated and warned.
- **Comparison**: H2 buffer vs the engine's "H2 buffer" block (like for like); converter + separator vs the engine's
  "Synthesis" block (not like for like - that block also holds ASU, compressors, exchangers, refrigeration); NH3
  storage has no engine line (a CAPEX gap).
- **use_for_capex**: pass 1 as normal, pass 2 with `storage.h2_buffer_usd_per_kg` = mech installed USD / kg stored. One
  substitution (the buffer re-sizes to the new price; no iteration). Only the buffer is substituted.
- Default Duqm (FIX design in the tests differs): buffer 3,266 t -> 1,682 vessels 3.0 m x 40 m, 128 mm shell, ~12x the
  engine's buried-pipe cost: above-ground ASME vessels are the wrong storage at this scale - the result argues for pipe
  or cavern storage, it is not a bug.

## Current state of the inputs (2026-11-16, v0.6)
- v0.6 adds 17 `economics.*` inputs (64 in total). **5 of them are flagged**: `economics.n_np_green_ammonia`,
  `economics.n_np_green_hydrogen` (judged equipment counts), `economics.operator_wage_usd_yr` (no Oman operator
  wage source; placeholder OMR 1,200/month), `economics.startup_frac_fci` (Peters 8-10% not verified),
  `economics.o2_price_usd_per_t` (no GCC O2 price; 0). Total flagged: 8. New `_sources`: Sinnott2005, LT2023ch6,
  CHPE5412ch6s41, IRS946. Reference tables (not inputs): `assumptions.json` "econ_tables" (Table 6-9 split,
  contingency minimum, MACRS 7-yr, O2 ratio).
- Sites (v0.6): Sohar (24.49N 56.61E) and Sur (22.57N 59.53E) added; NASA POWER 2019-2023 cached; Global Wind
  Atlas 100 m means sampled from the cached OMN GeoTIFF with `gwa.sample` (Sohar 3.42 m/s, Sur 7.20 m/s; the same
  method reproduces Duqm's 7.89), so neither is flagged. They have no site-factor scores yet.

## State of the inputs before v0.6 (2026-11-11)
- 47 inputs in `assumptions.json` (40 technical + 7 `finance.*`, MARR added); **44 sourced, 3 flagged**:
  `electrolyser.stack_replacement_frac`, `plant.wind_shear_alpha`, `pv.tracker_max_deg`. Full references in the
  `_sources` block.
- H2 buffer (v0.5): 516 USD/kg H2 stored (Papadias and Ahluwalia 2021, Table 5, 500 t buried pipe storage, 8-100 bar,
  ~2019 USD) and O&M 0.22%/yr (same paper, Table 2); Monte Carlo range 350-700 USD/kg (Elberry et al. 2021). Was
  500 USD/kg and 2%/yr, both flagged.
- CEPCI annual values 2016-2023 are on file (`design_checks.capex_scaling.cepci_annual`, Chemical Engineering Sept
  2024 p.45); 2024 is paywalled. The defaults leave fe = 1 because the reference and the engine share 2023 USD.
- `site_factors` (reference data, not engine inputs): 30 site facts (24 verified on the page, 6 not) with source / url / year / verified flag, judged
  1-5 scores and equal weights (flagged as judgement).
- Benchmark (green_ammonia): **720-1400 USD/t NH3**, IRENA/AEA (2022) Table 14 (2020 cost of new
  plants). The green_hydrogen band is still flagged.
- Wind: NASA POWER hourly shape, annual mean scaled to Global Wind Atlas 3 at 100 m (`gwa.py`,
  values in `sites.json`). `data_source.wind_scale` reports the factor.
- A site CAN legitimately fail the band (`verdict: "above_band"`); that is a result, not an error.

## Rules for callers (UI / AI layer)
- Read numbers from the results dict; never recompute them. The LLM explains, the engine decides.
- Always surface `flagged_inputs` and `warnings` next to any number shown to a user.
- `evaluate()` with the optimiser on takes a few seconds per site; pass explicit pv_mw/wind_mw
  (or `"sensitivity": False`) for interactive sliders.
