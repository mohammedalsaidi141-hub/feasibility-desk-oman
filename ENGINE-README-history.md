# CHPE5412 - Feasibility Desk (Oman), engine v0.9

**v0.9 (2026-12-06)**: location-specific conditions (locations.json: tariffs, gas, land lease, connection fees, zone regimes), final tax method + zone incentives, debt/equity financing, optimistic/realistic/pessimistic scenarios with an NPV/IRR tornado, downloadable PDF report (POST /api/report.pdf), demo robustness (disk cache, start-up warm-up, 20 s AI limit with rule-based fallback). Details and tests: CHANGES-v09.md. Run: `python app/server.py` (http://127.0.0.1:8000); tests: `python -m pytest -q` (215).

## Earlier history (v0.7 title: Renewable Power-to-X feasibility tool)

Solo project for CHPE5412 Plant & Process Design (Qyyum). Due ~Week 10 (15-19 Nov 2026), TBC.
Same subject as the FYP (CHPE5312). **Get the overlap cleared in writing before submitting to either.**

## What it does
Deterministic techno-economic engine, green ammonia as config #1 (green H2 alone as config #2):
NASA POWER **hourly** (8760 h) resource for 6 Oman sites -> single-axis-tracked PV + reference
wind turbine (optionally scaled to the Global Wind Atlas) -> alkaline electrolyser (min load,
stack replacements) -> H2 buffer -> flexible Haber-Bosch loop (min-load band) with its night
power from a **battery or the grid** -> **LCOx** with a PV/wind grid-search optimiser, a +/-20%
tornado and a pass/fail against a published benchmark band. v0.3 adds the rest of a feasibility
study's economics: after-tax DCF (NPV, IRR, payback, break-even price, ROI) at a sourced product price,
an OPEX view, the AACE estimate class on CAPEX, named scenarios, a Monte Carlo band and an HSE/environment
screen. Coverage against the textbooks and the course: `FEASIBILITY-CHECKLIST.md`.

    python nasa_power.py     # (once) cache NASA POWER hourly data -> data/nasa_power/
    python run.py            # rank sites -> results/summary.md, results.json, results/figures/
    python run.py --mode grid --years 2019 2020 2021 2022 2023
    python -m pytest -q      # engine checks (CRF, balances, battery, API contract, published band)

**v0.4 (2026-10-22) - plant-design project view**, built from last year's FYP case study (G10, e-SAF, Duqm;
gap analysis in `CASE-STUDY-GAP.md`, open questions in `DOCTOR-QUESTIONS.md`). New app sections 12-15:
capacity basis (the FYP decision 600 t/d x LF 0.80 = 175,200 t/yr, now the default capacity, vs the engine plant
and ACME / NEOM), CAPEX by capacity-factor scaling (Cn = C0 fe (Q1/Q0)^x, reference NEOM USD 8.4 bn / 600 t H2/d,
x = 0.65, CEPCI typed by the user) with a side-by-side NPV / IRR / payback / LCOA against the bottom-up engine,
a hand-calc overall mass and energy balance with % difference against typed HYSYS values, an internal / external
constraints table, and a "report map" markdown export in the case-study report order. Code: `design_checks.py`,
`feasibility.design_checks()`, `POST /api/design-checks`. Defaults and sources: `assumptions.json` "design_checks".
The H2-only process is hidden from the UI (`ANSUH_SHOW_ALL_PROCESSES=1` shows it); the engine and API keep it.

**v0.5 (2026-11-11)** - four additions, all backward compatible:
- **MARR** separate from WACC (`finance.marr`, 16%/yr, Peters Table 8-1): NPV at MARR, the IRR-vs-MARR accept/reject
  rule and the price that earns the MARR, in Step 3, the scenarios table and the report map. WACC still sets the LCOA.
- **Site factor matrix** next to the site comparison (`site_matrix.py`, `F.site_matrix`, `POST /api/site-matrix`):
  7 qualitative factors + the tool's LCOA rank, 30 sourced facts (6 unverified, flagged), editable 1-5 scores and weights.
- **Simulation upload** in the hand-calculation check (`sim_import.py`, `F.parse_simulation`, `POST /api/sim-import`,
  template at `GET /api/sim-template.csv`): HYSYS workbook / stream table (.xlsx, .xls, .csv) or the template;
  shows and lets you correct the stream mapping.
- **H2 buffer cost sourced**: 516 USD/kg (Papadias and Ahluwalia 2021, Table 5) and 0.22%/yr O&M (Table 2), replacing
  the flagged 500 USD/kg and 2%/yr. CEPCI 2016-2023 on file (2024 paywalled). Flagged inputs: 5 -> 3.

