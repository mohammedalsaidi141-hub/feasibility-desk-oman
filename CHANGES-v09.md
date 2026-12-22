# v0.9 (2026-12-06): the six gaps from coverage.md, closed in this order

Every gap keeps the existing API (new keys only; the bare engine API without `location` / `financing` behaves as
v0.8) and ends with the whole suite green (`python -m pytest -q`: 215 passed).

| # | Gap | What changed | Tests |
|---|---|---|---|
| 6 | Demo robustness | Engine work runs in the thread pool (it used to block the event loop: the 4-minute cold start and the two AI time-outs); engine results cached on disk (`data/cache/`, key = config + modification time of every engine/data file) with in-flight de-duplication; start-up warm-up of the demo path; every AI call hard-limited (`ASSISTANT_TIMEOUT_S`, 20 s) with the rule-based answer as fallback; `/healthz` shows cache and warm-up state. | `app/test_v09_demo.py` (8) |
| 1 | Location conditions | `locations.json` + `location.py`: per site electricity / water tariffs, gas price, land lease, one-time connection fee, zone regimes. Factored recipe rows tagged `tariff` take the site price (any product, custom included); PtX grid power takes the site tariff; land lease = Peters "rent" line in the TPC; connection fee capitalised. Unverified values are never used, missing ones listed per site. New location-only sites: Muscat (Rusayl), Al Mazunah. Site comparison ranks factored products by break-even. | `test_v09_location.py` (14) |
| 2 | Tax and incentives | CIT 15% re-verified (PwC, Jul 2026); tax holiday by regime (SEZ / FZ new enterprise 10 yr, RD 38/2025; Madayn 5 yr; legacy 25-30 yr as options); customs exempt or charged, never both; special-zone VAT. "Method provisional" banner replaced by the CHPE5412 ch.6 method (slides 2, 53, 14). | in `test_v09_location.py`; 3 old tests that asserted the placeholder were updated |
| 3 | Financing | `finance.financing`: debt share, nominal rate -> real, tenor, grace, annuity / equal principal, IDC capitalised, interest tax shield recomputed with the same holiday and loss rules, equity cash flows, equity IRR / NPV, DSCR, WACC identity (implied ke, or WACC built from ke). Project NPV stays the decision metric. | `test_v09_financing.py` (10) |
| 4 | Scenarios + tornado | Optimistic / Realistic / Pessimistic for every product (factored set in `assumptions.json scenario_sets`), all rows at the realistic selling price, NPV at the market price per row; NPV and IRR tornado (price held; utilisation and selling price included); new inputs `plant.utilisation`, `factored.feed_price_mult`. | `test_v09_scenarios.py` (12) |
| 5 | PDF report | `app/report_pdf.py`, `POST /api/report.pdf`, button in section 05: inputs, every Section 3 KPI, cash-flow chart and table, TPC, location panel + comparison, taxes, financing, scenarios, tornado, assumptions with sources, limitations. | `app/test_v09_report.py` (5) |

Audit (independent review of the finance maths and data, 2026-12-06) - fixed: Monte Carlo now applies utilisation;
PtX utilisation no longer upsizes the plant; a loan that outlives the plant is repaid by a balloon (with a warning);
the infrastructure quote reaches the income statement; low-DSCR warning; WACC-override note; statuses downgraded where
the page does not state the datum (Nama water unit, special-zone VAT after RD 38/2025, the FX page that could not be
re-opened); "site infrastructure" relabelled "water connection fee only"; start-up cost omission stated next to the
break-even. Regression tests added for each code fix.

Data provenance: `research/tax-incentives-2026-12-06.md`, `research/tariffs-land-gas-2026-12-06.md`.
Backups of every edited file: `*.bak-v09pre`.
