# Feasibility checklist - what a feasibility study must contain, and what the tool covers

CHPE5412 Plant & Process Design (Dr. Muhammad Abdul Qyyum). Tool version: engine v0.3.0. Written 2026-09-30.

**How to read this.** Section 1 is the canonical checklist, built from the course deck first and the four
textbooks second. Section 2 is the cross-reference matrix. "Yes" means I checked the code AND the running
app. "Partial" means some of the element is there and the gap is named. Section 3 lists what was built in
v0.3. Section 4 lists what is still missing. Section 5 lists what Dr. Qyyum's brief may ask for that we
can't know yet.

Page references: **printed page (pdf page)**. Turton's PDF has no page numbers in its text layer, so Turton
is cited by pdf page and section only. Towler's offset changes through the book, so every Towler page below
was read from the page itself.

---

## 1. Where feasibility sits, and what it has to answer

**The course's own frame.** The Week 1-2 deck, "Procedure for Carrying out a Plant and Process Design
Project" (slide 3), sets out the project sequence: Project Planning -> **Project Feasibility Study** ->
Investment Approval & Execution Plan -> Design (Conceptual, Basic, Detail) -> Procurement -> Construction ->
Commissioning. The feasibility study comes before conceptual design and FEED. BEDD, PFD, H&MB, P&ID,
equipment specifications and the plot plan are FEED items (slides 5-24), so a feasibility study is not
expected to produce them. Slide 26 shows the gate logic: every stage ends in an "Economic? YES / NO -> DROP"
decision. Plant-Design-Chapter-1 (slide 16) calls the "techno-economical process feasibility report ... a
major milestone because that essentially gives you an idea of the profitability of the process". Slides
11-12 list its contents: preliminary market survey -> complete market analysis -> capital cost -> profit
analysis -> fund.

**Estimate maturity.** Towler & Sinnott (2021) section 7.3.1, printed p.242 (pdf 244): "Order of magnitude
estimates (... 'Class 5 estimate'), accuracy typically 30% to 50% ... used in initial feasibility studies
and for screening purposes". Class 4 ("study", "feasibility") has an accuracy of about 30%. Peters,
Timmerhaus & West (2003) ch.6, printed pp.235-236 (pdf 256-257) give the same ladder: order of magnitude
over +/-30%, study up to +/-30%, preliminary +/-20%, definitive +/-10%, detailed +/-5%. Peters ch.3 printed
p.74 (pdf 95) lists the design types (order-of-magnitude, study, preliminary, detailed-estimate, final).
Seider et al. (2016) section 1.3, printed pp.14-15 (pdf 50-51): "The objective of a feasibility study is to
obtain a preliminary assessment of the economic and technical feasibility".

### Canonical checklist (the union of course + books + practice)

| # | Block | Element |
|---|---|---|
| A | Definition | Product, capacity, location, design basis (BEDD: general info, climate, utilities, codes & standards) |
| B | Market | Demand / market size, product price and its basis, competition / offtake |
| C | Technical | Process selection and alternatives, block-level mass & energy balance, block diagram, major equipment / capacities, operating time and availability, utilities |
| D | Site | Location factors (raw materials, markets, energy, climate, transport, water, waste, labour, tax/legal, site, disasters, community) |
| E | Economics | CAPEX with estimate class, FCI breakdown and contingency, cost-year basis (cost index), working capital, TCI; OPEX (variable + fixed + general); revenue; depreciation and tax; cash-flow diagram; NPV, IRR/DCFROR, payback (simple and discounted), ROI, break-even; levelised cost; hurdle rate; financing |
| F | Risk | Sensitivity (tornado), scenarios, probabilistic analysis (Monte Carlo), risk register |
| G | HSE / env / regulatory | Hazard identification (toxicity, flammability, exposure limits), preliminary hazard analysis (HAZOP comes later, at P&ID stage), major-hazard inventory, emissions / CO2, water use, waste, permits / EIA |
| H | Report | Structured report: summary, basis, technology, market, economics, risk, HSE, conclusions and recommendation |