**v0.6 (2026-11-16) - textbook economics** (`economics.py`, new key `result["economics"]`, every existing key
unchanged, LCOA unchanged; contract in ENGINE.md "Economics block"):
- **Total product cost**, Peters structure, 15 itemised lines with basis + source each (factors: Sinnott 2005
  Table 6.6, LibreTexts/Turton table; maintenance = the engine's own O&M); Turton COM_d cross-check.
- **Income statement** (TR, TPC, gross profit, tax, net profit) and a yearly **cash-flow table** whose NPV equals
  `profitability.npv_usd` (tested).
- **Break-even chart** data (fixed charges, variable cost/t, TR and TC series, BEP output and operating rate).
- **FCI breakdown** (Peters Table 6-9 fluid plant): direct / indirect, ISBL / OSBL, contingency inside the CAPEX
  (12.2% of direct, meets the 10% minimum), WC, TCI, start-up (reported only).
- **O2 by-product credit** (7.94 kg/kg H2), off by default, price flagged at 0.
- **PVR, EAW / EAC**, NPV and IRR under **straight line vs MACRS 7-yr** (`config.economics.depreciation`).
- **Sohar and Sur** added (NASA POWER cached, GWA validated): `compare_sites` ranks 6 sites;
  `F.sites_for(process)` gives the per-process list (green H2: Duqm, Sohar, Thumrait, Salalah).
- Flagged inputs: 3 -> 8 (operator wage, two N_np counts, start-up %, O2 price).

**v0.7 (2026-11-16) - ASME mechanical design** (`mech_design.py`, new key `result["mech_design"]`, every existing
key and the LCOA unchanged; contract in ENGINE.md "Mechanical design block"). Scope said plainly: ASME governs the
mechanical design (BPVC VIII-1 vessels, II-D allowable stress, B31.3 piping); the cost method is Towler / Peters /
Hand factorial, not ASME. No code text or II-D table is reproduced.
- Sized from the engine's design point: H2 buffer vessels (from `design.h2_buffer_t`), NH3 converter shell, loop
  separator (Sinnott 10.9), refrigerated NH3 tanks (sized only, **API 625 / 620**, not ASME VIII).
- Per vessel: design P (max(+10%, +0.1 MPa)), design T, material (SA-516 Gr 70; SA-387 Gr 22 Cl 2 for hot H2 with a
  Nelson-curve note), S, E (UW-12), CA, UG-27 shell + longitudinal check, UG-32(d) 2:1 head, UG-16 / practical
  minimum, number of vessels, shell + head weight.
- B31.3 304.1.2 wall + schedule pick for the H2 header, loop gas and liquid NH3 lines.
- Purchased cost Ce = a + b S^n (Towler, CEPCI-escalated to 2023), Hand and Lang installed; compared with the engine's
  H2 buffer and Synthesis blocks. `config.mech_design.use_for_capex` (default False) swaps the H2 buffer unit cost.
- 51 `mech_design` inputs (assumptions.json "mech_design"), **37 flagged** - listed in
  `result["mech_design"]["flagged_inputs"]` and kept out of the engine's `flagged_inputs` (they move no LCOA) unless
  use_for_capex. Sourced: Sinnott 2005 ch.13/10/5 rules, NIST WebBook densities. Tests: `test_mech_design.py`.

Public API for the UI/AI layer: `feasibility.py`, contract in **ENGINE.md**.
Inputs and their citations: `assumptions.json` (every value has src + year; unsourced ones are
listed as `flagged_inputs` in every result).

## Files
- `feasibility.py` - public API (`evaluate(config)`, `compare_sites`, `default_config`, ...)
- `engine.py` - physics + economics core (internal)
- `finance.py` - DCF, OPEX view, estimate class, Monte Carlo, HSE screen (internal)
- `economics.py` - v0.6 TPC build-up, income + cash-flow table, break-even chart, FCI breakdown, O2 credit, PVR/EAW, MACRS (internal)
- `mech_design.py` - v0.7 ASME VIII-1 / B31.3 mechanical design + weight-based vessel cost (internal)
- `design_checks.py` - v0.4 plant-design checks: capacity basis, capacity-factor CAPEX, balance check, constraints, report map (internal)
- `site_matrix.py` - v0.5 weighted site-factor matrix (internal); data in `assumptions.json` "site_factors"
- `sim_import.py` - v0.5 HYSYS / template reader for the balance check (internal)
- `processes.py` - process registry (green_ammonia, green_hydrogen)
- `nasa_power.py` - NASA POWER hourly fetch + cache
- `sites.json` - sites, with Global Wind Atlas validation values
- `figures.py` - report figures (monthly H2 / Khareef, waterfall, tornado, site comparison, dispatch week)
- `app/`, `ui/` - AI layer + web UI (separate workstream)

## Open questions for Qyyum
- Project brief + marking scheme (not in any file yet).
- What counts as "AI" here - optimisation/ML, or an LLM interface?
