# -*- coding: utf-8 -*-
"""Build the CHPE5412 Feasibility Desk user guide (PDF) for Mohammed.
Numbers are the app's default case (Duqm, 600 t/d x LF 0.80 = 175,200 t/yr, 2023 weather, battery,
H2Global price) as produced by feasibility.py on 2026-11-11.
    python guide/make_guide.py
"""
import os
HERE = os.path.dirname(os.path.abspath(__file__))
OUT_PDF = os.path.join(HERE, 'Feasibility-Desk-Guide.pdf')

CSS = """
@page { size:A4; margin:16mm 16mm 16mm 16mm; }
body { font-family:'Segoe UI',Calibri,Arial,sans-serif; color:#1b1f24; font-size:10.3pt; line-height:1.5; }
h1 { font-size:22pt; margin:0 0 2mm; color:#0b3d5c; }
.sub { color:#5a6470; margin-bottom:6mm; }
h2 { font-size:14pt; color:#0b3d5c; border-bottom:2px solid #0b3d5c; padding-bottom:1mm; margin:7mm 0 3mm; page-break-after:avoid; }
h3 { font-size:11.2pt; margin:4mm 0 1.5mm; color:#123; page-break-after:avoid; }
table { border-collapse:collapse; width:100%; margin:2mm 0 3mm; font-size:9.4pt; page-break-inside:avoid; }
th { background:#0b3d5c; color:#fff; text-align:left; padding:1.6mm 2mm; }
td { border-bottom:1px solid #d5dbe1; padding:1.4mm 2mm; vertical-align:top; }
.box { background:#eef4f8; border-left:4px solid #0b3d5c; padding:3mm 4mm; margin:3mm 0; page-break-inside:avoid; }
.warn { background:#fff4e5; border-left:4px solid #d9822b; padding:3mm 4mm; margin:3mm 0; page-break-inside:avoid; }
.big { font-size:12pt; font-weight:600; }
ul { margin:1mm 0 2mm 5mm; padding-left:4mm; } li { margin-bottom:1mm; }
code { background:#f1f3f5; padding:0 2px; font-size:9pt; }
.pb { page-break-before:always; }
"""