---

## 2. Cross-reference matrix

Legend: **Yes** / **Partial** / **No**. "Where" gives the engine function (E), the result key (R) and the
UI section (UI §). New in v0.3 = [v0.3].

### A. Project definition

| Element | Source | Covered? | Where | Gap and fix |
|---|---|---|---|---|
| Product, capacity, location | Course W1-2 slide 7 (BEDD 1: "Project name, Plant capacity & products, Location"); Towler Table 1.1 printed p.12 | **Yes** | UI §01 process / site / capacity; `adapter.normalise`; R `site`, `production.product_t_yr` | - |
| Climatic data | Course W1-2 slide 7 (BEDD 2: temperature, humidity, wind, rainfall, earthquake) | **Partial** | `nasa_power.py`: hourly GHI, T2M and WS50M for the year; UI §10 monthly and Khareef | Humidity, rainfall, dust and seismic are not used. Dust matters for PV soiling in Oman: it is inside the 14% PVWatts loss, not site-specific. |
| Utility information | Course W1-2 slide 7 (BEDD 3), slide 24 (utility summary) | **Partial** | Electricity (PV / wind / battery / grid) and water (R `environment.water_m3_yr`) | Cooling water, steam, N2 / instrument air are not separate: the ASU and loop utilities sit inside the IEA synthesis capex and its 0.6 MWh/t. State this in the report. |
| Codes & standards | Course W1-2 slides 7, 9; "Plant Project - Codes and Standards" deck | **No** | - | Out of scope for a cost engine. Add a short BEDD codes list to the report (hydrogen piping, ammonia storage, electrolyser safety), each with its edition checked. |

### B. Market

| Element | Source | Covered? | Where | Gap and fix |
|---|---|---|---|---|
| Product price and its basis | Course Ch.6 slide 51 ("Annual sales revenues = S x P"); Plant-Design-Ch1 slides 11-12 (market survey / analysis); Seider pp.14-15 | **Yes** [v0.3] | `assumptions.json` `market`: renewable NH3 at 884.6 USD/t (H2Global net price, EUR 811/t x ECB rate) and grey NH3 at 485 USD/t (USGS 2024 Gulf Coast); UI §01 price field and presets, §04 | Green hydrogen has **no sourced price**, so its NPV only appears if you type a price (its break-even price always shows). |
| Demand / market size, offtake, competition | Towler Table 1.1 printed p.12 ("Market forecast"); course location deck slide 6 (markets) | **No** | - | Needs Oman / EU / Asia demand data with sources, e.g. the Hydrom 2030 targets in the IEA (2023) Oman report. Report text, not engine. |

### C. Technical

| Element | Source | Covered? | Where | Gap and fix |
|---|---|---|---|---|
| Process selection / alternatives | Plant-Design-Ch1 slides 23-25; Peters ch.3-4 (printed pp.67-195) | **Partial** | `processes.py` (green NH3, green H2); night-power switch (battery / grid / ideal); PV-wind optimiser (`engine.optimise`) | Only one electrolyser technology (alkaline) and one synthesis route. PEM or SOEC would be another process entry plus sourced inputs. |
| Block-level mass & energy balance | Course W1-2 slide 10 (H&MB, "Plant Overall as well as each component"); Ch1 slide 25 | **Yes** (block level) | `engine.dispatch` hourly; tests `test_mass_balance`, `test_energy_balance`, `test_ideal_matches_v01_energy_accounting` | A stream-level H&MB for a PFD is FEED work, not feasibility. |
| Block diagram | Course W1-2 slides 22-23 | **Yes** | UI §03 "Plant as sized by the engine" (PV -> wind -> electrolyser -> buffer -> battery/grid -> product) | - |
| Major equipment / capacities | Course W1-2 slide 24 (equipment list) | **Partial** | R `design` (PV MW, wind MW, EL MW, loop t/yr, H2 buffer t, battery MWh/MW) | No equipment list (compressors, ASU, NH3 tanks, desalination). That list is what an AACE Class 4 estimate would need. |
| Mechanical design of main pressure equipment (codes and standards) | Course deck "Codes and Standards Used in Engineering Design"; ASME BPVC VIII-1 (UG-27, UG-32(d), UG-16, UW-12), II-D allowable stresses, B31.3 304.1.2; Sinnott 2005 ch.13 (pp.810-819) and 10.9 (pp.461-462) | **Partial** [v0.7] | `mech_design.py`, R `mech_design`: H2 buffer, NH3 converter shell, loop separator (ASME VIII-1: design P and T, material, S, E, CA, UG-27 shell + longitudinal check, UG-32 2:1 head, UG-16 / practical minimum, number of vessels, weight), refrigerated NH3 tanks sized and labelled API 625 / 620 (not ASME VIII); B31.3 wall + schedule for the H2 header, loop gas and liquid NH3 lines; weight-based purchased cost (Towler Ce = a + b S^n, CEPCI-escalated) x Hand / Lang, compared with the engine blocks | Preliminary only: no nozzles, supports, wind/seismic, fatigue, external pressure. II-D / B31.3 stresses, B36.10M dims and the Towler cost coefficients are **flagged** (books not on file; values as commonly quoted). Default Duqm: ASME vessels for the 3,266 t buffer cost ~12x the engine's buried-pipe basis - an argument for pipe/cavern storage, not a bug. NH3 storage is still uncosted. |
| Operating time / availability | Course Ch.6 slide 51 ("Allow for down time (10% - 20%)", 300-330 days) | **Partial** | Hourly 8760-h simulation; electrolyser min load, loop min load; PV availability 3% inside PVWatts losses | No separate plant-availability (planned maintenance) factor for the electrolyser and loop. Fix: add `plant.availability` once a sourced value exists. |

### D. Site

| Element | Source | Covered? | Where | Gap and fix |
|---|---|---|---|---|
| Resource-driven site comparison | Course location deck slides 1-20; Peters ch.2 printed pp.52-59; Towler ch.11 | **Partial** | `compare_sites`; UI §09 (each site re-optimised); GWA-corrected wind. v0.6: **6 sites** (Sohar and Sur added, NASA POWER 2019-2023 cached, GWA 3.42 / 7.20 m/s) and a per-process list `F.sites_for(process)` | Sites are ranked on levelised cost only. Sohar and Sur have no site-factor scores yet (`site_matrix.not_scored`). |
| Other location factors (port / transport, water, labour, land, community, natural hazards, tax) | Course location deck slide 1 (12 factors) and the Perth advantages / disadvantages case (slides 16-20) | **No** | - | Add a qualitative factor matrix per site, modelled on the course's Perth case study. It needs sourced site facts (port distance, Hydrom block, water source) and is cheap once those facts exist. |

### E. Economics