BODY = """
<h1>Feasibility Desk: what the tool is and what it gives you</h1>
<div class="sub">CHPE5412 Plant &amp; Process Design project &middot; guide written 11 Nov 2026 &middot; open the tool at http://127.0.0.1:8000</div>

<div class="box"><span class="big">In one sentence.</span> Feasibility Desk is a <b>techno-economic feasibility tool</b> for
renewable Power-to-X plants in Oman. The case it is used on is the project question:
<b>is a green ammonia plant in Oman feasible?</b> The tool is not "an ammonia calculator": ammonia is the first
process loaded into a general feasibility method (weather &rarr; power &rarr; plant &rarr; cost &rarr; profit &rarr; risk &rarr; verdict).</div>

<h2>1. What makes it a feasibility tool (not an ammonia tool)</h2>
<p>A feasibility study answers four questions. The tool answers each one with numbers, and every number has a source:</p>
<table>
<tr><th>Feasibility question</th><th>How the tool answers it</th></tr>
<tr><td><b>Technical</b>: can the plant run on renewable power in Oman?</td><td>Simulates every hour of a real year (8,760 h, NASA POWER weather) for solar + wind &rarr; electrolyser &rarr; H2 buffer &rarr; synthesis loop, with a battery or the grid at night.</td></tr>
<tr><td><b>Economic</b>: what does the product cost to make?</td><td>CAPEX, OPEX and the levelised cost (LCOA, USD per tonne), checked against the published IRENA band 720 to 1,400 USD/t.</td></tr>
<tr><td><b>Financial</b>: does it make money?</td><td>After-tax cash flow over 25 years: NPV, IRR, payback, ROI, break-even (minimum selling) price.</td></tr>
<tr><td><b>Risk</b>: how sure are we?</td><td>Tornado sensitivity (&plusmn;20%), named scenarios, a Monte Carlo cost range, a safety and environment screen.</td></tr>
</table>
<p><b>Why it is general.</b> The process is one entry in a registry (<code>processes.py</code>). Green hydrogen is already a
second process (hidden in the app because the project is ammonia). Adding green methanol or e-SAF means a new entry plus its
sourced inputs; the weather, power, finance and risk parts are reused unchanged. The sites are also a list: any Oman location
with a latitude and longitude can be evaluated.</p>

<h2>2. What you put in (what you can change)</h2>
<table>
<tr><th>Input</th><th>Where in the app</th><th>Default</th><th>What it changes</th></tr>
<tr><td>Site</td><td>Step 1, Your plant</td><td>Duqm (Al Wusta)</td><td>The hourly sun and wind, so all costs. Options: Duqm, Thumrait, Masirah, Salalah, or any lat/lon.</td></tr>
<tr><td>Plant size</td><td>Step 1</td><td>600 t/d &times; 0.80 = 175,200 t/yr</td><td>Total CAPEX and revenue (cost per tonne is almost size-independent in the engine, see limits).</td></tr>
<tr><td>Weather year</td><td>Step 1</td><td>2023</td><td>Tests a good or bad weather year (2001 to 2024 available).</td></tr>
<tr><td>Night power</td><td>Step 1</td><td>Battery</td><td>Battery, grid power, or "ideal". Grid adds CO2 and grid cost.</td></tr>
<tr><td>Selling price</td><td>Step 1</td><td>885 USD/t (H2Global green auction, net)</td><td>NPV, IRR, payback. Also grey-ammonia price or any number you type.</td></tr>
<tr><td>MARR (minimum acceptable rate of return)</td><td>Step 3</td><td>16%/yr (Peters Table 8-1, new process technology)</td><td>NPV at MARR, the accept/reject decision (IRR vs MARR) and the price that earns the MARR. WACC still sets the cost per tonne.</td></tr>
<tr><td>Main costs (sliders)</td><td>Step 4, "Main costs"</td><td>Sourced values</td><td>PV, wind, electrolyser, synthesis cost, WACC, etc. Live recalculation.</td></tr>
<tr><td>Any of the 47 inputs</td><td>"Where the numbers come from"</td><td>assumptions.json</td><td>Every input has a source and year; you can override any of them.</td></tr>
<tr><td>Site factor weights and scores</td><td>Step 4, "Which site is best overall?"</td><td>Equal weights; 1-5 scores judged from 30 cited facts</td><td>Weighted total and rank of the 4 sites (land, port, water, grid, industry, climate, community + the tool's cost).</td></tr>
<tr><td>Plant-design checks</td><td>Step 5</td><td>NEOM reference, x = 0.65, CEPCI optional (2016-2023 values on file)</td><td>Capacity-factor CAPEX, HYSYS comparison values (typed or uploaded), constraints table.</td></tr>
</table>
<p>PV and wind sizes are <b>chosen by the optimiser</b> (it searches the cheapest mix per MW of electrolyser) unless you fix them.</p>

<h2>3. What the tool gives you, page by page</h2>
<h3>Step 1 &ndash; Your plant</h3><p>The design the optimiser picked: MW of solar, wind and electrolyser, battery size, H2 buffer size, synthesis capacity, and the capacity factors.</p>
<h3>Step 2 &ndash; What does it cost?</h3>
<ul><li><b>Is it cheap enough?</b> the levelised cost (LCOA) and the verdict against the published band (pass / below / above).</li>
<li><b>Where the money goes</b>: cost per tonne split into PV, wind, electrolyser, stacks, H2 buffer, battery, synthesis, water.</li>
<li><b>What the plant looks like</b>: the block flow chain.</li></ul>
<h3>Step 3 &ndash; Does it make money?</h3><p>Cash flow over the plant life, NPV, IRR, payback, ROI, minimum selling price, OPEX split, AACE Class 5 CAPEX range. <b>New:</b> a MARR box with the investment decision (accept if IRR &ge; MARR), NPV at MARR and the price needed to earn the MARR.</p>
<h3>Step 4 &ndash; What if...?</h3>
<ul><li><b>Main costs</b> sliders &middot; <b>What matters most</b> (tornado) &middot; <b>Ready-made scenarios</b> (base, grey price, pessimistic, optimistic 2030), now with NPV at MARR and the decision</li>
<li><b>Which site is cheapest?</b> all sites re-optimised and ranked &middot; <b>Which site is best overall?</b> (new) weighted factor matrix, every score linked to its source, weights and scores editable &middot; <b>Range of possible costs</b> (Monte Carlo P10/P50/P90) &middot; <b>Output through the year</b> (monthly, shows the Khareef effect)</li></ul>
<h3>Step 5 &ndash; Report and checks</h3>
<ul><li><b>AI summary</b> and a what-if chat (the AI explains; it never computes the numbers).</li>
<li><b>Safety and environment check</b>: NH3 exposure limits, Seveso III tiers, water use, CO2 avoided.</li>
<li><b>Is the plant size reasonable?</b> your capacity vs ACME Duqm and NEOM.</li>
<li><b>Cost check: scaling a known plant</b>: C<sub>n</sub> = C<sub>0</sub> f<sub>e</sub> (Q<sub>1</sub>/Q<sub>0</sub>)<sup>x</sup>, next to the bottom-up CAPEX.</li>
<li><b>Hand calculation check</b>: overall mass and energy balance; type HYSYS values, or <b>upload</b> the HYSYS workbook / stream table (.xlsx, .xls, .csv) or the downloadable template CSV. The tool matches streams by name (water, N2, NH3, O2, H2, electrolyser, compressors/ASU, reactor), shows the mapping, lets you correct it, and fills the % differences.</li>
<li><b>Design limits and report checklist</b>, and a <b>report map</b> export (every number in report-chapter order, from one run).</li>
<li><b>Where the numbers come from</b>: sources, unsourced inputs, and the tool's limits.</li></ul>

<h2 class="pb">4. What it says today: the answer to the project question</h2>
<p>Default case: Duqm, 175,200 t/yr, 2023 weather, battery at night, sold at 885 USD/t.</p>
<table>
<tr><th>Result</th><th>Value</th><th>Meaning</th></tr>
<tr><td>Levelised cost of ammonia (LCOA)</td><td><b>1,292 USD/t</b></td><td>Inside the IRENA 720 to 1,400 band (upper half): <b>technically and cost-wise credible</b>.</td></tr>
<tr><td>Hydrogen cost</td><td>5.16 USD/kg</td><td>At the electrolyser outlet.</td></tr>
<tr><td>Total CAPEX (bottom-up)</td><td>USD 1.91 bn</td><td>AACE Class 5, &plusmn;30 to 50%.</td></tr>
<tr><td>CAPEX by scaling NEOM (x = 0.65)</td><td>USD 2.73 bn</td><td>43% above bottom-up: explain it (NEOM includes financing, is in Saudi Arabia).</td></tr>
<tr><td>Design picked</td><td>PV 1.60 and wind 1.75 MW per MW electrolyser</td><td>Electrolyser runs at 76% capacity factor; loop at 80%; 25% of power curtailed.</td></tr>
<tr><td>NPV at 885 USD/t (at WACC 7.5%)</td><td><b>&minus;USD 1.26 bn</b></td><td>IRR about 0.5%: <b>not profitable at today's green price</b>.</td></tr>
<tr><td>Investment decision at MARR 16%</td><td><b>REJECT</b>, NPV at MARR &minus;USD 1.62 bn</td><td>IRR 0.5% &lt; MARR 16%. Earning the MARR needs a price of about 3,350 USD/t.</td></tr>
<tr><td>Minimum selling price</td><td><b>1,727 USD/t</b></td><td>The price at which NPV = 0 at WACC.</td></tr>
<tr><td>Biggest cost items (per t)</td><td>Wind 340, electrolyser 339, H2 buffer 219, PV 183</td><td>The H2 buffer cost is now sourced: 516 USD/kg (Papadias and Ahluwalia 2021).</td></tr>
<tr><td>Most sensitive input</td><td>Electrolyser energy use, then WACC</td><td>&plusmn;20% moves LCOA from 1,114 to 1,473.</td></tr>
<tr><td>Monte Carlo</td><td>P10 1,084 / P50 1,233 / P90 1,374</td><td>94% chance inside the band; 0% chance of NPV &gt; 0 at 885.</td></tr>
<tr><td>Cheapest site (LCOA)</td><td>Thumrait 1,037 &middot; Duqm 1,292 &middot; Masirah 1,443 &middot; Salalah 1,736</td><td>Inland Dhofar wins on sun + wind; Salalah loses to the Khareef.</td></tr>
<tr><td>Best site overall (factor matrix)</td><td>Duqm 4.19 &middot; Salalah 3.25 &middot; Thumrait 3.13 &middot; Masirah 1.58</td><td>Port, grid, Hydrom blocks and SEZAD outweigh Thumrait's cost lead (equal weights; 8 of 28 scores lack a verified fact).</td></tr>
<tr><td>Scenarios (LCOA)</td><td>Optimistic 2030: 959 &middot; Pessimistic: 1,606</td><td>Even the 2030 case has negative NPV at 885 USD/t and fails the MARR.</td></tr>
<tr><td>Environment</td><td>~1.8 m&sup3; water per t; large CO2 avoided vs grey NH3</td><td>No grid power used in the battery case.</td></tr>
</table>
<div class="box"><span class="big">Conclusion the tool supports:</span> green ammonia in Oman is <b>technically feasible and its cost is within the
published range</b>, but it is <b>not financially feasible at today's market price</b>. It breaks even only with a price near
1,730 USD/t (a contracted green premium) or with lower costs (2030 outlook, cheaper capital), and it clears a 16% MARR only near
3,350 USD/t. Inland Dhofar (Thumrait) is cheapest, but on all factors together Duqm is the best site, which supports the project's choice. That is a valid feasibility conclusion: "not yet, and here is what would change it".</div>

<h2>5. What you still need to change or decide before submitting</h2>
<div class="warn"><b>The CHPE5412 brief and marking scheme are not on file.</b> Due around Week 10 (15 to 19 Nov). Everything below depends on what Dr Qyyum asks for (full list in DOCTOR-QUESTIONS.md).</div>
<table>
<tr><th>#</th><th>Item</th><th>Why it matters</th><th>What to do</th></tr>
<tr><td>1</td><td>Get the brief and rubric</td><td>Decides whether equipment design, control, HAZOP are needed</td><td>Ask the doctor; the report map follows his structure.</td></tr>
<tr><td>2</td><td>Which CAPEX method is primary</td><td>Bottom-up 1.91 bn vs scaled 2.73 bn (43% apart)</td><td>Pick one, explain the gap. CEPCI 2019-2023 is now on file (2023 = 797.9); 2024 is paywalled.</td></tr>
<tr><td>3</td><td>H2 buffer cost year</td><td>Now sourced (516 USD/kg, ~2019 USD); about 17% of the cost per tonne</td><td>Decide whether to escalate to 2023 with CEPCI (~678 USD/kg, LCOA ~1,358 instead of 1,292).</td></tr>
<tr><td>4</td><td>Finance conventions and MARR</td><td>25 yr, 7.5% real WACC, MARR 16%, 50% in year 1, 15% tax, 7-yr depreciation</td><td>Confirm against his slides; ask which MARR he wants (G10 used 8%; Peters gives 8-16% low risk, 16-24% new technology).</td></tr>
<tr><td>5</td><td>"Not profitable" as the conclusion</td><td>NPV negative and REJECT at MARR in every scenario at 885 USD/t</td><td>Confirm it is acceptable; frame with the break-even price and 2030 case.</td></tr>
<tr><td>6</td><td>Site choice</td><td>Cheapest is Thumrait; best overall is Duqm (factor matrix)</td><td>Check the matrix weights and the 6 unverified facts (Hydrom round 3, Duqm IWP, Thumrait distance, Dhofar wind farm, Masirah blocks, Salalah IWP) before citing them.</td></tr>
<tr><td>7</td><td>HYSYS comparison</td><td>Hand-calc vs simulation % difference</td><td>Upload the HYSYS export (or the template) and check the stream mapping; the reader was tested on synthetic files only.</td></tr>
<tr><td>8</td><td>3 unsourced inputs</td><td>Must be stated in the report</td><td>Stack replacement fraction, wind shear, tracker angle (the buffer cost and O&amp;M are now sourced).</td></tr>
<tr><td>9</td><td>What counts as "AI"</td><td>Optimiser + Monte Carlo, or the AI summary/chat</td><td>Ask; keep or hide Step 5's AI summary.</td></tr>
</table>

<h2>6. Limits to state honestly in the report</h2>
<ul>
<li><b>No economies of scale in the engine</b>: unit costs are per kW and per t/yr, so cost per tonne is the same at 175 kt/yr and 700 kt/yr. Only the scaling panel changes cost with size.</li>
<li>Class 5 estimate (&plusmn;30 to 50%), screening level, no equipment list.</li>
<li>No unit-by-unit balances, heat integration, equipment sizing, control or HAZOP: those are HYSYS / hand work.</li>
<li>Brine and waste water, ammonia storage, port and desalination (OSBL) are not modelled; no contingency added.</li>
<li>Weather is one year at a time from NASA POWER, wind scaled to the Global Wind Atlas.</li>
<li>Site-matrix scores and weights are judgements made from cited facts, not published numbers; MARR is Peters' nominal after-tax guidance applied to real cash flows (conservative).</li>
<li>Costs are not escalated to one cost year (most inputs 2023 USD; the H2 buffer ~2019 USD).</li>
</ul>

<h2>7. Files</h2>
<table>
<tr><th>File</th><th>What it is</th></tr>
<tr><td>README.md</td><td>Short technical summary and version history.</td></tr>
<tr><td>ENGINE.md</td><td>Every input and output key, finance conventions.</td></tr>
<tr><td>CASE-STUDY-GAP.md</td><td>Last year's G10 report, section by section, against what the tool covers.</td></tr>
<tr><td>DOCTOR-QUESTIONS.md</td><td>The 14 questions for Dr Qyyum, each with what it would change.</td></tr>
<tr><td>FEASIBILITY-CHECKLIST.md</td><td>Coverage against the textbooks (Towler, Peters) and the course.</td></tr>
<tr><td>assumptions.json</td><td>All 47 inputs with source and year, plus the site facts and scores.</td></tr>
</table>
"""


def main():
    from playwright.sync_api import sync_playwright
    html = '<!doctype html><html><head><meta charset="utf-8"><style>%s</style></head><body>%s</body></html>' % (CSS, BODY)
    open(os.path.join(HERE, 'Feasibility-Desk-Guide.html'), 'w', encoding='utf-8').write(html)
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page()
        pg.set_content(html, wait_until='load')
        pg.pdf(path=OUT_PDF, format='A4', print_background=True)
        pg.set_viewport_size({'width': 900, 'height': 1200})
        pg.screenshot(path=os.path.join(HERE, 'preview.png'), full_page=True)
        b.close()
    print(OUT_PDF)


if __name__ == '__main__':
    main()