| Element | Source | Covered? | Where | Gap and fix |
|---|---|---|---|---|
| CAPEX by block | Peters ch.6 printed pp.226-258; course Ch.6 slides 10-19 | **Yes** | R `capex_usd`, `capex_total_usd`; UI §02 KPI | - |
| Estimate class and accuracy band | Towler printed p.242; Peters printed pp.235-236; Turton section 7.1, Tables 7.1-7.2 (pdf 201-203) | **Yes** [v0.3] | `finance.capex_estimate`; R `capex_estimate` (Class 5, +/-30..50%); UI §02 capex KPI shows the range | The asymmetric AACE 18R-97 band (roughly -20..-50 / +30..+100) was not checked against the RP text, so Towler's symmetric band is used. |
| FCI breakdown (direct / indirect), OSBL, contingency | Course Ch.6 slides 10-19 and slide 41 (Peters Table 6-9, fluid plant); Sinnott 2005 Table 6.1 (contingency 0.10 x direct); Towler printed p.241: "A minimum contingency charge of 10% of ISBL plus OSBL cost should be used on all projects" | **Yes** [v0.6] | R `economics.fci_breakdown`: engine CAPEX taken as FCI, split by Table 6-9 shares into direct / indirect and ISBL / OSBL; contingency 8.7% of FCI = 12.2% of direct, **inside** the CAPEX (meets the 10% minimum); WC and TCI = profitability; start-up 9% FCI reported only (flagged) | It is a proportional split, not a bottom-up OSBL (port, NH3 storage, desalination, grid connection are still not costed separately). The ISBL/OSBL mapping is a judgement. LCOA unchanged. |
| Cost-year basis / cost index | Peters ch.6 (CEPCI, Table 6-2); course Ch.6 slides 24-26 | **No** | Inputs are USD of 2020-2025, each with its year in `assumptions.json` | No escalation to one cost year. Fix: add CEPCI values per year (sourced) and escalate each input to 2025 USD. |
| Working capital, TCI | Course Ch.6 slide 13 ("WC/TCI = 10% - 20%"); Peters ch.6 ("10-20% of total capital investment"); Seider (15% of TPI) | **Yes** [v0.3] | `finance.cash_flows`; R `profitability.working_capital_usd`, `tci_usd`; UI §04 | Mid-point 15% of TCI. Recovered in the final year. |
| OPEX breakdown | Peters ch.6 printed pp.259-274 (manufacturing cost = direct + fixed charges + overhead; + general expenses); Turton ch.8, Eq. 8.2 COMd = 0.180 FCI + 2.73 COL + 1.23(CUT+CWT+CRM) (pdf 246-247) | **Yes** [v0.6] (was Partial) | `finance.opex_view`; R `opex`; v0.6 R `economics.total_product_cost`: 15 itemised TPC lines (raw materials, utilities, operating labour by N_OL = (6.29 + 0.23 N_np)^0.5 x 4.5, supervision, maintenance = engine O&M, supplies, lab, royalties, depreciation, local taxes, insurance, plant overhead, administration, distribution and selling, R&D) with basis and source each; manufacturing cost + general expenses = TPC; Turton COM_d as a cross-check | Factors from Sinnott 2005 Table 6.6 and LibreTexts ch.6 (Turton-style); Peters Table 6-17 not on file. Operator wage for Oman and N_np are **flagged**. The %-of-FCI factors apply only to the process-section FCI (electrolyser, synthesis, buffer); PV, wind and battery keep the engine's all-in O&M; distribution and R&D are on the process-section cash cost (no %-of-TPC compounding). `total_product_cost.reconciliation` explains TPC/t vs LCOA/t line by line (default Duqm: LCOA 1,292, TPC 2,252 in depreciation years, 1,671 on the capital-recovery basis). LCOA does not include the added items; `income.npv_with_full_tpc_usd` shows their effect. Land lease not costed. |
| Revenue, first-year ramp | Course Ch.6 slide 51 ("first year use 50% of the design capacity") | **Yes** [v0.3] | `finance.cash_flows` | - |
| Depreciation and tax | Course Ch.6 slides 2, 3, 53 (CF = NP + D; 7-yr depreciation); Peters ch.7 printed pp.279-318; PwC Oman (15%) | **Yes** [v0.3; v0.6 MACRS] | `finance.cash_flows`: straight-line 7 yr, 15% tax, no loss carry-forward; v0.6 `economics.metrics.depreciation`: NPV / IRR / PVR under straight line and MACRS 7-yr (IRS Pub 946 Table A-1), toggle `config.economics.depreciation`; `economics.income` gives TR, TPC, gross profit, tax, net profit and a yearly table (revenue, cash TPC, depreciation, taxable income, tax, net profit, CF, cumulative, discounted) whose NPV equals profitability (tested) | The Oman tax-depreciation schedule and loss carry-forward are not modelled (with no carry-forward MACRS can lower NPV). Peters Table 7-8 not checked; the IRS table was read via a secondary site. |
| Cash-flow diagram | Course Ch.6 slides 3, 55; Peters ch.8 | **Yes** [v0.3] | R `profitability.cash_flows`; UI §04 chart (yearly, cumulative, discounted cumulative) | - |
| NPV | Peters ch.8 printed pp.319-357; Towler section 9.6.2 (printed ~p.316-322); Turton ch.10 | **Yes** [v0.3] | R `profitability.npv_usd` | - |
| IRR / DCFROR | same | **Yes** [v0.3] | R `profitability.irr` (bisection; `None` if no sign change) | - |
| Payback (simple and discounted) | same; Turton ch.10 | **Yes** [v0.3] | R `payback_yr`, `discounted_payback_yr` (from start-up, interpolated) | - |
| ROI | Peters ch.8; Seider section 17.4 printed p.510 | **Yes** [v0.3] | R `profitability.roi` (average net profit / TCI) | - |
| Break-even | Course Ch.6 slides 7, 8, 54 (BEP, TR vs TC chart) | **Yes** [v0.3; v0.6 chart] | R `breakeven_price` (NPV = 0) and `breakeven_operating_rate`; v0.6 R `economics.breakeven_chart`: fixed charges, variable cost per t, TR and TC series 0..capacity, BEP output and operating rate (TR = TC at the BEP, tested), plus the same on the textbook TPC split | - |
| PVR, equivalent annual worth | Peters ch.8 (present-value ratio, annual equivalent) | **Yes** [v0.6] | R `economics.metrics`: PVR, EAW = NPV x CRF, EAC | Peters page not re-checked; definitions stated in ENGINE.md. |
| By-product credit (O2) | Stoichiometry (7.94 kg O2/kg H2) | **Partial** [v0.6] | R `economics.o2_credit` (off by default) | No sourced O2 price for Oman/GCC: **flagged at 0**. No O2 compression or storage costed. |
| Levelised cost (CRF) | Engine basis; IRENA / IEA convention | **Yes** | `engine.economics`; tested identity: break-even price = LCOx when tax, delay and WC are all zero | - |
| Hurdle rate / MARR | Peters ch.8 Table 8-1, printed p.322 (minimum acceptable return by risk) | **Yes** [v0.5] | `finance.marr` 16% (Medium risk, low end): NPV at MARR, IRR vs MARR accept/reject, price that earns the MARR; Step 3, scenarios, report map | WACC still sets the LCOA. Peters' mar is nominal after tax; the cash flows are real (conservative). |
| Financing (debt / equity, interest during construction) | Peters ch.7 | **No** | - | Real WACC stands in for financing. Add IDC and a debt share only if the brief asks for it. |
| Inflation | Peters ch.7 | **No** (by design) | All real terms, stated in ENGINE.md | - |

### F. Risk

| Element | Source | Covered? | Where | Gap and fix |
|---|---|---|---|---|
| Sensitivity (tornado) | Towler section 9.8 printed pp.325-329 | **Yes** (on LCOx) | R `sensitivity`; UI §06 | Tornado on LCOx only. An NPV tornado would be a cheap next step. |
| Scenario analysis | Towler section 9.8 | **Yes** [v0.3] | `F.scenarios`; `assumptions.json` `scenarios` (base, grey price, pessimistic, optimistic 2030, every value sourced); UI §07 | - |
| Probabilistic (Monte Carlo) | Towler section 9.8 printed ~p.327 ("In Monte Carlo simulation, random numbers are generated ..."); Turton ch.10 triangular distributions, Table 10.6 (pdf 339-350) | **Yes** [v0.3] | `finance.monte_carlo`; R `uncertainty` (P10/P50/P90, P(in band), P(NPV>0)); UI §08 | PV, wind and H2-buffer ranges are **flagged** (no sourced range). The physics is held at the base design. |
| Risk register | Towler Table 1.1 printed p.12 ("Commercial risk assessment", "Process hazard analysis summary") | **Partial** | AI report "Risks to this answer"; flagged inputs | No formal register (likelihood x impact). Report text. |

### G. HSE, environment, regulatory

| Element | Source | Covered? | Where | Gap and fix |
|---|---|---|---|---|
| Hazard identification (toxicity, flammability, exposure limits) | Course Ch.2 slides 2-15 (LD50, TLV, PEL, LFL/UFL) | **Partial** [v0.3] | R `environment.items`: NH3 IDLH 300 ppm, PEL 50, REL 25, LEL/UEL 15/28% (NIOSH); UI §11 | Hydrogen flammability limits are not included: NIOSH has no H2 entry and there is no other verified source on file. |
| Major-hazard inventory | Seveso III Annex I Part 2 (H2 5/50 t, NH3 50/200 t) | **Yes** [v0.3] | R `environment.items`: H2 buffer vs thresholds; one day of NH3 output vs 200 t | NH3 storage is not sized. EU thresholds are used as a benchmark; the Oman equivalent is not on file. |
| HAZOP / FTA / FMEA | Course Ch.2 slides 24-27; Peters ch.2 printed pp.29-35; Towler section 10.7 | **No** (correctly) | - | Needs P&IDs, so it belongs to FEED (course W1-2 slide 14). At feasibility, state the preliminary hazards (section 11 of the app) and plan the HAZOP. |
| Emissions / CO2 | Course Ch.2 slides 29-32 | **Yes** [v0.3] | R `environment.co2_avoided_t_yr` (vs 2.4 t CO2/t grey NH3, IEA 2021), `grid_co2_t_yr`; UI §11 | - |
| Water use | Course location deck slide 11 | **Yes** [v0.3] | R `environment.water_m3_yr`, `water_m3_per_t_product` | Desalination brine and intake are not modelled. |
| Land use | - | **No** | - | Needs a sourced MW/km2 for PV and wind. |
| Permits / EIA / Hydrom land allocation | Course Ch.6 slide 9 (government policies) | **No** | - | Report text. |
| Plant layout / plot plan | Course W1-2 slide 19; location deck slides 21-59 | **No** (correctly) | - | FEED item. |

### H. Report

| Element | Source | Covered? | Where | Gap and fix |
|---|---|---|---|---|
| Structured feasibility report | Peters ch.11 Table 11-1 printed p.472; Towler section 1.4.2 Table 1.1 printed p.12; Seider section 23.1 printed pp.631-641; Turton ch.29-30 | **Partial** | UI §12 AI report (headline, drivers, risks, what changes, bottom line), guarded so it quotes only engine numbers | It does not yet cite the DCF, scenario or Monte Carlo numbers. The next step is to add them to `ai.facts()` and the template report. |

---

## 3. What was built in v0.3 (2026-09-30)

All numbers come from sourced inputs in `assumptions.json`. Where a source is missing, the input is flagged.

1. **After-tax DCF** (`finance.py`, R `profitability`, UI §04). It follows the course Ch.6 cash-flow
   conventions: 2-yr build, 50% first-year output, WC at 15% of TCI, straight-line depreciation over 7
   years, 15% Oman tax (PwC, reviewed 07 Jul 2026), no salvage. Outputs: NPV, IRR, simple and discounted
   payback, ROI, TCI, break-even price, break-even operating rate, and a cumulative cash-flow chart.
2. **Sourced product price options.** Renewable NH3 at 884.6 USD/t (H2Global pilot auction net price, Port
   of Rotterdam, 15 Jul 2024, x ECB 1.0907). Grey NH3 at 485 USD/t (USGS MCS 2025, printed p.128). A typed
   price overrides both.
3. **OPEX view** (R `opex`, UI §05 split). Fixed O&M per block, water, grid, stack and battery
   replacements, and the capital charge. It reconciles exactly with the annual cost (tested).
4. **AACE estimate class on CAPEX** (R `capex_estimate`, UI §02). Class 5, +/-30..50%, per Towler printed
   p.242.
5. **Scenario comparison** (`F.scenarios`, `/api/scenarios`, UI §07). Four named scenarios, every value
   sourced.
6. **Monte Carlo** (R `uncertainty`, UI §08). 500 triangular draws, seeded so results are reproducible.
   Reports P10/P50/P90 of LCOx, P(inside the published band) and P(NPV > 0).
7. **HSE / environment screen** (R `environment`, UI §11). Water, CO2 avoided vs grey NH3, grid CO2,
   Seveso-tier check on the H2 buffer and on NH3 storage, NH3 exposure and flammability limits.
8. Two stale UI claims fixed. The limitations said "most cost inputs are still flagged" (it is 5 of 46).
   The site note said "wind not corrected to the Global Wind Atlas" (it is corrected).
9. ENGINE.md contract updated to v0.3. Engine version bumped to 0.3.0.

**Tests:** 40 passed (31 engine + 9 app), up from 29. The new tests cover:
- the break-even price = LCOx identity;
- NPV / IRR / payback consistency (IRR = WACC exactly at NPV = 0);
- working capital netting to zero;
- sourced price options;
- OPEX reconciliation;
- the estimate band;
- Monte Carlo determinism and ordering;
- scenario direction;
- the environment arithmetic;
- the v0.3 contract keys;
- API price validation and the scenarios endpoint.

**Browser check:** desktop 1440 px and mobile 390 px, light and dark. No console errors, no horizontal
overflow.

**What the new blocks say (default app case: Duqm, 1 Mt NH3/yr, 2023 weather, battery):**
- LCOA is 1,326 USD/t, inside the published band (upper half).
- At the H2Global green price of 885 USD/t, NPV is -7.5 bn USD and IRR is 0.1%.
- The after-tax break-even price is 1,761 USD/t.
- The Monte Carlo gives P(NPV > 0) = 0%, and a 58% chance that LCOA lands inside the published band.
- Even the optimistic 2030 scenario (LCOA 994) has a negative NPV at 885 USD/t.

"Cost-competitive with the literature" and "profitable at today's contracted price" are two different
verdicts, and a feasibility report has to state both.

---

## 4. What remains (ranked by value for the report)

**v0.6 (2026-11-16) closed:** itemised TPC (Peters structure), income statement + yearly cash-flow table
reconciled with the DCF, break-even chart data, FCI breakdown with ISBL/OSBL and contingency (inside the CAPEX,
meets the 10% minimum), O2 credit (flagged, off), PVR / EAW / EAC, straight-line vs MACRS, Sohar and Sur sites.
New flagged inputs to close: Oman operator wage, N_np counts (take them from the PFD), start-up %, O2 price.

**v0.7 (2026-11-16) added:** ASME mechanical design block (`result["mech_design"]`). To close: verify the
flagged allowable stresses against ASME II-D or Towler Table 14.2, the cost coefficients and CEPCI basis against
Towler's cost table, the B36.10M walls; replace the judged loop pressure, converter productivity and separator
compositions with the HYSYS / FYP values; a refrigerated-tank cost source for NH3 storage.

1. **Bottom-up OSBL.** The v0.6 FCI breakdown is a proportional Table 6-9 split. Port, NH3 storage, desalination
   and grid connection are still not costed as their own items.
2. **Cost-year escalation (CEPCI)** to one cost year.
3. **AI report does not cite the DCF / scenario / MC numbers yet.** Fix: extend `ai.facts()` and the
   template.
4. **Site factor matrix** (port, water, land, community), in the style of the course's Perth case.
5. **Market section**: demand and offtake with sources.
6. **OPEX detail**: done in v0.6 (`economics.total_product_cost`), but the Oman operator wage is still a
   flagged placeholder (OMR 1,200/month); Sohar and Sur need site-factor scores.
7. **NPV tornado**, plant availability factor, hydrogen flammability data, land use, desalination brine.
8. **Flagged inputs still open**: 5 inputs, plus the PV, wind and H2-buffer Monte Carlo ranges.
9. Financing structure / IDC, only if the brief asks for it.

---

## 5. What Dr. Qyyum's brief may require that we can't know yet

The project brief and marking scheme are not on file. Before the report is written, ask for:

1. **Required deliverables**: a feasibility report only, or also FEED-stage items from the Week 1-2 deck
   (BEDD, PFD, H&MB, equipment list, P&ID, plot plan). The deck lists these as FEED, but projects in this
   course often ask for a PFD and H&MB anyway.
2. **Estimate method**: whether he expects a factored equipment-cost estimate (Peters Table 6-3 / Lang /
   Guthrie, as taught in Ch.6 and "Design and costs of equipments"). That would make it AACE Class 4, where
   the tool is currently Class 5.
3. **Economic conventions**: depreciation method (straight-line vs MACRS), tax rate, project life,
   construction period, discount rate / MARR. The tool uses the course Ch.6 examples; he may want others.
4. **Which profitability metrics are marked**, and whether he wants a break-even chart in the Ch.6 slide 7
   form.
5. **What counts as "AI"**: the optimiser and Monte Carlo, or the LLM report layer (already an open
   question in README).
6. **Safety / environment depth**: a preliminary hazard analysis, a HAZOP on one node, or the
   codes-and-standards assignment linked to the project.
7. **Report format and length**, individual vs group, the submission date (currently "~Week 10, TBC"), and
   whether a live demo counts.
8. **FYP overlap**: the same subject as CHPE5312. Get written clearance before submitting to either
   (README).

---

## Sources

- Course: Qyyum, CHPE5412 decks (extracted in `projects/study-app/extracted/CHPE5412/`): "Week 1 and 2 -
  Procedure for Carrying out a Plant and Process Design Project" (slides 3, 5-7, 9-10, 14, 19, 22-26);
  "Plant-Design-Chapter-1" (slides 7, 9-12, 16, 20, 23-26); "Chapter-2 General Design Considerations"
  (slides 1-36); "ch6 Analysis of Cost Estimation" (slides 2-3, 7, 9-19, 24-26, 51-55); "Plant
  location-Case-Study" (slides 1-59).
- Peters, M.S., Timmerhaus, K.D. and West, R.E. (2003) *Plant Design and Economics for Chemical
  Engineers*, 5th ed. Ch.2 printed pp.15-66; ch.3 p.74; ch.6 pp.226-278; ch.7 pp.279-318; ch.8 pp.319-357;
  ch.11 p.472.
- Towler, G. and Sinnott, R. (2021) *Chemical Engineering Design*, 3rd ed. Section 1.4.2 Table 1.1 printed
  p.12; section 7.2 p.241 (contingency); section 7.3.1 p.242 (AACE classes); section 9.6 ~pp.316-322;
  section 9.8 pp.325-329; section 10.7 (HAZOP).
- Turton, R. et al. *Analysis, Synthesis and Design of Chemical Processes*. Section 7.1 Tables 7.1-7.2
  (pdf 201-203); ch.8 Eq. 8.2 (pdf 246-247); ch.10 Monte Carlo (pdf 339-350); ch.29-30 reports.
- Seider, W.D. et al. (2016) *Product and Process Design Principles*, 4th ed. Section 1.3 printed pp.14-15;
  section 16.4 pp.444-449; section 17.4 p.510; section 23.1 pp.631-641.
- Industry and data: AACE RP 18R-97 (via Towler); PwC Worldwide Tax Summaries, Oman (reviewed 07 Jul
  2026); Port of Rotterdam, H2Global pilot auction (15 Jul 2024); ECB reference rate 15 Jul 2024;
  USGS MCS 2025 Nitrogen p.128; IEA (2021) Ammonia Technology Roadmap; NIOSH Pocket Guide (ammonia);
  Directive 2012/18/EU Annex I. Full strings are in `assumptions.json` `_sources`.
