/* Feasibility Desk front end (UI v3, "Direction 2b"). Vanilla JS, hand-drawn SVG charts, MapLibre map (static/oman-map.js).
   Every number on screen comes from the /api responses, i.e. from the engine. The only client-side arithmetic is the
   "change since base case" chips (plain subtraction of two engine outputs) and unit display (t -> kt, USD -> USD bn). */
(() => {
  "use strict";
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => Array.from(el.querySelectorAll(s));
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const fmt = (n, d = 0) => (n == null || !isFinite(n)) ? "-" : Number(n).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
  const pct = (x, d = 0) => (x == null || !isFinite(x)) ? "-" : fmt(x * 100, d) + "%";
  const sub = (s) => esc(s).replace(/CH3OH/g, "CH₃OH").replace(/\(NH2\)2/g, "(NH₂)₂").replace(/H2/g, "H₂").replace(/NH3/g, "NH₃").replace(/O2/g, "O₂");
  // stacked fraction (HTML); paren=true wraps it in tall brackets for a following exponent
  const frac = (a, b, paren) => `${paren ? '<span class="fb">(</span>' : ""}<span class="frac"><span>${a}</span><span>${b}</span></span>${paren ? '<span class="fb">)</span>' : ""}`;
  // display-only: engine notes are plain text ("N_OL = (a + b x c)^0.5 -> ..."); show them in math notation
  // (real sub/superscripts, ×, →) and drop internal code identifiers. Returns HTML; never changes a number.
  const mathy = (s) => sub(s)
    .replace(/\s*\((?:same as )?[a-z]+(?:\.[a-z_]+|_[a-z_]+_usd)\)/g, "")
    .replace(/\s*Same (?:numbers|figures?) as [a-z]+\.[a-z_]+/g, "")
    .replace(/\bN_([A-Za-z]+)\b/g, "N<sub>$1</sub>")
    .replace(/\b([A-Za-z]{1,2})_(\{?)([A-Za-z0-9]{1,3})\2\b/g, "$1<sub>$3</sub>")
    .replace(/\^(?:\((-?[0-9.]+)\)|(-?[0-9.]+|[A-Za-z]))/g, (m, a, b) => `<sup>${a || b}</sup>`)
    .replace(/ x (?=[\d(A-Za-z])/g, " × ")
    .replace(/ -&gt; /g, " → ")
    .replace(/(^|[\s(])([A-Za-z]{2,5}) \/ ([0-9.]+ ?[a-z]{0,2})(?=[\s(;,.]|$)/g, (m, p, a, b) => p + frac(a, b.trim()));
  const COLORS = { Electrolyser: "--c-el", "Electrolyser stacks": "--c-stack", PV: "--c-pv", Wind: "--c-wind", Synthesis: "--c-syn",
    "H2 buffer": "--c-buf", Battery: "--c-bat", "Grid power": "--c-grid", Water: "--c-water", "Process plant": "--c-syn" };
  const cssv = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
  // factored products bring their own cost lines (raw materials, utilities): give each a stable colour from the palette
  const XTRA = ["--c-pv", "--c-wind", "--c-water", "--c-grid", "--c-bat", "--c-buf", "--c-stack", "--c-el"];
  const col = (item) => cssv(COLORS[item] || XTRA[[...String(item)].reduce((h, ch) => (h * 31 + ch.charCodeAt(0)) >>> 0, 7) % XTRA.length]);
  const motionOK = () => !window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  const RANGES = {
    "electrolyser.capex_usd_per_kw": [300, 2500, 10], "pv.capex_usd_per_kw": [250, 1200, 5],
    "wind.capex_usd_per_kw": [600, 2200, 10], "plant.wacc": [0.03, 0.15, 0.0025],
    "electrolyser.kwh_per_kg_h2": [42, 65, 0.5], "synthesis.capex_usd_per_tpa": [300, 1500, 4],
    "factored.capex_mult": [0.5, 2, 0.01], "factored.maintenance_frac": [0.02, 0.15, 0.0025], "finance.tax_rate": [0, 0.4, 0.005],
  };
  // inputs stored as fractions but shown in % on the sliders
  const PCT_KEYS = new Set(["plant.wacc", "factored.maintenance_frac", "finance.tax_rate"]);
  const isFact = () => !!(proc() && proc().engine === "factored");
  const caps = () => new Set((proc() && proc().capabilities) || []);
  const hasCap = (c) => caps().has(c);
  const unitT = () => (S.res ? S.res.unit : (proc() ? proc().unit : "USD/t"));
  const S = { meta: null, cfg: null, res: null, cmp: null, reportKey: null, chat: [], seq: 0, dc: null, dcIn: {}, dcSeq: 0,
    base: null, baseCfg: null, cmpErr: null, scenErr: null, view: 1, map: null, flownTo: null,
    sm: null, smErr: null, smIn: { weights: {}, scores: {} }, smSeq: 0, simImp: null, simFile: null, simMapping: null };

  // ------------------------------------------------------------------ plain-language display maps (API unchanged)
  const PLABEL = {
    "plant.wacc": "Cost of capital (WACC)", "plant.life_yr": "Plant lifetime", "plant.hub_height_m": "Turbine height",
    "plant.wind_shear_alpha": "Wind increase with height (shear exponent)", "pv.capex_usd_per_kw": "Solar build cost",
    "pv.opex_usd_per_kw_yr": "Solar upkeep per year", "pv.tracking": "Panels turn to follow the sun", "pv.tracker_max_deg": "Max panel tilt",
    "pv.albedo": "Ground reflectivity (albedo)", "pv.noct_c": "Panel working temperature (NOCT)", "pv.temp_coeff_per_c": "Power lost per degree of heat",
    "pv.system_losses": "Solar wiring and dust losses", "pv.inverter_eff": "Inverter efficiency (DC to AC)", "wind.capex_usd_per_kw": "Wind build cost",
    "wind.opex_usd_per_kw_yr": "Wind upkeep per year", "wind.losses": "Wind losses (wake, downtime)", "wind.cut_in_ms": "Wind speed to start turning",
    "wind.rated_ms": "Wind speed for full power", "wind.cut_out_ms": "Wind speed where turbines shut down",
    "electrolyser.capex_usd_per_kw": "Electrolyser build cost", "electrolyser.opex_frac": "Electrolyser upkeep",
    "electrolyser.kwh_per_kg_h2": "Electricity per kg of hydrogen", "electrolyser.min_load_frac": "Electrolyser minimum output",
    "electrolyser.stack_life_h": "Stack life (hours before replacement)", "electrolyser.stack_replacement_frac": "Stack replacement cost",
    "synthesis.capex_usd_per_tpa": "Ammonia unit build cost", "synthesis.opex_frac": "Ammonia unit upkeep",
    "synthesis.kwh_per_t_nh3": "Electricity per tonne of ammonia", "synthesis.min_load_frac": "Ammonia unit minimum output",
    "synthesis.h2_t_per_t_nh3": "Hydrogen needed per tonne of ammonia", "storage.h2_buffer_usd_per_kg": "Hydrogen storage cost",
    "storage.h2_buffer_opex_frac": "Hydrogen storage upkeep", "battery.capex_usd_per_kwh": "Battery cost", "battery.opex_frac": "Battery upkeep",
    "battery.rte": "Battery efficiency (energy back out vs in)", "battery.life_yr": "Battery life", "grid.price_usd_per_mwh": "Grid electricity price",
    "grid.co2_kg_per_mwh": "Grid CO2 per MWh", "water.l_per_kg_h2": "Water per kg of hydrogen", "water.usd_per_m3": "Water cost (desalinated)",
    "finance.tax_rate": "Company tax rate", "finance.construction_yr": "Years to build", "finance.first_year_capacity_frac": "Output in the first year (ramp-up)",
    "finance.working_capital_frac": "Cash kept for running the plant (% of total investment)", "finance.depreciation_yr": "Years to write off the equipment",
    "finance.salvage_frac": "Scrap value at the end (% of plant cost)", "finance.marr": "Minimum acceptable rate of return (MARR)",
    "taxes.vat_rate": "VAT rate", "taxes.customs_duty_rate": "Customs duty rate (on imported equipment)", "taxes.loss_cf_years": "Years a tax loss can be carried forward",
    "factored.capex_mult": "Build cost multiplier (1 = as entered)", "factored.maintenance_frac": "Maintenance per year (% of plant cost)",
  };
  const GROUPS = { plant: "Whole plant & finance basis", pv: "Solar panels", wind: "Wind turbines", electrolyser: "Electrolysers (make hydrogen)",
    synthesis: "Ammonia unit (Haber-Bosch)", storage: "Hydrogen storage", battery: "Battery", grid: "Grid power", water: "Water",
    finance: "Tax, build time & accounting", tpc: "Total product cost factors", economics: "Economics",
    taxes: "VAT, duty & tax losses", factored: "Factored estimate" };
  const NIGHT = {
    battery: { label: "Battery", hint: "a battery keeps the ammonia unit running overnight" },
    grid: { label: "Buy grid power", hint: "buy grid power at night. Its cost and CO2 are counted" },
    ideal: { label: "Ideal (free)", hint: "assumes night power costs nothing. Unrealistic (best case), kept for comparison" },
  };
  const ITEM = { Electrolyser: "Electrolysers", "Electrolyser stacks": "Stack replacements", PV: "Solar", Synthesis: "Ammonia unit", "H2 buffer": "Hydrogen storage", "Process plant": "Plant (capital + maintenance)" };
  const SCEN_LABEL = { base: "Base case (your current inputs)", grey_price: "Compared with today's grey (fossil) ammonia price",
    capex_low: "Build cost 30% lower", capex_high: "Build cost 30% higher", wacc_9: "Cost of capital (WACC) 9%",
    pessimistic: "Pessimistic: cost of capital 9%, 2024 high build costs", outlook_2030: "Optimistic 2030: cost of capital 5%, cheaper electrolysers" };
  const itemName = (i) => ITEM[i] || i;
  const ITEM_KEY = { Electrolyser: "electrolyser.capex_usd_per_kw", PV: "pv.capex_usd_per_kw", Wind: "wind.capex_usd_per_kw", Synthesis: "synthesis.capex_usd_per_tpa",
    "Electrolyser stacks": "electrolyser.stack_replacement_frac", "H2 buffer": "storage.h2_buffer_usd_per_kg", Battery: "battery.capex_usd_per_kwh",
    Water: "water.usd_per_m3", "Grid power": "grid.price_usd_per_mwh", "Process plant": "factored.capex_mult" };
  const VSHORT = { feasible: "feasible", marginal: "borderline", not_feasible: "too expensive", check: "check inputs",
    pass: "within the published range", above_band: "above the published range (too expensive)", below_band: "below the published range (check inputs)", fail: "" };
  // regions for sites whose engine name has no "(region)" part
  const REGION = { "Masirah Island": "Ash Sharqiyah South", Sohar: "North Al Batinah", Sur: "Ash Sharqiyah South", Duqm: "Al Wusta", Salalah: "Dhofar", Thumrait: "Dhofar, inland" };
  // labels drawn under the pin so near neighbours do not overlap (Salalah sits just south of Thumrait)
  const PLACE = { Salalah: "below", Duqm: "below", "Masirah Island": "side" };
  const LIMITS = {
    "One weather year of NASA POWER hourly data (8760 h); change the year to see inter-annual spread.":
      "Uses one year of NASA POWER hourly weather (8760 hours). Change the weather year to see how much years differ.",
    "3 of the inputs (and the PV / wind Monte Carlo ranges) still have no verified source - they are flagged wherever they are used.":
      "3 inputs, plus the solar and wind ranges in the uncertainty check, have no published source yet. They are flagged wherever they are used.",
    "Levelised cost = overnight capex + O&M annualised at a real WACC. The DCF adds Oman's 15% tax, a 2-year build, working capital and a first-year ramp, but no debt structure, inflation, land lease or export logistics (port, shipping).":
      "Cost per tonne (levelised cost) = build cost + upkeep, spread over the plant's life at a real cost of capital (WACC, inflation excluded). The profit view adds Oman's 15% tax, a 2-year build, running cash and a slow first year. It leaves out loans, inflation, land rent, and export costs (port, shipping).",
    "Capex is a capacity-factored AACE Class 5 estimate (-20..-50% / +30..+100%): no equipment list, no location factor for Oman.":
      "The build cost is a rough AACE Class 5 estimate (could be 20 to 50% lower or 30 to 100% higher). There is no equipment list and no Oman location factor.",
    "Monte Carlo varies cost and finance inputs only; the hourly physics is held at the base design.":
      "The uncertainty check (Monte Carlo) varies costs and finance only. The weather and plant design stay fixed.",
    "The optimiser searches PV and wind at 0.1 MW-per-MW steps up to 3x the electrolyser; plant scale is assumed near-linear.":
      "The tool tries solar and wind in steps of 0.1 MW per MW of electrolyser, up to 3 times the electrolyser. Bigger plants are assumed to cost roughly in proportion to size.",
  };

  // ------------------------------------------------------------------ glossary (tooltips + glossary panel)
  const GLOSS = {
    lcoa: ["Levelised cost (LCOA, LCOH, LCOX)", "The yearly repayment of the build cost (at the cost of capital) plus maintenance, feedstock and utilities, divided by the tonnes made per year. It leaves out labour, overhead, insurance, royalties, general expenses, tax and the build years: those are added on the way to the break-even price (see the cost-to-break-even bridge in §02). LCOA is the name for ammonia, LCOH for hydrogen; LCOX is the general name."],
    lcoh: ["LCOH (levelised cost of hydrogen)", "The full cost of one kg of hydrogen as it leaves the electrolysers, before it is turned into ammonia."],
    capex: ["CAPEX", "The one-off cost to build the plant."],
    aace: ["AACE Class 5", "The roughest cost-estimate class, used at the idea stage. The real cost could be well below or above the point estimate."],
    opex: ["OPEX", "The yearly cost to run the plant (staff, upkeep, water, grid power). Fixed OPEX is paid regardless of output; variable OPEX rises with output."],
    om: ["O&M", "Operation and maintenance, i.e. upkeep."],
    capital_charge: ["Capital charge", "The part of each tonne's cost that pays back the build cost with interest."],
    cf_el: ["Capacity factor", "How much of the year a machine effectively runs at full power (e.g. 30% for solar). Not the same as the cost-scaling rule in the cost check in §02."],
    curtail: ["Curtailment", "Solar or wind power that is made but cannot be used, so it is thrown away."],
    wacc: ["WACC (weighted average cost of capital)", "The yearly return that the banks and investors who fund the plant expect, averaged together. It works like an interest rate on the money. 'Real' means inflation is removed. A higher WACC makes future profits worth less today."],
    npv: ["NPV (net present value)", "All future profits minus the build cost, converted to today's money and added up. Above zero means the project earns more than its cost of capital (WACC)."],
    irr: ["IRR (internal rate of return)", "The yearly return the project earns. Compare it with WACC: higher is good."],
    marr: ["MARR (minimum acceptable rate of return)", "The lowest yearly return an investor will accept for this level of risk (Peters Table 8-1). Rule: accept the project if IRR is at least MARR, which is the same as NPV at MARR being zero or more. It is a hurdle for the decision; the cost per tonne still uses WACC."],
    site_matrix: ["Site factor matrix", "A table that scores each site from 1 to 5 on several factors (land, port, water, grid, industry, climate, community, cost), multiplies each score by a weight and adds them up. The highest weighted total is the best overall site."],
    payback: ["Payback period", "Years until the money spent is earned back, counted from start-up, ignoring interest."],
    dpayback: ["Discounted payback", "Years until the money is earned back when interest is counted (future money is worth less)."],
    roi: ["ROI (return on investment)", "Average yearly profit divided by the total investment."],
    breakeven: ["Break-even price", "The selling price at which the after-tax NPV is exactly zero, with every textbook running cost included (labour, overhead, insurance, local taxes, royalties, general expenses), by-product sales counted, and any VAT or duty that cannot be recovered. It is higher than the levelised cost because it also has to cover labour, overheads, the build years, the cash kept for running the plant and tax (the bridge in §02 shows each step)."],
    margin: ["Profit margin (markup)", "How much is added on top of the break-even price: selling price = break-even × (1 + margin). 20% on a break-even of 1,000 gives 1,200. The margin cannot be negative, so the price never goes below break-even."],
    acct_be: ["Accounting break-even", "The total product cost of one tonne in a normal year (depreciation included, no tax, no interest). A simpler, secondary figure: the NPV break-even is the one the price is built on."],
    market: ["Market reference price", "A published price that buyers pay for this product today (read-only, with its source). If the break-even is below it, the plant can compete; if above, it cannot sell at a profit at market prices."],
    vat: ["VAT", "Value added tax, 5% in Oman since April 2021. VAT on sales is collected from buyers and paid to the Tax Authority, so it is not a cost. Exports are zero-rated (0%). VAT paid on purchases is normally recovered; if it cannot be recovered it becomes a cost and raises the break-even."],
    factored: ["Factored estimate", "The textbook way to cost a plant early on (Peters, Turton, Sinnott): scale a known plant's cost to your size with the six-tenths rule, then add running costs from the raw materials and utilities per tonne and fixed costs as percentages of the plant cost."],
    bor: ["Break-even operating rate", "The lowest % of full output that still covers the fixed costs at this price."],
    tci: ["TCI / FCI", "Total capital investment: everything needed up front, including running cash. FCI (fixed capital investment) is the plant itself."],
    tpc: ["TPC (total product cost)", "Every yearly cost of making the product: direct production costs (raw materials, utilities, labour, upkeep), fixed charges (depreciation, insurance, local taxes), plant overhead and general expenses."],
    tr: ["TR (total revenue)", "Money in from sales each year: tonnes sold times the selling price, plus any by-product credit."],
    gross_profit: ["Gross profit", "Total revenue minus total product cost, before income tax."],
    net_profit: ["Net profit", "Gross profit minus income tax: what the owners keep each year."],
    pvr: ["PVR (present value ratio)", "Present value of the money coming in divided by the present value of the money going out. Above 1 means the project pays for itself with interest."],
    eaw: ["EAW (equivalent annual worth)", "The NPV spread evenly over the plant's life as a yearly amount. Above zero is good."],
    macrs: ["MACRS", "Modified Accelerated Cost Recovery System: a tax depreciation schedule that writes off more of the equipment in the early years than straight-line depreciation, so less tax is paid early."],
    o2_credit: ["Oxygen by-product credit", "The electrolysers also make about 8 kg of oxygen per kg of hydrogen. If it can be sold, it earns a small extra income."],
    working_capital: ["Working capital", "Cash kept on hand to run the plant (stock, bills)."],
    dcf: ["DCF (discounted cash flow)", "Year-by-year money in and out, converted to today's value."],
    load_factor: ["Load factor", "Yearly output divided by what the plant would make running flat out all year. Here 0.80, i.e. the output of about 292 full days, which allows for downtime and maintenance."],
    nameplate: ["Nameplate capacity", "The maximum a unit can make when running flat out."],
    electrolyser: ["Electrolyser", "Splits water into hydrogen and oxygen using electricity. Its stacks wear out and are replaced."],
    haber_bosch: ["Haber-Bosch / synthesis loop", "The ammonia unit, where hydrogen and nitrogen (from an air separation unit) react over an iron catalyst at high pressure and temperature to make ammonia. It runs best at steady output, so it cannot follow the sun and wind directly."],
    h2_buffer: ["H2 buffer", "Hydrogen storage that evens out supply when sun and wind change."],
    green_grey: ["Green vs grey ammonia", "Green ammonia uses renewable power. Grey ammonia uses natural gas and emits CO2."],
    band: ["Published range", "The range of costs that published studies found for similar plants. The verdict says where your cost falls in it."],
    tornado: ["Sensitivity / tornado chart", "Changes one input at a time (20% down, 20% up) to see which matters most. The longest bar matters most."],
    monte_carlo: ["Monte Carlo", "Runs the model many times with random inputs to show the likely range of results."],
    p10p90: ["P10 / P50 / P90", "10% of runs fall below P10. P50 is the middle. 90% of runs fall below P90."],
    triangular: ["Triangular range", "A random input with a low, a most-likely and a high value."],
    khareef: ["Khareef", "The south-west monsoon season in Dhofar (June to September). Clouds cut solar output; wind rises."],
    cepci: ["CEPCI", "Chemical Engineering Plant Cost Index, used to bring an old plant cost up to today's prices."],
    scaling: ["Six-tenths rule / scaling exponent", "Bigger plants cost less per tonne. Cost grows with (size ratio) to the power x, usually about 0.6."],
    lhv: ["LHV", "Lower heating value: the usable energy content of a fuel."],
    closure: ["Mass closure", "How well mass in equals mass out in a balance (100% is perfect)."],
    hazop: ["HAZOP", "A detailed, line-by-line safety study done later in design. Not done here."],
    tier: ["Upper / lower tier", "Major-hazard storage limits (Seveso-type). Above them, stricter safety rules apply."],
    msp: ["MSP", "Minimum selling price, the same idea as the break-even price."],
    noct: ["NOCT", "The normal working temperature of a solar panel. Hotter panels make less power."],
    albedo: ["Albedo", "How much light the ground reflects."],
    windspeeds: ["Cut-in / rated / cut-out speed", "The wind speeds where a turbine starts, reaches full power, and shuts down for safety."],
    rte: ["Round-trip efficiency", "The share of energy you get back out of a battery."],
    asu: ["ASU (air separation unit)", "Takes nitrogen out of air for the ammonia unit."],
  };
  const SLIDER_GLOSS = { "plant.wacc": "wacc", "electrolyser.capex_usd_per_kw": "electrolyser", "electrolyser.kwh_per_kg_h2": "electrolyser",
    "synthesis.capex_usd_per_tpa": "haber_bosch" };
  const info = (k, extra = "") => GLOSS[k] ? `<button type="button" class="info" data-gloss="${k}"${extra} aria-label="What is ${esc(GLOSS[k][0].split(" (")[0])}?"></button>` : "";

  async function api(path, body) {
    const r = await fetch(path, body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) { const e = new Error(data.detail || ("HTTP " + r.status)); e.status = r.status; throw e; }
    return data;
  }
  const proc = () => S.meta.processes.find((p) => p.id === S.cfg.process);
  const params = () => S.meta.parameters[S.cfg.process] || [];
  const pdef = (k) => params().find((p) => p.key === k);
  const plabel = (k) => PLABEL[k] || (pdef(k) || { label: k }).label;
  const valueOf = (k) => (k in S.cfg.overrides ? S.cfg.overrides[k] : (pdef(k) || {}).value);
  const cfgKey = () => JSON.stringify(S.cfg);
  const tpy = (t) => t >= 999500 ? fmt(t / 1e6, 2) + " Mt" : fmt(t / 1e3, t >= 99950 ? 0 : 1) + " kt";
  const siteShort = (s) => String(s || "").split(" (")[0];
  const isNH3 = () => S.cfg && S.cfg.process === "green_ammonia";
  const prodName = () => (S.res && S.res.process && S.res.process.name) || (S.cfg && S.cfg.product && S.cfg.product.name) || (proc() ? proc().name : "product");
  const prodWord = () => prodName().toLowerCase();
  const siteRegion = (name) => { const m = /\(([^)]+)\)/.exec(name || ""); return m ? m[1] : (REGION[siteShort(name)] || ""); };
  const siteMeta = (name) => S.meta.sites.find((s) => s.name === name) || {};

  function siteList() {
    const p = proc() || {}, m = S.meta;
    const ids = p.sites || (m.sites_by_process && m.sites_by_process[p.id]);
    return Array.isArray(ids) && ids.length ? m.sites.filter((s) => ids.includes(s.name)) : m.sites;
  }
  function defaultCfg(process = "green_ammonia") {
    const p = S.meta.processes.find((x) => x.id === process);
    const list = (p && (p.sites || (S.meta.sites_by_process || {})[process])) || null;
    let site = S.meta.default_site;
    if (Array.isArray(list) && list.length && !list.includes(site)) site = list[0];
    const c = { process, site, capacity_tpa: p.default_capacity, year: S.meta.default_year,
      night_power: "battery", overrides: {}, design: { mode: "optimise" },
      economics: { depreciation: "straight_line", o2_credit: false },
      margin: (S.meta.pricing || {}).default_margin != null ? S.meta.pricing.default_margin : 0.2, breakeven_rate: "wacc",
      taxes: { sales: p.default_sales || "export" }, market_ref: null, location: {}, financing: {} };
    if (process === "custom") c.product = customFrom("methanol");
    return c;
  }
  // a custom product starts as an editable copy of a factored preset; every copied value keeps its source (and flag)
  function customFrom(presetId) {
    const p = S.meta.processes.find((x) => x.id === presetId) || S.meta.processes.find((x) => x.id === "custom");
    const d = JSON.parse(JSON.stringify((p && p.definition) || {}));
    return { name: presetId === "custom" ? "My product" : `My product (from ${p.name.toLowerCase()})`, formula: "product",
      raw_materials: d.raw_materials || [], utilities: d.utilities || [], byproducts: d.byproducts || [],
      capex: d.capex || { method: "fci", fci_usd: 1e8, src: "user input" }, n_np: d.n_np != null ? d.n_np : 10, n_p: d.n_p || 0,
      n_np_src: d.n_np_src || "user input", market_price: null, market_src: "user input",
      ...(d.utilities_note ? { utilities_note: d.utilities_note } : {}) };
  }

  // ------------------------------------------------------------------ capacity slider (log scale 50 kt - 2 Mt)
  const CAP_LO = 5e4, CAP_HI = 2e6;
  const capToR = (v) => Math.round(1000 * Math.log(Math.min(CAP_HI, Math.max(CAP_LO, v)) / CAP_LO) / Math.log(CAP_HI / CAP_LO));
  const rToCap = (r) => { const v = CAP_LO * Math.pow(CAP_HI / CAP_LO, r / 1000); return Math.round(v / (v >= 1e6 ? 1e4 : 1e3)) * (v >= 1e6 ? 1e4 : 1e3); };

  // ------------------------------------------------------------------ inputs (static parts)
  function buildStatic() {
    const m = S.meta;
    $("#engineChip").textContent = "Calculator " + m.engine.split(" - ")[0];
    $("#engineChip").title = "The calculator behind every number (" + m.engine + "). It is a fixed Python model and gives the same answer for the same inputs.";
    const ai = $("#aiChip");
    ai.classList.add(m.llm === "off" ? "off" : "live");
    ai.lastChild.textContent = m.llm === "off" ? "AI off (simple rules only)" : "AI assistant on";
    ai.title = m.llm === "off" ? "No AI model here. The report is a fill-in template, and what-if questions are read by simple word rules." : "A small AI model (gpt-4o-mini class) reads the model's results. It cannot calculate or invent numbers.";

    // one product only (green ammonia); the engine/API still accept green_hydrogen, the UI does not offer it
    $("#sites").addEventListener("click", (e) => { const b = e.target.closest(".srow"); if (!b) return; chooseSite(b.dataset.site, true); });
    $("#year").innerHTML = m.years.map((y) => `<option>${y}</option>`).join("");
    $("#year").addEventListener("change", (e) => { S.cfg.year = +e.target.value; syncInputs(); run(); });
    $("#nightMode").innerHTML = m.night_modes.map((n) => { const d = NIGHT[n.id] || n;
      return `<button type="button" data-mode="${n.id}" title="${esc(d.hint)}">${esc(d.label)}</button>`; }).join("");
    $("#nightMode").addEventListener("click", (e) => { const b = e.target.closest("button"); if (!b) return; S.cfg.night_power = b.dataset.mode; syncInputs(); run(); });

    const capOK = (v) => isFinite(v) && v >= 1000 && v <= 2e7;
    $("#capacity").addEventListener("input", (e) => {
      const v = +e.target.value, ok = e.target.value !== "" && capOK(v);
      $("#capErr").hidden = ok; e.target.setAttribute("aria-invalid", String(!ok));
      if (ok) { S.cfg.capacity_tpa = v; syncPresets(); $("#capRange").value = capToR(v); $("#capRange").style.setProperty("--p", capToR(v) / 10 + "%"); run(); }
    });
    $("#capRange").addEventListener("input", (e) => { S.cfg.capacity_tpa = rToCap(+e.target.value); $("#capErr").hidden = true; syncInputs({ key: "cap", from: "range" }); run(); });
    $("#capPresets").addEventListener("click", (e) => { const b = e.target.closest("button"); if (!b) return; S.cfg.capacity_tpa = +b.dataset.v; $("#capErr").hidden = true; syncInputs(); run(); });
    // margin: slider 0-50% plus a number box (any value >= 0 up to the API limit); negative is refused, never clamped
    const mMax = ((S.meta.pricing || {}).margin_max || 2) * 100;
    $("#marginIn").max = mMax;
    $("#marginIn").addEventListener("input", (e) => {
      const raw = e.target.value, v = +raw, ok = raw !== "" && isFinite(v) && v >= 0 && v <= mMax;
      $("#marginErr").hidden = ok || raw === ""; e.target.setAttribute("aria-invalid", String(!ok && raw !== ""));
      if (raw !== "" && v < 0) $("#marginErr").textContent = "Margin must be 0% or more: the price can never go below break-even.";
      else if (raw !== "" && v > mMax) $("#marginErr").textContent = `Margin must be at most ${fmt(mMax)}%.`;
      if (ok) { S.cfg.margin = Math.round(v * 100) / 10000; syncMargin("box"); run(); }
    });
    $("#marginRange").addEventListener("input", (e) => { S.cfg.margin = +e.target.value / 100; $("#marginErr").hidden = true; syncMargin("range"); run(); });
    $("#prodPick").addEventListener("click", (e) => { const b = e.target.closest("[data-pid]"); if (b) chooseProduct(b.dataset.pid); });
    $("#mktLine").addEventListener("change", (e) => { if (e.target.id === "mktSel") { S.cfg.market_ref = e.target.value || null; run(); } });
    bindTaxes(); bindLocation(); bindFinancing();
    $("#exportPdf").addEventListener("click", async (e) => {
      const b = e.currentTarget, was = b.textContent; b.disabled = true; b.textContent = "Building the PDF...";
      try {
        const r = await fetch("api/report.pdf", { method: "POST", headers: { "Content-Type": "application/json" }, body: cfgKey() });
        if (!r.ok) { const d = await r.json().catch(() => ({})); throw new Error(d.detail || "HTTP " + r.status); }
        const blob = await r.blob(), cd = r.headers.get("Content-Disposition") || "", m = /filename="([^"]+)"/.exec(cd);
        const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = m ? m[1] : "feasibility-report.pdf";
        document.body.appendChild(a); a.click(); setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
        b.textContent = "Downloaded";
      } catch (err) { b.textContent = "Could not build the PDF: " + err.message; }
      finally { setTimeout(() => { b.disabled = false; b.textContent = was; }, 2500); }
    });
    $("#ntMetric").addEventListener("click", (e) => { const b = e.target.closest("button[data-v]"); if (!b) return; S.ntMetric = b.dataset.v; drawNpvTornado(); });
    bindRecipe();

    $("#keyInputs").addEventListener("input", (e) => {
      const row = e.target.closest(".slider-row"); if (!row) return;
      const k = row.dataset.key; let v = +e.target.value;
      if (e.target.type === "number" && PCT_KEYS.has(k)) v = v / 100;
      if (!isFinite(v) || e.target.value === "") return;
      setParam(k, v, e.target.type === "number" ? "number" : "range"); run();
    });
    $("#keyInputs").addEventListener("click", (e) => {
      const b = e.target.closest(".s-reset"); if (!b) return;
      const k = b.closest(".slider-row").dataset.key; delete S.cfg.overrides[k]; syncInputs(); run();
    });
    $("#allParams").addEventListener("change", (e) => {
      const row = e.target.closest(".prow"); if (!row) return;
      const v = +e.target.value; if (!isFinite(v) || e.target.value === "") return;
      setParam(row.dataset.key, v); run();
    });
    $("#designMode").addEventListener("click", (e) => {
      const b = e.target.closest("button"); if (!b) return;
      S.cfg.design = b.dataset.mode === "fixed"
        ? { mode: "fixed", pv_ratio: +(S.res ? S.res.design.pv_ratio.toFixed(1) : $("#pvRatio").value), wind_ratio: +(S.res ? S.res.design.wind_ratio.toFixed(1) : $("#windRatio").value) }
        : { mode: "optimise" };
      syncInputs(); run();
    });
    ["#pvRatio", "#windRatio"].forEach((id) => $(id).addEventListener("input", () => {
      if (S.cfg.design.mode !== "fixed") return;
      S.cfg.design = { mode: "fixed", pv_ratio: +$("#pvRatio").value || 0, wind_ratio: +$("#windRatio").value || 0 }; run();
    }));
    $("#resetAll").addEventListener("click", () => { S.cfg = defaultCfg(S.cfg.process); S.dcIn = {}; $("#capErr").hidden = true; $("#marginErr").hidden = true; buildProcess(); syncInputs(); run(); });
    $("#limits").innerHTML = m.limitations.map((l) => `<li>${esc(LIMITS[l] || l)}</li>`).join("");
  }

  // ------------------------------------------------------------------ inputs (process-dependent parts)
  const CAP_TIPS = { 100000: "ACME Duqm phase 1 size", 175200: "Our design choice (600 t/d × 365 × 0.80)", 400000: "One later ACME phase", 1000000: "Large export plant" };
  const PROD_SHORT = { green_ammonia: "hourly PtX", green_hydrogen: "hourly PtX", methanol: "factored", urea: "factored", custom: "any chemical" };
  const PROD_NAME = { green_ammonia: "Green NH3", green_hydrogen: "Green H2", custom: "+ Custom" };
  const chem = (s) => esc(s).replace(/([A-Za-z)])(\d+)/g, "$1<sub>$2</sub>");
  function renderProdPick() {
    $("#prodPick").innerHTML = S.meta.processes.map((p) => {
      const on = p.id === S.cfg.process, nm = p.id === "custom" ? "Custom" : p.name;
      return `<button type="button" class="pcard${on ? " on" : ""}${p.id === "custom" ? " custom" : ""}" role="radio" aria-checked="${on}" data-pid="${esc(p.id)}" title="${esc(p.chain || "")}">
        <b>${chem(PROD_NAME[p.id] || nm)}</b><small>${esc(PROD_SHORT[p.id] || (p.engine === "factored" ? "factored" : "hourly PtX"))}</small></button>`;
    }).join("");
  }
  function applyCaps() {
    const c = caps(), eng = (proc() || {}).engine || "ptx";
    $$("[data-cap]").forEach((el) => { el.hidden = !c.has(el.dataset.cap); });
    $$("[data-engine]").forEach((el) => { el.hidden = el.dataset.engine !== eng; });
    document.body.classList.toggle("is-factored", eng === "factored");
  }
  function chooseProduct(pid) {
    if (!pid || pid === S.cfg.process) return;
    const keep = { site: S.cfg.site, margin: S.cfg.margin, breakeven_rate: S.cfg.breakeven_rate };
    S.cfg = { ...defaultCfg(pid), ...keep };
    const p = proc(); if (p && p.sites && !p.sites.includes(S.cfg.site)) S.cfg.site = p.sites[0];
    S.base = null; S.baseCfg = null; S.cmp = null; S.scen = null; S.sm = null; S.dc = null; S.dcIn = {}; S.res = null;
    buildProcess(); syncInputs(); renderSites(); run();
  }
  function suggestions() {
    if (isFact()) return [["What if the build cost is 30% higher?", "What if capex rises 30%?"], ["What if WACC is 9%?", "What if the cost of capital (WACC) is 9%?"],
      ["What margin would match the market price?", "Is the break-even below the market price? What margin would the market allow?"], ["What drives the cost most?", "What drives the cost most, and how sure is that number?"]];
    return [["What if electrolysers get 30% cheaper?", "What if electrolyser capex drops 30%?"], ["What if WACC is 9%?", "What if the cost of capital (WACC) is 9%?"],
      ["Would Salalah be cheaper?", "Would Salalah be cheaper?"], ["What drives the cost most?", "What drives the cost most, and how sure is that number?"]];
  }
  function buildProcess() {
    const p = proc(), nh3 = p.product === "NH3", fact = p.engine === "factored";
    const nm = p.id === "custom" && S.cfg.product ? S.cfg.product.name : p.name;
    $("#brandSub").innerHTML = `${esc(nm)} plant in Oman &middot; CHPE5412`;
    $("#prodTag").textContent = nm;
    $("#prodTag").title = `Product: ${nm}. ${p.chain || ""}`;
    $("#prodHint").innerHTML = esc(p.id === "custom" ? "Enter your own raw materials, utilities, by-products and build cost in §01 below (Your plant in detail)." :
      fact ? `Factored estimate: ${p.chain.replace(/->/g, "→")}.` : `Hourly solar and wind model: ${p.chain.replace(/->/g, "→")}.`);
    renderProdPick(); applyCaps();
    $("#processChain").textContent = "How it is made: " + p.chain.replace(/->/g, "→");
    $("#verdictTitle").innerHTML = fact ? `Levelised cost <span class="term">compared with published production costs (reference only; the verdict is break-even vs market)</span>` : `Is it cheap enough? <span class="term">feasibility verdict: levelised cost vs published range</span>`;
    $("#settingsTerm").textContent = fact ? "cost of capital, tax, maintenance, every input" : "weather year, night power, renewable sizing, every input";
    $("#capUnit").innerHTML = `tonnes ${sub(fact && p.id === "custom" ? ((S.cfg.product || {}).formula || "product") : p.product)} per year`;
    $("#capPresets").innerHTML = p.presets.map((v) => `<button type="button" data-v="${v}"${CAP_TIPS[v] && nh3 ? ` title="${esc(CAP_TIPS[v])}"` : ""}>${v >= 1e6 ? fmt(v / 1e6, v % 1e6 ? 1 : 0) + " Mt" : fmt(v / 1e3, v % 1e3 ? 1 : 0) + " kt"}</button>`).join("");
    const ps = params();
    $("#keyInputs").innerHTML = (p.key_inputs || []).map((k) => ps.find((x) => x.key === k)).filter(Boolean).map((q) => {
      const [lo, hi, st] = RANGES[q.key] || [q.value * 0.4, q.value * 1.8, q.value / 100];
      const pk = PCT_KEYS.has(q.key), unit = pk ? "%" : q.key === "factored.capex_mult" ? "×" : q.unit, sc = pk ? 100 : 1;
      const basePos = Math.max(0, Math.min(100, (q.value - lo) / (hi - lo) * 100));
      const nm2 = plabel(q.key);
      const dp = (v) => fmt(v * sc, sc === 100 ? (v * sc < 10 ? 1 : 0) : (v < 10 ? 2 : 0));
      return `<div class="slider-row" data-key="${q.key}">
        <div class="top"><span class="name">${q.placeholder ? `<i class="ph" title="No published source yet: ${esc(q.src)}"></i>` : ""}<span title="${esc(q.label)}. Source: ${esc(q.src)}">${esc(nm2)}</span>${info(SLIDER_GLOSS[q.key] || "", ` data-src-param="${q.key}"`)}</span>
        <span class="val"><input type="number" step="any" aria-label="${esc(nm2)} value"><span>${esc(unit)}</span><button type="button" class="s-reset" aria-label="Reset ${esc(nm2)} to its base value" title="Back to the base value">&times;</button></span></div>
        <div class="track"><input type="range" min="${lo}" max="${hi}" step="${st}" aria-label="${esc(nm2)}"><i class="basetick" style="left:${basePos}%" title="Base value ${dp(q.value)}"></i></div>
        <div class="range-cap"><span>${dp(lo)}</span><span>base ${+(q.value * sc).toPrecision(4)}</span><span>${dp(hi)}</span></div></div>`;
    }).join("");
    const sliderLegend = $("#sliderPanel .legend-ph");
    if (sliderLegend) sliderLegend.hidden = !(p.key_inputs || []).some((k) => (ps.find((x) => x.key === k) || {}).placeholder);
    const groups = {};
    ps.forEach((q) => (groups[q.group] = groups[q.group] || []).push(q));
    const nflag = ps.filter((q) => q.placeholder).length;
    $("#paramCount").textContent = `${ps.length} inputs, ${nflag} without a source`;
    $("#allParams").innerHTML = Object.entries(groups).map(([g, qs]) => `<div class="pgroup"><h4>${esc(GROUPS[g] || g)}</h4>${qs.map((q) =>
      `<div class="prow" data-key="${q.key}"><label title="${esc(q.label)}. Source: ${esc(q.src)}">${q.placeholder ? '<i class="ph" title="no published source yet (unsourced)"></i>' : ""}${esc(plabel(q.key))} <em>${esc(q.unit)}</em></label>
       <input type="number" step="any" ${q.locked ? "disabled title='Locked: a law of chemistry or a fixed design choice'" : ""} aria-label="${esc(plabel(q.key))}"></div>`).join("")}</div>`).join("");
    $("#lcoaCap").textContent = `Levelised cost of ${nm.toLowerCase()} (${p.cost_label || "LCOX"}): capital + maintenance + feedstock + utilities`;
    $("#selCostLab").textContent = "Levelised cost";
    $("#listCap").textContent = fact ? "Sites (site selection only)" : "Candidate sites for " + p.name.toLowerCase();
    $("#listUnit").innerHTML = fact ? "the site does not change the cost" : `levelised cost, USD/t`;
    $("#suggest").innerHTML = suggestions().map(([t, q]) => `<button type="button" data-q="${esc(q)}">${esc(t)}</button>`).join("");
    $("#limits").innerHTML = (fact ? S.meta.limitations_factored : S.meta.limitations).map((l) => `<li>${esc(LIMITS[l] || l)}</li>`).join("");
    renderRecipe();
    renderMarket();
    renderSites();
  }
  // ------------------------------------------------------------------ margin and market reference (§01)
  function syncMargin(from) {
    const m = S.cfg.margin == null ? 0.2 : S.cfg.margin, pctv = +(m * 100).toFixed(2);
    if (from !== "box" && document.activeElement !== $("#marginIn")) $("#marginIn").value = pctv;
    if (from !== "range") $("#marginRange").value = Math.min(50, pctv);
    $("#marginRange").style.setProperty("--p", Math.min(100, pctv / 50 * 100) + "%");
    const pr = S.res && S.res.pricing;
    $("#priceHint").innerHTML = pr ? `Selling price = break-even <b>${fmt(pr.breakeven_price)}</b> × (1 + ${fmt(m * 100, m * 100 % 1 ? 1 : 0)}%) = <b>${fmt(pr.breakeven_price * (1 + m))}</b> ${sub(S.res.unit)}${pr.output_vat_rate ? `, <b>${fmt(pr.breakeven_price * (1 + m) * (1 + pr.output_vat_rate))}</b> with VAT` : " (export: no VAT)"}`
      : "Selling price = break-even × (1 + margin)";
  }
  function renderMarket() {
    const p = proc(), mk = (S.meta.markets || {})[p.id] || { options: [] };
    const sel = S.cfg.market_ref || mk.default;
    const cust = p.id === "custom" && S.cfg.product && S.cfg.product.market_price != null;
    let html = "";
    if (cust) html = `Market price <b>${fmt(S.cfg.product.market_price)}</b> USD/t <span class="muted">(you entered it)</span>`;
    else if (!mk.options.length) html = `<span class="muted">No sourced market price for ${esc(p.name.toLowerCase())}: the break-even is shown on its own.</span>`;
    else if (mk.options.length === 1) { const o = mk.options[0]; html = `Market price <b title="${esc(o.src)}">${fmt(o.v, o.v < 1000 ? 1 : 0)}</b> ${sub(o.unit)} <span class="muted">· ${esc(o.label)} (read-only)</span>`; }
    else html = `<label for="mktSel">Market price (read-only)</label><select id="mktSel" class="select sm">${mk.options.map((o) => `<option value="${esc(o.id)}"${o.id === sel ? " selected" : ""} title="${esc(o.src)}">${fmt(o.v, o.v < 1000 ? 1 : 0)} · ${esc(o.label)}</option>`).join("")}</select>`;
    $("#mktLine").innerHTML = html;
  }

  function setParam(k, v, from) {
    const base = pdef(k).value;
    if (Math.abs(v - base) < 1e-12) delete S.cfg.overrides[k]; else S.cfg.overrides[k] = v;
    syncInputs(from ? { key: k, from } : null);
  }
  function syncPresets() { $$("#capPresets button").forEach((b) => b.classList.toggle("on", +b.dataset.v === S.cfg.capacity_tpa)); }

  function syncInputs(skip) {
    $$("#sites .srow").forEach((b) => b.setAttribute("aria-checked", String(b.dataset.site === S.cfg.site)));
    if (document.activeElement !== $("#capacity")) $("#capacity").value = Math.round(S.cfg.capacity_tpa);
    if (!(skip && skip.key === "cap")) $("#capRange").value = capToR(S.cfg.capacity_tpa);
    $("#capRange").style.setProperty("--p", capToR(S.cfg.capacity_tpa) / 10 + "%");
    syncPresets(); syncMargin(); syncTaxes();
    $("#year").value = S.cfg.year;
    $$("#nightMode button").forEach((b) => b.classList.toggle("on", b.dataset.mode === S.cfg.night_power));
    const nm = NIGHT[S.cfg.night_power] || S.meta.night_modes.find((n) => n.id === S.cfg.night_power);
    $("#nightHint").textContent = proc().product === "NH3" ? "At night: " + nm.hint + "." : "Night power only matters for the ammonia unit, which cannot stop and start easily.";
    $$(".slider-row").forEach((row) => {
      const k = row.dataset.key, v = valueOf(k), r = row.querySelector("input[type=range]"), n = row.querySelector("input[type=number]");
      if (!(skip && skip.key === k && skip.from === "range")) r.value = v;
      if (!(skip && skip.key === k && skip.from === "number")) n.value = PCT_KEYS.has(k) ? +(v * 100).toFixed(2) : +(+v).toPrecision(6);
      r.style.setProperty("--p", Math.max(0, Math.min(100, (v - r.min) / (r.max - r.min) * 100)) + "%");
      row.classList.toggle("changed", k in S.cfg.overrides);
    });
    $$(".prow").forEach((row) => {
      const k = row.dataset.key, inp = row.querySelector("input");
      if (document.activeElement !== inp) inp.value = +(+valueOf(k)).toPrecision(6);
      row.classList.toggle("changed", k in S.cfg.overrides);
    });
    if (pdef("finance.marr") && document.activeElement !== $("#marrIn")) $("#marrIn").value = +(valueOf("finance.marr") * 100).toFixed(2);
    const fixed = S.cfg.design.mode === "fixed";
    $$("#designMode button").forEach((b) => { b.classList.toggle("on", b.dataset.mode === S.cfg.design.mode); b.setAttribute("aria-pressed", String(b.dataset.mode === S.cfg.design.mode)); });
    $("#fixedRatios").hidden = !fixed;
    if (fixed && document.activeElement !== $("#pvRatio") && document.activeElement !== $("#windRatio")) {
      $("#pvRatio").value = S.cfg.design.pv_ratio; $("#windRatio").value = S.cfg.design.wind_ratio;
    }
    syncEconToggles();
    renderSelCard();
    markReportStale();
  }

  // ------------------------------------------------------------------ sites: list, selected card, map pins
  function siteCost(name) {
    // v0.9: factored products are ranked by break-even (tariffs, land and incentives move it, not the levelised cost)
    const be = isFact();
    if (S.res && S.res.config.site === name && S.res.config.process === S.cfg.process)
      return be ? (S.res.pricing || {}).breakeven_price : S.res.lcox;
    const row = S.cmp && S.cmp.rows.find((r) => r.site === name);
    return row ? (be ? row.breakeven_price : row.lcox) : null;
  }
  function chooseSite(name, fly) {
    if (!name) return;
    const changed = name !== S.cfg.site;
    S.cfg.site = name;
    if (S.map) S.map.select(name, fly && S.view === 1);
    if (fly && S.view === 1) S.flownTo = name;
    if (changed) { syncInputs(); renderSites(); run(); }
  }
  function renderSites() {
    if (!S.meta || !S.cfg) return;
    const list = siteList(), costs = list.map((s) => siteCost(s.name)).filter((v) => v != null);
    const lo = costs.length > 1 && !(S.cmp && S.cmp.site_independent) ? Math.min(...costs) : null;
    $("#sites").innerHTML = list.map((s) => {
      const c = siteCost(s.name), on = s.name === S.cfg.site;
      return `<button type="button" class="srow" role="radio" aria-checked="${on}" data-site="${esc(s.name)}" title="${esc(s.note || "")} Click to move the plant here.">
        <b>${esc(siteShort(s.name))}<small>${esc(siteRegion(s.name))}</small></b>${c == null ? `<span class="na">${S.cmpErr ? "not computed" : "working..."}</span>` : `<span>${lo != null && c === lo ? "<em>cheapest</em>" : ""}${fmt(c)}</span>`}</button>`;
    }).join("");
    if (S.map) {
      S.map.update(list.map((s) => {
        const c = siteCost(s.name), nm = siteShort(s.name).replace(/ Island$/, "");
        return { id: s.name, name: s.name, lat: s.lat, lon: s.lon, place: PLACE[siteShort(s.name)] || "above",
          aria: `${siteShort(s.name)}: ${c == null ? "cost not computed yet" : fmt(c) + " USD per tonne"}. Move the plant here.`,
          html: `${esc(nm)}${c == null ? '<span class="na">not computed</span>' : `<span>${fmt(c)}</span>`}` };
      }), S.cfg.site);
    }
  }
  function renderSelCard() {
    if (!S.cfg) return;
    const s = siteMeta(S.cfg.site), fresh = S.res && S.res.config.site === S.cfg.site && S.res.config.process === S.cfg.process;
    const row = S.cmp && S.cmp.rows.find((r) => r.site === S.cfg.site);
    const pr = fresh ? S.res.production : row;
    $("#selName").textContent = siteShort(S.cfg.site);
    $("#selRegion").innerHTML = `${esc(siteRegion(S.cfg.site))}${s.lat != null ? `<br>${fmt(s.lat, 2)}°N ${fmt(s.lon, 2)}°E` : ""}`;
    const cell = (el, v) => { el.textContent = v == null ? "working..." : v; el.classList.toggle("na", v == null); };
    cell($("#selSolar"), pr ? pct(pr.pv_cf) : null);
    cell($("#selWind"), pr ? pct(pr.wind_cf) : null);
    const c = siteCost(S.cfg.site);
    cell($("#selCost"), c == null ? null : fmt(c));
  }

  // ------------------------------------------------------------------ run: core (evaluate) now, secondary (compare, scenarios, checks) later
  let timer = null, timer2 = null;
  function run() { clearTimeout(timer); timer = setTimeout(runNow, 250); }
  function setBusy(on) { $("#answer").toggleAttribute("data-busy", on); $("#tiles").toggleAttribute("data-busy", on); $("#progress").classList.toggle("on", on); }
  async function runNow() {
    const my = ++S.seq, t0 = performance.now(), line = $("#runline");
    line.className = "runline busy"; line.textContent = "Updating: simulating every hour of the year...";
    setBusy(true); clearTimeout(timer2);
    try {
      const cfg = JSON.parse(cfgKey());
      const res = await api("api/evaluate", cfg);
      if (my !== S.seq) return;
      S.res = res;
      if (!S.base) { S.base = res; S.baseCfg = cfgKey(); }
      $("#ansErr").hidden = true; $("#answer").removeAttribute("data-loading");
      renderAnswer(); renderAll(); syncMargin(); renderSites(); renderSelCard();
      const dt = (performance.now() - t0) / 1000;
      line.className = "runline";
      line.title = `Engine v${res.engine_version}`;
      line.textContent = `Updated in ${dt.toFixed(1)} s · ${res.config.design.mode === "optimise" ? "tried 961 plant designs and kept the cheapest" : "used your design"}`;
      setBusy(false);
      timer2 = setTimeout(() => runSecondary(my, cfg), S.cmp ? 600 : 0);
    } catch (err) {
      if (my !== S.seq) return;
      setBusy(false);
      line.className = "runline err"; line.textContent = err.message;
      $("#ansErrMsg").textContent = "Could not update the answer: " + err.message; $("#ansErr").hidden = false;
    }
  }
  async function runSecondary(my, cfg) {
    try {
      const cmp = await api("api/compare", cfg);
      if (my !== S.seq) return;
      S.cmp = cmp; S.cmpErr = null;
    } catch (err) { if (my !== S.seq) return; S.cmpErr = err.message; }
    drawSites(); renderSites(); renderSelCard();
    runDC(); if (hasCap("renewables")) runSM();   // after the compare: both reuse its cached engine runs (site LCOA)
    try {
      const sc = await api("api/scenarios", cfg);
      if (my !== S.seq) return;
      S.scen = sc; S.scenErr = null;
    } catch (err) { if (my !== S.seq) return; S.scenErr = err.message; }
    drawScenarios();
  }

  // ------------------------------------------------------------------ answer (hero panel + KPI strip + slim bar)
  const usdB = (v, d = 2) => v == null ? "-" : (v < 0 ? "-" : "") + "USD " + fmt(Math.abs(v) / 1e9, d) + " bn";
  const bn = (v, d = 2) => v == null ? "-" : (v < 0 ? "-" : "") + fmt(Math.abs(v) / 1e9, d);
  const yrs = (v) => v == null ? "never pays back" : fmt(v, 1) + " yr";
  function verdictText(r) {
    const b = r.band, v = r.verdict;
    if (v.code === "reference") return { code: "ref", label: v.label, reason: v.reason };   // factored: context, not a verdict
    if (b.low == null) return { code: v.code, label: "No published studies to compare with", reason: v.reason };
    const rng = `${fmt(b.low)} to ${fmt(b.high)} ${b.unit || r.unit}`;
    const T = {
      not_feasible: ["Too expensive with these inputs", `Costs more than every published study (${rng}).`],
      check: ["Cheaper than every study, so check your inputs", `Cheaper than every published study (${rng}). One input is probably too hopeful.`],
      feasible: ["Feasible: in the cheaper half of published studies", `Within the range other studies found (${rng}), on the cheap side.`],
      marginal: ["Borderline: in the costlier half of published studies", `Within the range other studies found (${rng}), on the expensive side.`],
    }[v.code];
    return T ? { code: v.code, label: T[0], reason: T[1] } : { code: v.code, label: v.label, reason: v.reason };
  }
  function deltaChip(now, was, betterWhen, f) {
    if (now == null || was == null || !S.base || S.baseCfg === cfgKey()) return "";
    const d = now - was; if (Math.abs(d) < 1e-9 * Math.max(1, Math.abs(was))) return "";
    const cls = betterWhen === 0 ? "" : (d * betterWhen > 0 ? "better" : "worse");
    return `<div class="delta ${cls}" title="Change since the base case (plain subtraction of two model results)">was ${f(was)}, ${d > 0 ? "+" : "-"}${f(Math.abs(d)).replace(/^-/, "")}</div>`;
  }
  // headline verdict since v0.8: break-even vs the market reference price (profit at break-even + margin is true by construction)
  const MV_CLASS = { competitive: "feasible", above_market: "not_feasible", no_market: "check" };
  const MV_SHORT = { competitive: "competitive", above_market: "above market", no_market: "no market price" };
  function marketText(r) {
    const mv = r.market_verdict || { code: "no_market", label: "No market price", reason: "" };
    return { code: MV_CLASS[mv.code] || "check", raw: mv.code, label: mv.code === "competitive" ? "Competitive: break-even below the market price"
      : mv.code === "above_market" ? "Not competitive: break-even above the market price" : "No sourced market price to compare with", reason: mv.reason || "" };
  }
  function renderAnswer() {
    const r = S.res, p = r.profitability || {}, pr = r.pricing || {}, b = S.base, bp = (b && b.pricing) || {}, bpp = (b && b.profitability) || {}, u = r.unit;
    const mt = marketText(r), mv = r.market_verdict || {}, nm = r.process.name;
    const pill = $("#ansPill"); pill.className = "pill " + mt.code; pill.textContent = mt.label + (r.illustrative ? " · illustrative (placeholder CAPEX)" : "");
    const ill = r.illustrative ? ` · <b class="neg">illustrative: placeholder CAPEX</b>` : "";
    const perKg = r.process.product === "H2" && r.lcoh_usd_per_kg != null ? ` (${fmt(r.lcoh_usd_per_kg, 2)} USD per kg)` : "";
    const m = pr.margin != null ? pr.margin : S.cfg.margin;
    $("#ansLine").innerHTML = `${esc(nm)} at <b>${esc(siteShort(r.config.site))}</b>: levelised cost <b>${fmt(r.lcox)} USD</b> per tonne${perKg} (capital + maintenance + feedstock). ` +
      `With labour, overheads, build time and tax added it must sell for at least <b>${fmt(pr.breakeven_price)} USD</b> to break even; at your ${fmt(m * 100, m * 100 % 1 ? 1 : 0)}% margin the price is <b>${fmt(pr.price)} USD</b>. ` +
      (mv.market_price != null ? `The market pays about <b>${fmt(mv.market_price)} USD</b>, so the plant is <b class="${mv.code === "competitive" ? "pos" : "neg"}">${mv.code === "competitive" ? "competitive" : "not competitive"}</b>.`
        : `<span class="muted">No sourced market price to compare with.</span>`);
    $("#ansCase").textContent = `${siteShort(r.config.site)} · ${tpy(r.config.capacity_tpa)} a year`;
    const tile = (label, g, v, s, d, cls = "", tip = "") => `<div class="tile ${cls}"${tip ? ` title="${esc(tip)}"` : ""}><div class="tl">${label}${info(g)}</div><div class="tv">${v}</div>${s ? `<div class="ts">${s}</div>` : ""}${d || ""}</div>`;
    const ce = r.capex_estimate, vt = verdictText(r);
    const incl = pr.output_vat_rate ? `incl. VAT ${fmt(pr.price_incl_vat)} (${fmt(pr.output_vat_rate * 100)}%)` : "export: VAT 0%, so incl. = excl.";
    const gap = mv.market_price != null ? mv.market_price - pr.breakeven_price : null;
    const tiles = [
      tile("Levelised cost", "lcoa", `${fmt(r.lcox)}<small>USD/t</small>`, `${esc(r.process.cost_label || "LCOX")}: capital + maintenance + feedstock${r.band.low != null ? (r.engine === "factored" ? ` · published ${fmt(r.band.low)}-${fmt(r.band.high)} (reference)` : ` · vs studies: ${esc(VSHORT[vt.code] || vt.label)}`) : ""}`,
        deltaChip(r.lcox, b && b.lcox, -1, (x) => fmt(x)), "hot"),
      tile("Break-even price", "breakeven", `${fmt(pr.breakeven_price)}<small>USD/t</small>`, `NPV = 0 after tax, at ${pr.breakeven_rate === "marr" ? "MARR" : "WACC"} · simple: ${fmt(pr.accounting_breakeven_price)}${ill}`,
        deltaChip(pr.breakeven_price, bp.breakeven_price, -1, (x) => fmt(x))),
      tile("Selling price", "margin", `${fmt(pr.price)}<small>USD/t</small>`, `break-even + ${fmt(m * 100, m * 100 % 1 ? 1 : 0)}% · excl. VAT; ${incl}${ill}`,
        deltaChip(pr.price, bp.price, 0, (x) => fmt(x))),
      tile("NPV / IRR", "npv", `${bn(p.npv_usd)}<small>bn USD</small>`, `IRR ${p.irr == null ? "none" : pct(p.irr, 1)} at the selling price${p.marr_decision ? ` · ${p.marr_decision === "accept" ? "accept" : "reject"} at MARR ${pct(p.marr, 0)}` : ""}`,
        deltaChip(p.npv_usd, bpp.npv_usd, 1, (x) => bn(x) + " bn"), p.npv_usd >= 0 ? "gain" : "loss"),
      mv.market_price != null
        ? tile("Break-even vs market", "market", `${gap >= 0 ? "-" : "+"}${fmt(Math.abs(gap))}<small>USD/t</small>`,
          `market ${fmt(mv.market_price)} · ${gap >= 0 ? `${fmt(gap)} below market` : `${fmt(-gap)} above market`}${ill}`, "", gap >= 0 ? "gain" : "loss",
          (r.pricing.market || {}).src ? "Market source: " + r.pricing.market.src : "")
        : tile("Break-even vs market", "market", `<span class="muted">n/a</span>`, "no sourced market price on file", ""),
      tile("Cost to build", "capex", `${bn(r.capex_total_usd)}<small>bn USD</small>`, ce ? `likely ${fmt(ce.range_worst_usd[0] / 1e9, 1)} to ${fmt(ce.range_worst_usd[1] / 1e9, 1)} bn (early estimate)` : "early estimate",
        deltaChip(r.capex_total_usd, b && b.capex_total_usd, -1, (x) => fmt(x / 1e9, 2) + " bn"), "", ce ? "AACE Class " + ce.class + ". Source: " + ce.src : ""),
    ];
    $("#tiles").innerHTML = tiles.join("");
    const changed = S.base && S.baseCfg !== cfgKey();
    $("#toBase").hidden = !changed; $("#setBase").hidden = !changed;
    $("#baseNote").textContent = changed ? `Showing ${siteShort(r.config.site)} at ${tpy(r.config.capacity_tpa)} a year. Coloured chips show the change since the base case (green = better, red = worse).`
      : `Showing ${siteShort(r.config.site)} at ${tpy(r.config.capacity_tpa)} a year. Change the product, site, size or margin and every number updates.`;
    drawGap();
    renderSlim(mt);
    const sd = $("#sliderDelta");
    if (sd) sd.textContent = changed && b ? `cost ${r.lcox - b.lcox >= 0 ? "+" : "-"}${fmt(Math.abs(r.lcox - b.lcox))} ${u} vs base` : "";
  }
  function renderSlim(mt) {
    const r = S.res, pr = r.pricing || {}, mv = r.market_verdict || {};
    $("#slim").innerHTML = `<span class="pill sm ${mt.code}">${esc(MV_SHORT[mt.raw] || mt.label)}${r.illustrative ? " · illustrative" : ""}</span>
      <span class="where">${esc(r.process.name)} · ${esc(siteShort(r.config.site))} · ${tpy(r.config.capacity_tpa)}/yr</span>
      <span>Levelised cost <b>${fmt(r.lcox)}</b></span><span>Break-even <b>${fmt(pr.breakeven_price)}</b></span>
      <span>Price <b>${fmt(pr.price)}</b></span>
      <span>Market <b class="${mv.code === "competitive" ? "pos" : mv.code === "above_market" ? "neg" : ""}">${mv.market_price == null ? "-" : fmt(mv.market_price)}</b></span><a class="go" href="#s1" data-view="1">Change the plant</a>`;
  }
  // cost / break-even / price / market on one scale with the published band (HTML, labels laid out so they never overlap)
  function drawGap() {
    const el = $("#gapbar"), r = S.res, b = r.band || {}, pr = r.pricing || {}, mv = r.market_verdict || {};
    const marks = [
      { v: pr.price, t: "price", c: "var(--signal)", tip: "Selling price: break-even plus your margin.", pref: [0, 1, 2] },
      { v: r.lcox, t: "levelised cost", c: "var(--warn)", w: 3, tip: "Levelised cost: capital recovery + maintenance + feedstock + utilities (labour, overheads and tax are added in the break-even).", pref: [2, 0, 1] },
      { v: pr.breakeven_price, t: "break even", c: "var(--ink-2)", tip: "Break-even price: the price at which the after-tax NPV is zero.", pref: [1, 0, 2] },
      { v: mv.market_price, t: "market", c: "var(--ok)", w: 2, tip: "Market reference price (published, read-only).", pref: [2, 1, 0] },
    ].filter((m) => m.v != null && isFinite(m.v));
    const max = Math.max(...marks.map((m) => m.v), b.high || 0) * 1.1 || 1;
    const Wd = el.clientWidth || 380, pos = (v) => Math.max(0, Math.min(100, v / max * 100));
    const ROWS = [0, 18, 60], placed = [[], [], []];
    const labels = marks.slice().sort((a, c) => a.v - c.v).map((m) => {
      const w = (m.t.length + fmt(m.v).length + 1) * 6.9 + 6, x = pos(m.v) / 100 * Wd;
      const left = Math.max(0, Math.min(Wd - w, x - w / 2));
      const row = m.pref.find((ri) => placed[ri].every(([a, c]) => left + w + 8 < a || left > c + 8));
      const ri = row == null ? m.pref[0] : row; placed[ri].push([left, left + w]);
      return `<div class="lb" style="left:${left.toFixed(1)}px;top:${ROWS[ri]}px;color:${m.c}">${m.t} <b>${fmt(m.v)}</b></div>`;
    });
    const ticks = niceTicks(0, max, Wd < 360 ? 3 : 4).filter((t) => pos(t) < 97);
    el.innerHTML = `<div class="scale" role="img" aria-label="Cost ${fmt(r.lcox)}, break-even ${fmt(pr.breakeven_price)}, price ${fmt(pr.price)}${mv.market_price != null ? ", market " + fmt(mv.market_price) : ""} USD per tonne${b.low != null ? `, other studies ${fmt(b.low)} to ${fmt(b.high)}` : ""}">
      <div class="tr"></div>
      ${b.low != null ? `<div class="bn" style="left:${pos(b.low)}%;width:${pos(b.high) - pos(b.low)}%" data-tip="Range other studies found for the cost: ${fmt(b.low)} to ${fmt(b.high)} USD per tonne"></div>` : ""}
      ${marks.map((m) => `<div class="mk" style="left:${pos(m.v)}%;background:${m.c}${m.w ? `;width:${m.w}px` : ""}" data-tip="${esc(m.tip)} ${fmt(m.v)} USD per tonne"></div>`).join("")}
      ${labels.join("")}
      <div class="tk">${ticks.map((t) => `<span style="left:${pos(t)}%">${fmt(t)}</span>`).join("")}</div>
    </div>${b.low != null ? `<div class="legend"><span><i></i>Other studies found a cost of ${fmt(b.low)} to ${fmt(b.high)} USD per tonne</span></div>` : ""}`;
  }

  // ------------------------------------------------------------------ render (sections)
  function renderAll() {
    const r = S.res, u = r.unit, fact = r.engine === "factored";
    $("#lcoaVal").textContent = fmt(r.lcox);
    $("#lcoaUnit").innerHTML = sub(u.replace("/t", " per tonne of"));
    $("#brkUnit").innerHTML = sub(u.replace("/t", " per tonne of"));
    const vt = verdictText(r);
    const pill = $("#verdictPill");
    pill.className = "pill " + vt.code; pill.textContent = vt.label;
    $("#verdictReason").textContent = vt.reason;
    $("#verdictCtx").innerHTML = `${esc(r.config.site)} · ${tpy(r.production.product_t_yr)} ${sub(r.process.formula || r.process.product)}/yr${fact ? " · factored estimate" : " · weather " + r.config.year}`;
    const ce = r.capex_estimate;
    const capexKpi = ["USD " + fmt(r.capex_total_usd / 1e9, 2) + " bn", "Total build cost", ce ? `CAPEX, rough estimate (AACE Class ${ce.class}): could be ${fmt(ce.range_worst_usd[0] / 1e9, 1)} to ${fmt(ce.range_worst_usd[1] / 1e9, 1)} bn (${ce.low_pct[1]}% / +${ce.high_pct[1]}%)` : "CAPEX", "aace"];
    let kp;
    if (fact) {
      const vi = r.variable_items || {}, P = r.production.product_t_yr;
      const rm = (vi.raw_materials || []).reduce((s, i) => s + i.usd_per_t, 0), ut = (vi.utilities || []).reduce((s, i) => s + i.usd_per_t, 0);
      const by = (vi.byproducts || []).reduce((s, i) => s + i.usd_per_t, 0), cb = r.capex_basis || {};
      kp = [capexKpi,
        [fmt(rm, rm < 100 ? 1 : 0) + " USD/t", "Raw materials per tonne", (vi.raw_materials || []).map((i) => i.name).join(", ") || "none", ""],
        [fmt(ut, ut < 100 ? 1 : 0) + " USD/t", "Utilities per tonne", (vi.utilities || []).length ? vi.utilities.map((i) => i.name).join(", ") : "none entered", ""],
        [by ? fmt(by, by < 100 ? 1 : 0) + " USD/t" : "none", "By-product credit per tonne", by ? (vi.byproducts || []).map((i) => i.name).join(", ") + " (counted as revenue)" : "no by-products", ""]];
      if (cb.method === "scaled" && P) kp[0][2] += ` · scaled ×${fmt(cb.capacity_ratio, 2)}^${fmt(cb.exponent, 2)} from ${esc(cb.ref_label || "the reference plant")}`;
    } else {
      const k4 = r.process.product === "NH3" && r.lcoh_usd_per_kg != null
        ? ["USD " + fmt(r.lcoh_usd_per_kg, 2) + "/kg", "Cost of the hydrogen alone", "LCOH", "lcoh"]
        : [fmt(r.production.h2_t_yr / 1000) + " kt", "Hydrogen made per year", "", ""];
      kp = [capexKpi,
        [pct(r.production.el_cf), "How busy the electrolysers are", "electrolyser capacity factor: share of the year at full output", "cf_el"],
        [pct(r.production.curtail_frac), "Solar and wind power thrown away", "renewables curtailed (not usable)", "curtail"], k4];
    }
    $("#kpis").innerHTML = kp.map(([v, l, s, g]) => `<div class="kpi"><div class="v">${v}</div><div class="l">${l}${info(g)}</div>${s ? `<div class="s">${s}</div>` : ""}</div>`).join("");
    const warns = r.warnings.map((w) => w.replace(/\b[a-z0-9_]+\.[a-z0-9_]+\b/g, (k) => pdef(k) ? plabel(k) : k).replace(/unsourced ranges/, "unsourced ranges (no published source)"));
    if (r.flagged_inputs.length) warns.push(`${r.flagged_inputs.length} inputs have no published source yet (unsourced), so treat this result as provisional. The list is in §05, "Where the numbers come from".`);
    $("#warns").innerHTML = warns.length ? `<details class="notes"><summary>${warns.length} note${warns.length > 1 ? "s" : ""} on data quality</summary>${warns.map((w) => `<div class="warn">${esc(w)}</div>`).join("")}</details>` : "";

    if (!fact) {
      const d = r.design, nh3 = r.process.product === "NH3";
      $("#chainMode").textContent = d.mode === "optimise" ? "sized automatically for the lowest cost" : "sized by you";
      const node = (t, c, v, s) => `<div class="node"><div class="t">${c ? `<i style="background:${c}"></i>` : ""}${t}</div><div class="v">${v}</div><div class="s">${s}</div></div>`;
      const nodes = [
        node("Solar panels", col("PV"), fmt(d.pv_mw) + " MW", d.pv_mw ? `${fmt(d.pv_ratio, 1)} MW per MW of electrolyser` : "not used"),
        node("Wind", col("Wind"), fmt(d.wind_mw) + " MW", d.wind_mw ? `${fmt(d.wind_ratio, 1)} MW per MW of electrolyser` : "not used"),
        node("Electrolyser", col("Electrolyser"), fmt(d.el_mw) + " MW", `busy ${pct(r.production.el_cf)} of the year`),
      ];
      if (nh3) {
        nodes.push(node("Hydrogen storage", col("H2 buffer"), fmt(d.h2_buffer_t) + " t", "evens out the supply to the ammonia unit"));
        if (r.night_power === "battery") nodes.push(node("Battery", col("Battery"), fmt(d.battery_mwh) + " MWh", `${fmt(d.battery_mw)} MW, runs the ammonia unit at night`));
        else if (r.night_power === "grid") nodes.push(node("Grid", col("Grid power"), pct(r.production.grid_share || 0, 1), "of the plant's power comes from the grid"));
      }
      nodes.push(node(nh3 ? "Ammonia" : "Hydrogen", "", tpy(r.production.product_t_yr) + "/yr",
        nh3 ? `ammonia unit ${fmt(d.synth_capacity_tpa / 1e6, 2)} Mt/yr, busy ${pct(r.production.synth_cf || 0)} of the year` : "as it leaves the electrolysers"));
      $("#chain").innerHTML = nodes.join("");
      $("#dataSrc").textContent = `Weather data: ${r.data_source.resource}, year ${r.data_source.year}, ${fmt(r.data_source.hours)} hours` +
        (r.data_source.wind_scale && r.data_source.wind_scale !== 1 ? `, wind corrected ×${r.data_source.wind_scale} to the Global Wind Atlas average` : ", wind not corrected") + ". The model is a fixed Python calculation (same inputs give the same answer). The AI only reads it.";
    } else {
      $("#dataSrc").textContent = "Factored estimate: no weather data is used. The model is a fixed Python calculation (same inputs give the same answer). The AI only reads it.";
      renderFactSummary();
    }
    $("#bandSrc").textContent = r.band.low != null ? `The cost verdict compares your cost per tonne with the published range other studies found: ${fmt(r.band.low)} to ${fmt(r.band.high)} ${r.band.unit}. Studies used (band source): ${r.band.src}` : "No published cost range on file for this product.";
    const mk = (r.pricing || {}).market;
    if (mk) $("#bandSrc").textContent += ` Market reference price: ${fmt(mk.v, mk.v < 1000 ? 1 : 0)} ${mk.unit || "USD/t"} (${mk.label}). Source: ${mk.src}`;
    const ps = params();
    const pf = Object.fromEntries((r.product_flags || []).map((f) => [f.key, f]));
    $("#flagList").innerHTML = r.flagged_inputs.map((k) => `<span title="${esc(pf[k] ? pf[k].why : k)}">${esc(pf[k] ? pf[k].label : plabel(k))}</span>`).join(" · ") || "none";
    $("#provCount").textContent = `${r.flagged_inputs.length} of ${ps.length + (r.product_flags || []).length} inputs have no source yet (unsourced)`;
    renderProfit(); renderPricing(); renderLocation(); renderTaxes(); renderFinancing(); renderWaterfall(); renderEnv(); renderEconomics(); renderMech(); renderRecipe(); syncAsstCtx();
    drawCharts();
  }
  // cost -> break-even bridge (engine pricing.waterfall): horizontal floating bars, HTML so labels never clip
  function renderWaterfall() {
    const pr = S.res.pricing, el = $("#wfChart");
    if (!pr || !pr.waterfall) { el.innerHTML = ""; return; }
    const st = pr.waterfall.steps, u = S.res.unit;
    let run = 0; const rows = st.map((s, i) => { const a = run; run += s.usd_per_t; return { ...s, a, b: run, first: i === 0 }; });
    const lo = Math.min(0, ...rows.map((r) => Math.min(r.a, r.b))), hi = Math.max(...rows.map((r) => Math.max(r.a, r.b)), pr.breakeven_price) * 1.04 || 1;
    const X = (v) => ((v - lo) / (hi - lo) * 100).toFixed(2) + "%";
    const bar = (l, a, b, cls, val, sign) => `<div class="wf-row ${cls}"><div class="wf-l">${esc(l)}</div><div class="wf-t"><i style="left:${X(Math.min(a, b))};width:calc(${X(Math.max(a, b))} - ${X(Math.min(a, b))})"></i></div><div class="wf-v">${sign}${fmt(Math.abs(val), Math.abs(val) < 10 ? 1 : 0)}</div></div>`;
    el.innerHTML = rows.map((r) => bar(r.label, r.first ? 0 : r.a, r.b, r.first ? "base" : r.usd_per_t >= 0 ? "up" : "down", r.usd_per_t, r.first ? "" : r.usd_per_t >= 0 ? "+ " : "- ")).join("") +
      bar(`Break-even price (NPV = 0, at ${pr.breakeven_rate === "marr" ? "MARR" : "WACC"})`, 0, pr.breakeven_price, "total", pr.breakeven_price, "= ");
    $("#wfCtx").innerHTML = `${sub(u)} · ${fmt(S.res.lcox)} → ${fmt(pr.breakeven_price)}`;
    $("#wfNote").textContent = pr.waterfall.note + " " + (pr.depreciation_basis ? "Depreciation: " + pr.depreciation_basis + "." : "");
  }
  function renderFactSummary() {
    const r = S.res, cb = r.capex_basis || {}, P = r.production.product_t_yr;
    const kv = (v, l, s) => `<div class="kpi"><div class="v">${v}</div><div class="l">${l}</div>${s ? `<div class="s">${s}</div>` : ""}</div>`;
    $("#factCtx").textContent = `${tpy(P)}/yr · ${fmt(P / 330)} t/d at 330 days`;
    $("#factKpis").innerHTML = [
      kv(tpy(P) + "/yr", "Plant output", "your capacity"),
      kv(usdB(r.capex_total_usd), "Fixed capital (FCI)", cb.method === "scaled" ? `${esc(cb.ref_label || "reference")} scaled by (${fmt(cb.capacity_ratio, 2)})^${fmt(cb.exponent, 2)} × CEPCI ${fmt(cb.fe, 3)}` : "typed by you"),
      kv(fmt(r.capex_total_usd / P) + " USD", "Build cost per t/yr of capacity", ""),
      kv(fmt(r.lcox) + " USD/t", `Levelised cost (${esc(r.process.cost_label || "LCOX")})`, "capital recovery + maintenance + raw materials + utilities"),
    ].join("");
  }

  // ------------------------------------------------------------------ §03 break-even + selling price, taxes and VAT (engine v0.8 result["pricing"])
  function renderPricing() {
    const r = S.res, pr = r.pricing, p = r.profitability || {}, u = r.unit;
    if (!pr) { $("#priceKpis").innerHTML = ""; return; }
    const kpi = (v, l, s, cls, g, term) => `<div class="kpi"><div class="v ${cls || ""}">${v}</div><div class="l">${l}${info(g || "")}</div>${term ? `<div class="term">${term}</div>` : ""}${s ? `<div class="s">${s}</div>` : ""}</div>`;
    const mv = r.market_verdict || {}, m = pr.margin;
    $("#priceCtx").innerHTML = `${sub(u)} · margin ${fmt(m * 100, m * 100 % 1 ? 1 : 0)}% · ${pr.sales === "domestic" ? "sold in Oman" : "exported"}`;
    $("#priceKpis").innerHTML = [
      kpi(fmt(pr.breakeven_price), `Break-even price, ${sub(u)}`, `after-tax NPV = 0 at ${pr.breakeven_rate === "marr" ? "MARR " + pct(pr.breakeven_rate_value, 1) : "WACC " + pct(pr.breakeven_rate_value, 1)}`, "", "breakeven", "Break-even (NPV = 0)"),
      kpi(fmt(pr.price, 2), `Selling price before VAT, ${sub(u)}`, `= break-even × (1 + ${fmt(m * 100, m * 100 % 1 ? 1 : 0)}%), rounded up to the cent`, "", "margin", "Selling price (excl. VAT)"),
      kpi(fmt(pr.price_incl_vat, 2), `Selling price with VAT, ${sub(u)}`, pr.output_vat_rate ? `VAT ${fmt(pr.output_vat_rate * 100)}% on Omani sales: collected and passed on, not a cost` : "export sales are zero-rated (0% VAT)", "", "vat", "Selling price (incl. VAT)"),
      mv.market_price != null
        ? kpi(fmt(mv.market_price, mv.market_price < 1000 ? 1 : 0), `Market reference price, ${sub(u)}`, `${mv.code === "competitive" ? `break-even ${fmt(mv.gap_usd_per_t)} below it: up to ${pct(mv.margin_at_market, 0)} margin at market` : `break-even ${fmt(-mv.gap_usd_per_t)} above it, even at zero margin`}`, mv.code === "competitive" ? "pos" : "neg", "market", "Break-even vs market")
        : kpi("n/a", "Market reference price", "no sourced market price for this product", "", "market", "Break-even vs market"),
    ].join("");
    const other = pr.breakeven_rate === "marr" ? ["WACC", pr.breakeven_price_wacc] : ["MARR", p.breakeven_price_marr];
    $("#priceKpis2").innerHTML = [
      kpi(fmt(pr.accounting_breakeven_price), `Total product cost per tonne, ${sub(u)}`, "simple accounting break-even: a normal year's cost, no tax, no interest", "", "acct_be", "Accounting break-even (TPC / t)"),
      kpi(fmt(other[1]), `Break-even at ${other[0]}, ${sub(u)}`, other[0] === "MARR" ? "the price that earns the minimum acceptable return" : "the price at the cost of capital", "", other[0] === "MARR" ? "marr" : "wacc", `Break-even at ${other[0]}`),
      kpi(fmt(pr.breakeven_price_engine), `Engine running costs only, ${sub(u)}`, "the v0.7 basis: no labour, overhead, insurance, local taxes or general expenses", "", "", "Break-even, engine basis"),
      kpi(pr.byproduct_credit_usd_per_t ? fmt(pr.byproduct_credit_usd_per_t, 1) : "0", `By-product credit per tonne, ${sub(u)}`, pr.byproduct_credit_usd_yr ? `${usdM(pr.byproduct_credit_usd_yr)} a year, counted as revenue` : "no by-product sold", "", "o2_credit", "By-product credit"),
    ].join("");
    $$("#beRate button").forEach((b) => { const on = b.dataset.rate === (S.cfg.breakeven_rate || "wacc"); b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); });
    const mk = pr.market;
    $("#priceNote").innerHTML = (pr.warnings || []).map((w) => `<span class="warn-inline">${esc(w)}</span> `).join("") + mathy(`Break-even basis: ${pr.basis}. Depreciation: ${pr.depreciation_basis || "straight line"}. Margin: ${pr.margin_definition}; m ≥ 0, so the price is never below break-even. ` +
      (mk ? `Market reference: ${mk.label}. Source: ${mk.src}` : "No market reference price on file for this product."));
  }
  const TAX_DEF = () => ((S.meta.tax_method || {}).defaults) || { loss_carry_forward: false, input_vat_recoverable: true, customs_duty: false, sales: "export" };
  const taxNow = (k) => (S.cfg.taxes && k in S.cfg.taxes) ? S.cfg.taxes[k] : (k === "sales" ? ((proc() || {}).default_sales || TAX_DEF().sales) : TAX_DEF()[k]);
  function syncTaxes() {
    const set = (id, val) => $$(`#${id} button`).forEach((b) => { const on = b.dataset.v === String(val); b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); });
    set("taxSales", taxNow("sales")); set("taxInVat", taxNow("input_vat_recoverable") ? "1" : "0");
    set("taxLcf", taxNow("loss_carry_forward") ? "1" : "0"); set("taxDuty", taxNow("customs_duty") ? "1" : "0");
    $$("#beRate button").forEach((b) => b.classList.toggle("on", b.dataset.rate === (S.cfg.breakeven_rate || "wacc")));
  }
  function bindTaxes() {
    const sw = (id, key, conv) => $("#" + id).addEventListener("click", (e) => { const b = e.target.closest("button[data-v]"); if (!b) return;
      S.cfg.taxes = { ...(S.cfg.taxes || {}), [key]: conv(b.dataset.v) }; syncTaxes(); markReportStale(); run(); });
    sw("taxSales", "sales", (v) => v); sw("taxInVat", "input_vat_recoverable", (v) => v === "1");
    sw("taxLcf", "loss_carry_forward", (v) => v === "1"); sw("taxDuty", "customs_duty", (v) => v === "1");
    $("#beRate").addEventListener("click", (e) => { const b = e.target.closest("button[data-rate]"); if (!b) return; S.cfg.breakeven_rate = b.dataset.rate; syncTaxes(); markReportStale(); run(); });
  }
  // ------------------------------------------------------------------ v0.9 location: site conditions and incentives
  const LOC_ST = { verified: "verified", indicative: "indicative (used, flagged)", flagged: "not verified: NOT used", missing: "not published: NOT costed", user: "your input" };
  function bindLocation() {
    const upd = (k, v) => { const l = { ...(S.cfg.location || {}) }; if (v === null || v === "" || v === undefined) delete l[k]; else l[k] = v; S.cfg.location = l; markReportStale(); run(); };
    $("#locRegime").addEventListener("change", (e) => upd("regime", e.target.value || null));
    $("#locArea").addEventListener("change", (e) => { const v = e.target.value === "" ? null : +e.target.value; if (v != null && !(v >= 0)) return; upd("land_m2", v); });
    $("#locInfra").addEventListener("change", (e) => { const v = e.target.value === "" ? null : +e.target.value; if (v != null && !(v >= 0)) return; upd("infra_usd", v); });
    $("#locHol").addEventListener("click", (e) => { const b = e.target.closest("button[data-v]"); if (b) upd("holiday", b.dataset.v === "1" ? null : false); });
    $("#locApply").addEventListener("click", (e) => { const b = e.target.closest("button[data-v]"); if (b) upd("apply", b.dataset.v === "1" ? null : false); });
  }
  function renderLocation() {
    const L = S.res.location, lc = S.cfg.location || {}, on = lc.apply !== false;
    const segOn = (id, v) => $$(`#${id} button`).forEach((b) => { const o = b.dataset.v === v; b.classList.toggle("on", o); b.setAttribute("aria-pressed", String(o)); });
    segOn("locApply", on ? "1" : "0"); segOn("locHol", lc.holiday === false ? "0" : "1");
    const info = (S.meta.locations || {})[S.cfg.site];
    $("#locRegime").innerHTML = info ? info.regimes.map((r) => `<option value="${esc(r.id)}"${(L ? L.regime_id : info.default_regime) === r.id ? " selected" : ""}>${esc(r.label)}</option>`).join("") : "<option>no location data</option>";
    $("#locRegime").disabled = !on || !info;
    if (document.activeElement !== $("#locArea")) $("#locArea").value = lc.land_m2 != null ? lc.land_m2 : (L && L.land.area_m2 != null ? L.land.area_m2 : "");
    $("#locAreaHint").textContent = L && L.land.area_src && lc.land_m2 == null ? "(default, flagged)" : "";
    if (document.activeElement !== $("#locInfra")) $("#locInfra").value = lc.infra_usd != null ? lc.infra_usd : "";
    if (!L) {
      $("#locCtx").textContent = on ? "no location data for this site" : "switched off: v0.8 behaviour";
      $("#locTable").innerHTML = ""; $("#locNote").textContent = on ? "" : "Location data is off: no tariffs, land, infrastructure or incentives are applied (the v0.8 result)."; return;
    }
    const inc = L.incentives;
    $("#locCtx").textContent = `${L.zone} · ${L.power_system}`;
    const v = (e) => e.v == null ? "-" : (typeof e.v === "boolean" ? (e.v ? "yes" : "no") : fmt(e.v, e.v < 10 && e.v % 1 ? 3 : 0) + " " + (e.unit || ""));
    const usd = (e) => e.usd == null ? "-" : fmt(e.usd, e.usd < 10 ? 4 : 0) + " " + (e.usd_unit || "USD");
    const row = (e, effect) => `<tr title="${esc((e.src || "") + (e.conditions ? " | Conditions: " + e.conditions : ""))}"><td>${e.status === "verified" || e.status === "user" ? "" : '<i class="ph" title="not verified"></i> '}${esc(e.label)}</td><td>${esc(v(e))}</td><td>${esc(usd(e))}</td><td>${esc(effect)}</td><td>${esc(LOC_ST[e.status] || e.status)}${e.accessed ? `<small>checked ${esc(e.accessed)}</small>` : ""}</td><td class="src">${e.url ? `<a href="${esc(e.url)}" target="_blank" rel="noopener">source</a>` : "-"}</td></tr>`;
    const eff = { "Electricity tariff": isFact() ? "price of every electricity row" : "grid power at night / backstop", "Water tariff": isFact() ? "price of every water row" : "not used (the plant desalinates its own water)", "Natural gas price": "price of every gas row (feed + fuel)" };
    const it = L.items.map((e) => row(e, e.label === "Land lease rate" ? (L.land.costed ? `rent ${usdM(L.land.usd_yr)}/yr on ${fmt(L.land.area_m2)} m²` : "not costed") :
      e.label.startsWith("Site infrastructure") ? (L.infra_usd ? `${usdM(L.infra_usd)} capitalised` : "not costed") : (eff[e.label] || ""))).join("");
    const ir = [row(inc.cit_holiday, inc.cit_holiday_yr ? `no income tax in operation years 1-${inc.cit_holiday_yr}` : "no holiday"),
      row(inc.customs, inc.customs_exempt ? "duty on imported equipment = 0" : "5% duty charged"),
      row(inc.vat, inc.vat_special_zone ? "purchases zero-rated: no unrecovered VAT" : "standard VAT rules")].join("");
    const ch = (L.tariff_changes || []).filter((c) => c.to != null);
    $("#locTable").innerHTML = `<table class="scen-table dc-table tax-table"><thead><tr><th>Item</th><th>Value</th><th>In USD</th><th>Effect here</th><th>Status</th><th class="src">Source</th></tr></thead><tbody>
      <tr class="grp"><td colspan="6">Costs at ${esc(siteShort(L.site))} (${esc(L.regime)})</td></tr>${it}<tr class="grp"><td colspan="6">Incentives</td></tr>${ir}</tbody></table>`;
    $("#locNote").innerHTML = (ch.length ? `Prices replaced by this site's tariffs: ${ch.map((c) => `${esc(c.item)} ${fmt(c.from, 3)} → ${fmt(c.to, 3)} ${esc(c.unit)}`).join("; ")}. ` : "") +
      (L.missing.length ? `<span class="warn-inline">Not published, so not costed (a site with missing data can look cheaper than it is): ${esc(L.missing.join(", "))}.</span> ` : "") +
      `OMR converted at ${fmt(L.fx_usd_per_omr, 4)} USD/OMR (fixed peg). ${esc(inc.notes || "")} Each value, its source and the date it was checked are stored in locations.json; edit that file to update a tariff (the next run uses it).`;
  }
  // ------------------------------------------------------------------ v0.9 financing
  function bindFinancing() {
    const par = (id, key, scale) => $("#" + id).addEventListener("change", (e) => {
      const v = e.target.value === "" ? pdef(key).value : +e.target.value / scale; if (!isFinite(v)) return;
      setParam(key, v); markReportStale(); run(); });
    par("finDebt", "financing.debt_frac", 100); par("finKd", "financing.kd_nominal", 100);
    par("finTenor", "financing.tenor_yr", 1); par("finGrace", "financing.grace_yr", 1);
    $("#finRep").addEventListener("click", (e) => { const b = e.target.closest("button[data-v]"); if (!b) return;
      S.cfg.financing = { ...(S.cfg.financing || {}), repayment: b.dataset.v }; markReportStale(); run(); });
    $("#finKe").addEventListener("change", (e) => { const f = { ...(S.cfg.financing || {}) };
      if (e.target.value === "") delete f.ke; else f.ke = +e.target.value / 100; S.cfg.financing = f; markReportStale(); run(); });
  }
  function renderFinancing() {
    const f = (S.res.profitability || {}).financing, el = $("#finKpis");
    if (!f) { el.innerHTML = '<p class="hint">Financing needs a selling price.</p>'; $("#finTable").innerHTML = ""; return; }
    const keep = (id, v) => { if (document.activeElement !== $(id)) $(id).value = v; };
    keep("#finDebt", +(f.debt_frac * 100).toFixed(2)); keep("#finKd", +(f.kd_nominal * 100).toFixed(3));
    keep("#finTenor", f.tenor_yr); keep("#finGrace", f.grace_yr);
    keep("#finKe", (S.cfg.financing || {}).ke != null ? +((S.cfg.financing.ke) * 100).toFixed(2) : "");
    $$("#finRep button").forEach((b) => { const o = b.dataset.v === f.repayment; b.classList.toggle("on", o); b.setAttribute("aria-pressed", String(o)); });
    $("#finCtx").textContent = `${pct(f.debt_frac)} debt · ${pct(f.equity_frac)} equity · ${f.mode === "implied" ? "cost of equity implied by the WACC" : "WACC built from the components"}`;
    const k = (lab, val, sub2) => `<div class="kpi"><div class="k">${lab}</div><div class="v">${val}</div>${sub2 ? `<div class="s">${sub2}</div>` : ""}</div>`;
    el.innerHTML = [k("Loan incl. capitalised interest", usdM(f.loan_usd + f.idc_usd), `interest during construction ${usdM(f.idc_usd)}`),
      k("Loan rate, real", pct(f.kd_real, 2), `${pct(f.kd_nominal, 2)} nominal, ${pct(f.inflation, 1)} inflation`),
      k("Cost of equity", pct(f.ke, 1), f.mode === "implied" ? "implied: (WACC - D·kd·(1-t)) / E" : "your input"),
      k("WACC used", pct(f.wacc, 2), `check: E·ke + D·kd·(1-t) = ${pct(f.check, 2)}`),
      k("Equity IRR", pct(f.equity_irr, 1), `project IRR ${pct(f.project_irr, 1)}`),
      k("Equity NPV at ke", usdM(f.equity_npv_usd), `project NPV at WACC ${usdM(f.project_npv_usd)}`),
      k("Interest tax shield", usdM(f.tax_shield_usd), `PV ${usdM(f.tax_shield_pv_usd)}; none inside a tax holiday`),
      k("Lowest DSCR", f.min_dscr == null ? "-" : fmt(f.min_dscr, 2) + "x", `average ${f.avg_dscr == null ? "-" : fmt(f.avg_dscr, 2) + "x"}`)].join("");
    const M = (v) => v == null ? "-" : fmt(v / 1e6, 1);
    $("#finTable").innerHTML = `<table class="scen-table dc-table"><thead><tr><th>Year</th><th>Phase</th><th>Draw</th><th>Opening</th><th>Interest</th><th>Principal</th><th>Closing</th><th>Tax shield</th><th>DSCR</th><th>Project CF</th><th>Equity CF</th></tr></thead><tbody>
      ${f.schedule.map((s) => `<tr><td>${s.year}</td><td>${esc(s.phase)}</td><td>${M(s.draw)}</td><td>${M(s.opening)}</td><td>${M(s.interest)}${s.interest_capitalised ? "<small>capitalised</small>" : ""}</td><td>${M(s.principal)}</td><td>${M(s.closing)}</td><td>${M(s.tax_shield)}</td><td>${s.dscr == null ? "-" : fmt(s.dscr, 2)}</td><td>${M(s.project_cf)}</td><td><b>${M(s.equity_cf)}</b></td></tr>`).join("")}</tbody></table>
      <p class="footnote">USD million, constant (real) dollars. DSCR = cash available for debt service / (interest + principal).</p>`;
    const flag = (f.flagged || []).length ? `<span class="warn-inline">Not verified: ${esc(f.flagged.map((x) => plabel(x)).join(", "))} (the debt share comes from an ambiguous press figure; set your own).</span> ` : "";
    $("#finNote").innerHTML = flag + (f.warning ? `<span class="warn-inline">${esc(f.warning)}</span> ` : "") + esc(f.method) +
      " The break-even, NPV and IRR above stay on the project basis, so financing never moves the feasibility verdict; it changes what the shareholders put in and get back. Sources: " +
      esc(Object.values(f.src || {}).join(" | "));
  }
  function renderTaxes() {
    const pr = S.res.pricing; if (!pr) return;
    const tm = pr.tax_method || {};
    $("#taxBanner").innerHTML = `<b>Method.</b> ${esc((tm.banner || "").replace(/^Tax method:\s*/i, ""))}`;
    $("#taxCtx").textContent = `${pr.taxes.length} lines · ${(S.res.location || {}).regime || "no location regime"}`;
    const M = (v) => v == null ? "-" : num(v) ? (Math.abs(v) < 5e4 ? (v === 0 ? "0" : fmt(v / 1e6, 2)) : fmt(v / 1e6, 1)) : "-";
    $("#taxTable").innerHTML = `<table class="scen-table dc-table tax-table"><thead><tr><th>Tax</th><th>Rate</th><th>Applies to</th><th>How it is counted</th><th>USD M per year</th><th>USD M once</th></tr></thead><tbody>
      ${pr.taxes.map((t) => `<tr title="${esc("Source: " + (t.src || ""))}"><td>${t.status === "flagged" ? '<i class="ph" title="flagged: not verified"></i> ' : ""}${esc(t.tax)}${t.note ? `<small>${esc(t.note)}</small>` : ""}</td><td>${pct(t.rate, t.rate && t.rate < 0.1 ? 1 : 0)}</td><td>${esc(t.base)}</td><td>${esc(t.treatment)}</td><td>${M(t.usd_yr)}</td><td>${M(t.usd_once)}</td></tr>`).join("")}</tbody></table>`;
    $("#taxNote").innerHTML = (pr.warnings || []).filter((w) => /zero-rated/.test(w)).map((w) => `<span class="warn-inline">${esc(w)}</span> `).join("") + esc([tm.cit, tm.output_vat, tm.input_vat, tm.customs_duty, tm.local_taxes].filter(Boolean).join(" ")) + " Hover a row for its source. A dot marks a value or rule that is not verified.";
    syncTaxes();
  }

  // ------------------------------------------------------------------ §01 product recipe (factored presets read-only, custom editable)
  const GRP = [["raw_materials", "Raw materials"], ["utilities", "Utilities"], ["byproducts", "By-products (sold, counted as revenue)"]];
  const isFlag = (s) => /^\s*(FLAG|TODO)/i.test(String(s || ""));
  function recipeRO(r) {
    const vi = r.variable_items || {}, cb = r.capex_basis || {}, pd = r.product_def || {};
    const row = (i) => `<tr title="${esc("Quantity: " + i.qty_src + " | Price: " + i.price_src)}"><td>${i.flagged ? '<i class="ph" title="flagged: not verified"></i> ' : ""}${sub(i.name)}</td><td>${fmt(i.qty_per_t, i.qty_per_t < 10 ? 4 : 2)} ${esc(i.unit)}</td><td>${fmt(i.price, i.price < 10 ? 3 : 1)} ${esc(i.price_unit)}</td><td>${fmt(i.usd_per_t, 1)}</td><td class="src">${esc(isFlag(i.qty_src) ? i.qty_src : isFlag(i.price_src) ? i.price_src : i.qty_src)}</td></tr>`;
    let body = "";
    GRP.forEach(([g, lab]) => { const items = vi[g] || []; body += `<tr class="grp"><td colspan="5">${lab}</td></tr>` + (items.length ? items.map(row).join("") : `<tr><td colspan="5" class="muted">${g === "utilities" && pd.utilities_note ? '<i class="ph"></i> ' + esc(pd.utilities_note) : "none"}</td></tr>`); });
    const capRows = cb.method === "scaled" ? [
      ["Reference plant", esc(cb.ref_label || "-")], ["Reference cost", usdM(cb.ref_cost_usd) + (cb.ref_year ? ` (${cb.ref_year} USD)` : "")],
      ["Reference capacity", tpy(cb.ref_capacity_tpa) + "/yr"], ["Scaling exponent n", fmt(cb.exponent, 2)],
      ["CEPCI correction", cb.cepci_ref ? `${fmt(cb.cepci_new, 1)} ÷ ${fmt(cb.cepci_ref, 1)} = ${fmt(cb.fe, 3)}` : "none (cost stays in its own year)"],
      ["Your FCI", `<b>${usdM(cb.fci_usd)}</b>${cb.capex_mult !== 1 ? ` (× ${fmt(cb.capex_mult, 2)})` : ""}`]] : [["Typed FCI", `<b>${usdM(cb.fci_usd)}</b>`]];
    return `<div class="recipe-grid"><div><table class="scen-table dc-table recipe-table"><thead><tr><th>Item</th><th>Per tonne of product</th><th>Price</th><th>USD per t</th><th class="src">Source</th></tr></thead><tbody>${body}</tbody></table></div>
      <div><h4 class="mini">Build cost basis ${cb.flagged ? '<i class="ph" title="flagged: not verified"></i>' : ""}</h4><table class="scen-table dc-table mech-kv"><tbody>${capRows.map(([a, b]) => `<tr><td>${a}</td><td>${b}</td></tr>`).join("")}</tbody></table>
      <p class="footnote">${mathy(cb.equation || "")}. ${esc(cb.src || "")}</p>
      <h4 class="mini">Labour basis</h4><p class="footnote">${isFlag(pd.n_np_src) ? '<i class="ph"></i> ' : ""}${fmt(pd.n_np)} fluid-processing steps (N<sub>np</sub>)${pd.n_p ? `, ${fmt(pd.n_p)} solids step(s) (P)` : ""}. ${esc(pd.n_np_src || "")}</p></div></div>`;
  }
  function recipeEdit(prd) {
    const it = (g, i, x) => `<tr data-grp="${g}" data-i="${i}"><td><input class="txt" data-f="name" value="${esc(x.name)}" aria-label="Name" maxlength="60"></td>
      <td><input class="num sm" data-f="qty" type="number" step="any" min="0" value="${x.qty}" aria-label="Quantity per tonne of product"></td>
      <td><input class="txt sm" data-f="unit" value="${esc(x.unit || "")}" aria-label="Unit" maxlength="24"></td>
      <td><input class="num sm" data-f="price" type="number" step="any" min="0" value="${x.price}" aria-label="Price"></td>
      <td><input class="txt sm" data-f="price_unit" value="${esc(x.price_unit || "USD/unit")}" aria-label="Price unit" maxlength="24"></td>
      <td>${isFlag(x.qty_src) || isFlag(x.price_src) ? '<i class="ph" title="copied from a preset: not verified"></i>' : ""}<button type="button" class="link rm" data-rm="${g}:${i}" aria-label="Remove ${esc(x.name)}">remove</button></td></tr>`;
    const tables = GRP.map(([g, lab]) => `<h4 class="mini">${lab}</h4><table class="scen-table dc-table edit-table"><thead><tr><th>Name</th><th>Per tonne of product</th><th>Unit</th><th>Price, USD per unit</th><th>Price unit</th><th></th></tr></thead><tbody>
      ${(prd[g] || []).map((x, i) => it(g, i, x)).join("") || `<tr><td colspan="6" class="muted">none</td></tr>`}</tbody></table><button type="button" class="btn ghost sm" data-add="${g}">Add a row</button>`).join("");
    const c = prd.capex || {}, sc = c.method !== "fci";
    const fld = (k, lab, val, extra = "") => `<label>${lab}<input class="num sm" data-cx="${k}" type="number" step="any" value="${val == null ? "" : val}" ${extra}></label>`;
    return `<form class="dc-form custom-head" autocomplete="off" onsubmit="return false">
        <label>Product name<input class="txt" id="cName" maxlength="60" value="${esc(prd.name || "")}"></label>
        <label>Short label for units <span>e.g. CH3OH</span><input class="txt" id="cFormula" maxlength="16" value="${esc(prd.formula || "")}"></label>
        <label>Market price (optional) <span>USD per t, read-only reference</span><input class="num sm" id="cMkt" type="number" step="any" min="0" value="${prd.market_price == null ? "" : prd.market_price}" placeholder="none"></label>
        <label>Start again from <select id="cFrom" class="select sm"><option value="">keep my entries</option>${S.meta.processes.filter((p) => p.engine === "factored" && p.id !== "custom").map((p) => `<option value="${p.id}">${esc(p.name)} (copy)</option>`).join("")}<option value="custom">blank</option></select></label>
      </form>
      ${tables}
      <h4 class="mini">Build cost basis (CAPEX) ${info("scaling")}</h4>
      <div class="seg2 cx-mode" id="cxMode" role="group" aria-label="CAPEX basis"><button type="button" data-m="scaled" class="${sc ? "on" : ""}">Scale a known plant (six-tenths rule)</button><button type="button" data-m="fci" class="${sc ? "" : "on"}">Type the FCI</button></div>
      <form class="dc-form" autocomplete="off" onsubmit="return false">${sc
        ? `<label>Known plant<input class="txt" data-cx="ref_label" value="${esc(c.ref_label || "")}" maxlength="120"></label>${fld("ref_cost_usd", "Its cost <span>USD</span>", c.ref_cost_usd, 'min="0"')}${fld("ref_capacity_tpa", "Its capacity <span>t per year</span>", c.ref_capacity_tpa, 'min="1"')}${fld("exponent", "Exponent n <span>0.3 to 1.2</span>", c.exponent == null ? 0.6 : c.exponent, 'min="0.3" max="1.2"')}${fld("cepci_ref", "CEPCI, its year <span>blank = none</span>", c.cepci_ref)}${fld("cepci_new", "CEPCI, today <span>blank = none</span>", c.cepci_new)}`
        : `${fld("fci_usd", "Fixed capital investment <span>USD, for your capacity</span>", c.fci_usd, 'min="0"')}`}
        ${fld("n_np", "Fluid-processing steps N<sub>np</sub> <span>for operating labour</span>", prd.n_np, 'min="0" max="200" data-top="1"')}${fld("n_p", "Solids-handling steps P", prd.n_p || 0, 'min="0" max="20" data-top="1"')}</form>`;
  }
  function renderRecipe() {
    const p = proc(); if (!p || p.engine !== "factored") return;
    const cust = p.id === "custom";
    $("#recipeTitle").innerHTML = `${cust ? "Your product" : "What goes into one tonne"} <span class="term">raw materials, utilities, by-products, CAPEX basis</span>`;
    $("#recipeIntro").innerHTML = cust ? "Describe any chemical: what it consumes per tonne, what it sells as by-products, and a known plant to scale the build cost from (or type the FCI). Every change re-runs the model. Values copied from a preset keep their source and their flag; anything you type is marked as your input." :
      `The ${esc(p.name.toLowerCase())} preset, with the source of every number. Hover a row for the full source; a dot marks a value that is not verified. <button type="button" class="link" id="toCustom">Edit a copy as a custom product</button>`;
    const fresh = S.res && S.res.config.process === p.id;
    if (cust) {
      const ae = document.activeElement, focusKey = ae && ae.closest && ae.closest("#recipeBody") ? (ae.id || (ae.dataset.f ? ae.closest("tr").dataset.grp + ae.closest("tr").dataset.i + ae.dataset.f : ae.dataset.cx)) : null;
      if (!focusKey) $("#recipeBody").innerHTML = recipeEdit(S.cfg.product || customFrom("methanol"));
    } else if (fresh) $("#recipeBody").innerHTML = recipeRO(S.res);
    $("#recipeCtx").textContent = fresh ? `${(S.res.product_flags || []).length} values flagged` : "";
    $("#recipeWarns").innerHTML = fresh ? (S.res.product_flags || []).map((f) => `<div class="warn"><span><b>${esc(f.label)}:</b> ${esc(String(f.why || "").replace(/^FLAGGED:\s*/i, ""))}</span></div>`).join("") : "";
    $("#recipeNote").textContent = fresh && cust ? "Quantities are per tonne of product; price × quantity gives the cost per tonne. Raw materials and utilities are variable costs; maintenance, labour, overhead, insurance, local taxes and general expenses are added from the textbook factors (§02, total product cost)." : "";
  }
  let recTimer = null;
  function recipeChanged(rerender) { if (rerender) $("#recipeBody").innerHTML = recipeEdit(S.cfg.product); $("#prodTag").textContent = S.cfg.product.name; clearTimeout(recTimer); recTimer = setTimeout(() => { markReportStale(); run(); }, 300); }
  function bindRecipe() {
    const body = $("#recipeBody");
    $("#recipePanel").addEventListener("click", (e) => { if (e.target.id === "toCustom") {
      const from = S.cfg.process, keep = { site: S.cfg.site, margin: S.cfg.margin, capacity_tpa: S.cfg.capacity_tpa, taxes: S.cfg.taxes };
      chooseProduct("custom"); S.cfg.product = customFrom(from); Object.assign(S.cfg, keep); buildProcess(); syncInputs(); run(); } });
    body.addEventListener("click", (e) => {
      const prd = S.cfg.product; if (!prd) return;
      const add = e.target.closest("[data-add]"), rm = e.target.closest("[data-rm]"), mb = e.target.closest("#cxMode button");
      if (add) { (prd[add.dataset.add] = prd[add.dataset.add] || []).push({ name: "New item " + ((prd[add.dataset.add] || []).length + 1), qty: 0, unit: "t", price: 0, price_unit: "USD/t", qty_src: "user input", price_src: "user input" }); recipeChanged(true); }
      else if (rm) { const [g, i] = rm.dataset.rm.split(":"); prd[g].splice(+i, 1); recipeChanged(true); }
      else if (mb && mb.dataset.m !== (prd.capex || {}).method) {
        prd.capex = mb.dataset.m === "fci" ? { method: "fci", fci_usd: S.res && S.res.config.process === "custom" ? Math.round(S.res.capex_total_usd) : 1e8, src: "user input" }
          : { method: "scaled", ref_label: "reference plant", ref_cost_usd: 1e8, ref_capacity_tpa: S.cfg.capacity_tpa, exponent: 0.6, cepci_ref: null, cepci_new: null, src: "user input" };
        recipeChanged(true);
      }
    });
    body.addEventListener("change", (e) => {
      const t = e.target, prd = S.cfg.product; if (!prd) return;
      const raw = t.value.trim(), nv = raw === "" ? null : +raw;
      if (t.id === "cFrom") { if (!raw) return; S.cfg.product = raw === "custom" ? { name: "My product", formula: "product", raw_materials: [{ name: "Raw material A", qty: 1, unit: "t", price: 100, price_unit: "USD/t", qty_src: "user input", price_src: "user input" }], utilities: [], byproducts: [], capex: { method: "fci", fci_usd: 1e8, src: "user input" }, n_np: 6, n_p: 0, n_np_src: "user input", market_price: null, market_src: "user input" } : customFrom(raw); recipeChanged(true); return; }
      if (t.id === "cName") { prd.name = raw || "My product"; recipeChanged(false); buildProcess(); return; }
      if (t.id === "cFormula") { prd.formula = raw || "product"; recipeChanged(false); return; }
      if (t.id === "cMkt") { prd.market_price = nv; prd.market_src = "user input"; renderMarket(); recipeChanged(false); return; }
      const tr = t.closest("tr[data-grp]");
      if (tr && t.dataset.f) {
        const x = prd[tr.dataset.grp][+tr.dataset.i], f = t.dataset.f;
        if (f === "qty" || f === "price") { if (nv == null || !isFinite(nv) || nv < 0) { t.classList.add("bad"); return; } x[f] = nv; x[f + "_src"] = "user input"; }
        else x[f] = raw;
        t.classList.remove("bad"); recipeChanged(false); return;
      }
      const k = t.dataset.cx; if (!k) return;
      if (t.dataset.top) { if (nv == null || nv < 0) { t.classList.add("bad"); return; } prd[k] = nv; if (k === "n_np") prd.n_np_src = "user input"; }
      else { prd.capex = { ...(prd.capex || {}), [k]: k === "ref_label" ? raw : nv, src: "user input" }; }
      t.classList.remove("bad"); recipeChanged(false);
    });
  }

  // ------------------------------------------------------------------ §02 mechanical design (ASME), read defensively
  // result.mech_design (engine v0.7, ENGINE.md "Mechanical design block"): vessels (ASME VIII-1 / API 625 storage),
  // piping (B31.3), comparison with the engine's cost lines. Every field is optional here; the panel hides when absent.
  const nOr = (v, d = 1, u = "") => num(v) ? fmt(v, d) + (u ? " " + u : "") : "-";
  const usdMx = (v) => num(v) ? (Math.abs(v) >= 1e9 ? "USD " + fmt(v / 1e9, 2) + " bn" : Math.abs(v) >= 1e6 ? "USD " + fmt(v / 1e6, Math.abs(v) >= 1e8 ? 0 : 1) + " M" : "USD " + fmt(v)) : "-";
  const clauseOf = (eq) => { const m = /^\s*([A-Z]{1,3}-\d+[^ ]*(?:\s*\([^)]*\))*)/.exec(String(eq || "")); return m ? m[1] : ""; };
  const tonnes = (kg) => num(kg) ? fmt(kg / 1000, kg >= 1e5 ? 0 : 1) + " t" : "-";
  function mechCmp(md, v) {
    const lab = String(v.label || v.key || "").toLowerCase();
    return (Array.isArray(md.comparison) ? md.comparison : []).find((c) => String(c.item || "").toLowerCase().split("+").some((p) => p.trim() && lab.includes(p.trim())));
  }
  function mechCard(md, v) {
    const sh = isObj(v.shell) ? v.shell : {}, hd = isObj(v.head) ? v.head : {}, wt = isObj(v.weight) ? v.weight : {}, co = isObj(v.cost) ? v.cost : null;
    const row = (l, val, cls = "") => val == null || val === "" || val === "-" ? "" : `<tr${cls ? ` class="${cls}"` : ""}><td>${l}</td><td>${val}</td></tr>`;
    const flagS = v.s_status === "flagged" ? ' <i class="ph" title="Allowable stress not yet read from ASME II-D (flagged input)"></i>' : "";
    const size = v.id_m != null ? `ID ${nOr(v.id_m, 1, "m")} × ${nOr(v.tt_length_m, 1, "m")} tan-tan${v.orientation ? ", " + esc(v.orientation) : ""}`
      : v.diameter_m != null ? `diameter ${nOr(v.diameter_m, 1, "m")}, liquid height ${nOr(v.liquid_height_m, 1, "m")}` : "";
    const cmp = mechCmp(md, v);
    const rows = [
      row("Code", sub(v.code || "")),
      row("Code clauses", [sh.governing ? "shell " + esc(sh.governing) : "", clauseOf(hd.equation) ? "head " + esc(clauseOf(hd.equation)) : ""].filter(Boolean).join("; ")),
      row("Service", sub(v.service || "")),
      row("Number and size", v.n_vessels != null ? `${fmt(v.n_vessels)} × ${size}` : size),
      row("Design pressure P", num(v.p_design_mpa) ? `${nOr(v.p_design_mpa, 2, "MPa")} <small>operating ${nOr(v.p_op_mpa, v.p_op_mpa < 1 ? 3 : 1)}</small>` : num(v.p_op_mpa) ? `operating ${nOr(v.p_op_mpa, 3, "MPa")}` : ""),
      row("Design temperature T", num(v.t_design_c) ? `${nOr(v.t_design_c, 0, "°C")} <small>operating ${nOr(v.t_op_c, v.t_op_c % 1 ? 1 : 0)}${num(v.mdmt_c) ? `, MDMT ${nOr(v.mdmt_c, 0)}` : ""}</small>` : num(v.t_op_c) ? `operating ${nOr(v.t_op_c, v.t_op_c % 1 ? 1 : 0, "°C")}` : ""),
      row("Material", sub(v.material || "")),
      row("Allowable stress S", num(v.s_mpa) ? nOr(v.s_mpa, 1, "MPa") + flagS : ""),
      row("Joint efficiency E", num(v.joint_eff) ? fmt(v.joint_eff, 2) : ""),
      row("Corrosion allowance CA", num(v.ca_mm) ? nOr(v.ca_mm, 1, "mm") : ""),
      row("Shell thickness t", num(sh.t_nominal_mm) ? `<b>${nOr(sh.t_nominal_mm, 0, "mm")}</b> nominal <small>required ${nOr(sh.t_required_mm, 1)} mm</small>` : ""),
      row("Head thickness t", num(hd.t_nominal_mm) ? `<b>${nOr(hd.t_nominal_mm, 0, "mm")}</b> nominal <small>required ${nOr(hd.t_required_mm, 1)} mm${hd.type ? ", " + esc(hd.type) : ""}</small>` : ""),
      row("Stored", num(v.stored_t) ? fmt(v.stored_t) + " t NH₃" : ""),
      row("Weight", num(wt.each_kg) ? `${tonnes(wt.each_kg)} each${v.n_vessels > 1 ? `, ${tonnes(wt.total_kg)} in all` : ""}` : ""),
      row("Purchased cost (weight-based)", co && num(co.purchased_usd) ? `${usdMx(co.purchased_usd)}${v.n_vessels > 1 ? ` <small>${usdMx(co.purchased_usd_each)} each</small>` : ""}${co.in_correlation_range === false ? ' <i class="ph" title="Outside the correlation range: extrapolated"></i>' : ""}` : v.cost === null ? "not costed (no sourced correlation)" : ""),
      row("Installed (Hand factor)", co && num(co.installed_hand_usd) ? usdMx(co.installed_hand_usd) : ""),
      cmp ? row("Model's cost line", cmp.engine_block ? `${esc(cmp.engine_block)}: ${usdMx(cmp.engine_usd)}${num(cmp.ratio) ? ` <small>installed ASME ÷ model = ${fmt(cmp.ratio, cmp.ratio < 1 ? 2 : 1)}×${cmp.like_for_like === false ? ", not like for like" : ""}</small>` : ""}` : "no line in the model (a CAPEX gap)", "cmp") : "",
    ].join("");
    const notes = (Array.isArray(v.notes) ? v.notes : []).concat(cmp && cmp.note ? [cmp.note] : []);
    return `<div class="mech-card"><h4>${sub(v.label || v.key || "Vessel")}</h4><table class="scen-table mech-kv"><tbody>${rows}</tbody></table>
      ${notes.length ? `<details class="mech-more"><summary>${notes.length} design note${notes.length > 1 ? "s" : ""}</summary><ul>${notes.map((n) => `<li>${mathy(n)}</li>`).join("")}</ul></details>` : ""}</div>`;
  }
  function renderMech() {
    const md = S.res && S.res.mech_design, panel = $("#mechPanel");
    if (!isObj(md)) { panel.hidden = true; return; }
    panel.hidden = false;
    const vessels = (Array.isArray(md.vessels) ? md.vessels : []).filter(isObj);
    $("#mechVessels").innerHTML = vessels.map((v) => mechCard(md, v)).join("") || `<p class="hint">No vessels sized for this product.</p>`;
    const pipes = (Array.isArray(md.piping) ? md.piping : []).filter(isObj);
    $("#mechPipeHead").hidden = !pipes.length;
    $("#mechPiping").innerHTML = pipes.length ? `<table class="scen-table mech-pipe"><thead><tr><th>Line</th><th>Material</th><th>Design P, MPa</th><th>Flow, kg/s</th><th>Bore needed, mm</th><th>Pipe chosen</th><th>Wall needed, mm</th><th>Velocity, m/s</th></tr></thead><tbody>
      ${pipes.map((p) => { const k = isObj(p.pick) ? p.pick : null;
        return `<tr title="${esc(p.equation || "")}"><td>${sub(p.label || p.key || "")}<small>${esc(p.code || "")}${p.service ? " · " + sub(p.service) : ""}</small></td><td>${sub(p.material || "-")}</td><td>${nOr(p.p_design_mpa, 2)}</td><td>${nOr(p.mass_flow_kg_s, 2)}</td><td>${nOr(p.d_required_mm, 0)}</td>
        <td>${k ? `NPS ${fmt(k.nps_in, k.nps_in % 1 ? 1 : 0)} ${esc(k.schedule || "")}${k.n_parallel > 1 ? ` × ${fmt(k.n_parallel)}` : ""}<small>wall ${nOr(k.wall_mm, 2)} mm</small>` : "none fits"}</td>
        <td>${k ? nOr(k.t_min_nominal_mm, 2) : "-"}</td><td>${k ? nOr(k.velocity_ms, 1) : "-"}<small>limit ${nOr(p.velocity_limit_ms, 0)}</small></td></tr>`; }).join("")}</tbody></table>` : "";
    const notes = [];
    pipes.forEach((p) => (Array.isArray(p.notes) ? p.notes : []).forEach((n) => notes.push(n)));
    $("#mechNotes").innerHTML = [...new Set(notes)].map((n) => `<li>${mathy(n)}</li>`).join("");
    const c = isObj(md.cost) ? md.cost : {};
    $("#mechCtx").textContent = `${vessels.length} vessel types${pipes.length ? ` · ${pipes.length} pipe runs` : ""}${num(c.purchased_total_usd) ? ` · ${usdMx(c.purchased_total_usd)} purchased` : ""}`;
    const nf = Array.isArray(md.flagged_inputs) ? md.flagged_inputs.length : 0;
    $("#mechNote").innerHTML = [md.scope ? esc(md.scope) : "",
      num(c.cepci_to) ? `Costs in ${esc(c.cost_year || "")} USD (CEPCI ${fmt(c.cepci_basis, 1)} to ${fmt(c.cepci_to, 1)}), installed = purchased × Hand factor ${fmt(c.hand_factor, 1)}.` : "",
      nf ? `${nf} mechanical-design inputs have no verified source yet (flagged); they do not move the cost per tonne${md.use_for_capex ? "" : " because this block is not fed back into the CAPEX"}.` : ""].filter(Boolean).join(" ");
  }
  function renderProfit() {
    const p = S.res.profitability, u = S.res.unit;
    if (!p) { $("#profitKpis").innerHTML = ""; return; }
    $("#profitCtx").innerHTML = p.price != null ? `selling at ${fmt(p.price)} ${sub(u)} · cost of capital (WACC) ${fmt(p.assumptions["plant.wacc"] * 100, 1)}%, real · tax ${fmt(p.assumptions["finance.tax_rate"] * 100)}%` : "no selling price set";
    const kpi = (v, l, s, cls, g, term) => `<div class="kpi"><div class="v ${cls || ""}">${v}</div><div class="l">${l}${info(g || "")}</div>${term ? `<div class="term">${term}</div>` : ""}${s ? `<div class="s">${s}</div>` : ""}</div>`;
    if (p.price == null) {
      $("#profitKpis").innerHTML = kpi(fmt(p.breakeven_price), `Lowest price that still breaks even, ${sub(u)}`, "sell below this and you lose money", "", "breakeven", "Break-even price");
      $("#profitKpis2").innerHTML = ""; $("#cashflow").innerHTML = `<p class="footnote">Add a selling price in §01 to see profit.</p>`;
      $("#marrKpis").innerHTML = p.breakeven_price_marr == null ? "" : kpi(fmt(p.breakeven_price_marr), `Price needed to earn the MARR (${pct(p.marr, 1)}), ${sub(u)}`, "NPV at MARR = 0", "", "marr", "Minimum price at MARR");
      $("#profitNote").textContent = "No sourced market price yet. Type a selling price in §01 to see profit, return and payback.";
      return;
    }
    const bor = p.breakeven_operating_rate;
    const fullTpc = p.basis === "full"
      ? `<div class="s full-tpc">Counted on the full total product cost: every textbook running cost (labour, overhead, insurance, local taxes, royalties, general expenses), by-product sales and any VAT or duty that cannot be recovered.</div>` : "";
    $("#profitKpis").innerHTML = [
      kpi(usdB(p.npv_usd), "Total profit in today's money", "after tax. Above zero means the project earns more than its cost of capital (WACC).", p.npv_usd >= 0 ? "pos" : "neg", "npv", "Net present value (NPV)").replace(/<\/div>$/, fullTpc + "</div>"),
      kpi(p.irr == null ? "no positive return" : pct(p.irr, 1), "Yearly return on the money", `after tax, real. Good if it is above the cost of capital, ${fmt(p.assumptions["plant.wacc"] * 100, 1)}%.`, p.irr != null && p.irr >= p.assumptions["plant.wacc"] ? "pos" : "neg", "irr", "Internal rate of return (IRR)"),
      kpi(yrs(p.payback_yr), "Years to get the money back", "counted from start-up, ignoring interest", "", "payback", "Payback period"),
      kpi(fmt(p.breakeven_price), `Lowest price that still breaks even, ${sub(u)}`, `NPV = 0 at the cost of capital · selling at ${fmt(p.price)} · cost to make: ${fmt(S.res.lcox)}`, "", "breakeven", "Break-even price"),
    ].join("");
    const marr = p.marr, dec = p.marr_decision;
    $("#marrKpis").innerHTML = marr == null ? "" : [
      kpi(dec === "accept" ? "Accept" : "Reject", "Investment decision" + info("marr"),
        `IRR ${p.irr == null ? "none" : pct(p.irr, 1)} ${dec === "accept" ? "≥" : "<"} MARR ${pct(marr, 1)}`, dec === "accept" ? "pos" : "neg", "", "Decision rule: IRR vs MARR"),
      kpi(usdB(p.npv_marr_usd), "Total profit in today's money at MARR", `discounted at ${pct(marr, 1)} instead of the cost of capital`, p.npv_marr_usd >= 0 ? "pos" : "neg", "npv", "NPV at MARR"),
      kpi(fmt(p.breakeven_price_marr), `Price needed to earn the MARR, ${sub(u)}`, `NPV at MARR = 0 · break-even at WACC: ${fmt(p.breakeven_price)}`, "", "breakeven", "Minimum price at MARR"),
    ].join("");
    $("#profitKpis2").innerHTML = [
      kpi(yrs(p.discounted_payback_yr), "Years to get the money back, counting interest", "", "", "dpayback", "Discounted payback"),
      kpi(p.roi == null ? "-" : pct(p.roi, 1), "Return on investment", "average yearly profit ÷ total investment", "", "roi", "ROI"),
      kpi(bor == null ? "-" : bor > 1 ? "above 100%" : pct(bor), "Minimum output to break even", bor != null && bor > 1 ? "cannot break even at this price, even at full output" : "% of full output needed to cover fixed costs", "", "bor", "Break-even operating rate"),
      kpi(usdB(p.tci_usd), "Total money needed up front", `includes ${usdB(p.working_capital_usd)} of running cash`, "", "tci", "Total capital investment (TCI)"),
    ].join("");
    const a = p.assumptions, opt = p.price_option || {};
    $("#profitNote").textContent = `Price: ${opt.label || "break-even + margin"} (${opt.src || "derived"}). A positive NPV here is guaranteed by construction (the price is at or above break-even); the real test is break-even vs market in §01. How the money is counted: ${fmt(a["finance.construction_yr"])}-year build, ${fmt(a["finance.first_year_capacity_frac"] * 100)}% of full output in year 1, running cash ${fmt(a["finance.working_capital_frac"] * 100)}% of the total investment, equipment written off over ${fmt(a["finance.depreciation_yr"])} years, ${fmt(a["finance.tax_rate"] * 100)}% Oman company tax, ${fmt(a["plant.life_yr"])}-year life. These follow course Chapter 6; sources are in §05.`;
  }
  function drawCashflow() {
    const el = $("#cashflow"), p = S.res.profitability;
    if (!p || !p.cash_flows) { if (p && p.price == null) return; el.innerHTML = ""; return; }
    const rows = p.cash_flows, w = W(el), h = 240, lp = 54, bp = 22, tp = 30;
    const vals = rows.flatMap((r) => [r.cash_flow, r.cumulative, r.discounted_cumulative]);
    const lo = Math.min(0, ...vals), hi = Math.max(0, ...vals), span = (hi - lo) || 1;
    const y = (v) => tp + (h - tp - bp) * (1 - (v - lo) / span), bw = (w - lp) / rows.length;
    const ticks = niceTicks(lo / 1e9, hi / 1e9, 4), xc = (i) => lp + i * bw + bw / 2;
    const line = (key, st) => `<path d="${rows.map((r, i) => (i ? "L" : "M") + xc(i).toFixed(1) + "," + y(r[key]).toFixed(1)).join("")}" fill="none" style="${st}"/>`;
    const every = w < 480 ? 10 : 5;
    let back = -1;
    for (let i = 1; i < rows.length; i++) if (rows[i - 1].cumulative < 0 && rows[i].cumulative >= 0) { back = i; break; }
    const backMark = back >= 0 ? `<line x1="${xc(back)}" x2="${xc(back)}" y1="${tp - 6}" y2="${h - bp}" style="stroke:var(--ok)" stroke-dasharray="3 3"/>
      <text x="${xc(back)}" y="${tp - 10}" text-anchor="${xc(back) > w - 200 ? "end" : "middle"}" style="fill:var(--ok);font-weight:600">money back in year ${rows[back].year}${p.payback_yr != null && w >= 480 ? ` (${fmt(p.payback_yr, 1)} yr after start-up)` : ""}</text>`
      : `<text x="${w}" y="${tp - 10}" text-anchor="end" style="fill:var(--bad);font-weight:600">never pays back at this price</text>`;
    el.innerHTML = `<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="Running total of money over the plant's life">
      ${ticks.map((t) => `<line x1="${lp}" x2="${w}" y1="${y(t * 1e9)}" y2="${y(t * 1e9)}" class="grid"/><text x="${lp - 8}" y="${y(t * 1e9) + 4}" text-anchor="end" class="muted">${fmt(t, Math.abs(t) < 10 && t % 1 ? 1 : 0)}</text>`).join("")}
      <line x1="${lp}" x2="${w}" y1="${y(0)}" y2="${y(0)}" class="axis"/>
      ${rows.map((r, i) => `<rect x="${lp + i * bw + bw * 0.2}" y="${Math.min(y(r.cash_flow), y(0))}" width="${bw * 0.6}" height="${Math.abs(y(r.cash_flow) - y(0))}" style="fill:${r.cash_flow < 0 ? "var(--c-bat)" : "var(--c-wind)"}" opacity=".6"/>`).join("")}
      ${line("cumulative", "stroke:var(--ink);stroke-width:1.8")}
      ${line("discounted_cumulative", "stroke:var(--signal);stroke-width:1.8;stroke-dasharray:4 3")}
      ${backMark}
      ${rows.map((r, i) => i % every === 0 ? `<text x="${xc(i)}" y="${h - 6}" text-anchor="middle" class="muted">${r.year}</text>` : "").join("")}
      <text x="${lp}" y="${tp - 22}" class="muted">USD billion</text>
      ${rows.map((r, i) => `<g class="yr" data-tip="Year ${r.year} (${esc(r.phase)}): ${usdB(r.cash_flow, 3)} in or out · running total ${usdB(r.cumulative)} · in today's money ${usdB(r.discounted_cumulative)}"><rect x="${lp + i * bw}" y="${tp}" width="${bw}" height="${h - tp - bp}" fill="transparent"/><line class="xh" x1="${xc(i)}" x2="${xc(i)}" y1="${tp}" y2="${h - bp}"/></g>`).join("")}
    </svg>
    <div class="legend"><span><i style="background:var(--c-wind);opacity:.6"></i>money in or out each year (cash flow)</span><span><i style="background:var(--ink)"></i>running total</span><span><i style="background:var(--signal)"></i>running total in today's money (ends at NPV)</span><span>year 0 = construction starts</span></div>`;
  }
  function renderOpexSplit() {
    const o = S.res.opex;
    if (!o || !o.per_unit) { $("#opexSplit").innerHTML = ""; return; }
    const repl = o.replacements_annualised_usd_yr / S.res.production.product_t_yr;
    $("#opexSplit").innerHTML = `<span>Paying back the build cost <b>${fmt(o.per_unit.capital)}</b>${info("capital_charge")}</span><span>Running costs <b>${fmt(o.per_unit.opex)}</b>${info("opex")}</span>${S.res.engine === "factored" ? "" : `<span>Part replacements (stacks, batteries) <b>${fmt(repl)}</b></span>`}<span>Running costs <b>${fmt(o.total_usd_yr / 1e6)}</b> M USD per year (fixed ${fmt(o.fixed_usd_yr / 1e6)}, varies with output ${fmt(o.variable_usd_yr / 1e6)})</span>`;
  }
  function drawScenarios() {
    const el = $("#scenarios"), s = S.scen;
    if (S.scenErr) { el.innerHTML = `<div class="warn">Could not work out the scenarios: ${esc(S.scenErr)} <button type="button" class="link" data-retry>Retry</button></div>`; return; }
    if (!s || !s.rows) { el.innerHTML = '<p class="footnote">Working out scenarios...</p>'; return; }
    const u = s.rows[0] ? s.rows[0].unit : "";
    const mr = s.rows[0] && s.rows[0].marr;
    const isBase = (r) => r.id === "base" || r.id === "realistic";
    const CASE = { optimistic: "Optimistic", realistic: "Realistic", pessimistic: "Pessimistic" };
    el.innerHTML = `<table class="scen-table"><thead><tr><th>Scenario</th><th>Levelised cost</th><th>Break-even price</th><th class="m-hide">Selling price</th><th>Break-even vs market</th><th>NPV at this price, bn</th><th class="m-hide">IRR</th><th class="m-hide">NPV at the market price, bn</th>${mr != null ? `<th class="m-hide">NPV at MARR ${pct(mr, 1)}, decision</th>` : ""}<th><span class="sr">Action</span></th></tr></thead><tbody>
      ${s.rows.map((r) => `<tr class="${isBase(r) ? "base" : ""}" title="${esc(r.src)}"><td>${r.case ? `<b>${CASE[r.case]}</b><br>` : ""}${esc(r.case ? r.label.replace(/^(Optimistic|Pessimistic|Realistic)[:]?\s*/, "") : (SCEN_LABEL[r.id] || r.label))}<small>${isFact() ? "" : esc(VSHORT[r.verdict] != null ? VSHORT[r.verdict] : String(r.verdict || "").replace("_", " "))}</small></td>
        <td>${fmt(r.lcox)}</td><td>${fmt(r.breakeven_price)}</td><td class="m-hide">${r.price == null ? "-" : fmt(r.price)}</td>
        <td class="${r.market_verdict === "competitive" ? "pos" : r.market_verdict === "above_market" ? "neg" : ""}">${r.market_price == null ? "no market price" : `${fmt(r.market_price)}<small>${esc(MV_SHORT[r.market_verdict] || "")}</small>`}</td>
        <td class="${r.npv_usd == null ? "" : r.npv_usd >= 0 ? "pos" : "neg"}">${r.npv_usd == null ? "-" : fmt(r.npv_usd / 1e9, 2)}</td>
        <td class="m-hide">${r.irr == null ? "none" : pct(r.irr, 1)}</td>
        <td class="m-hide ${r.at_market ? (r.at_market.npv_usd >= 0 ? "pos" : "neg") : ""}">${r.at_market ? fmt(r.at_market.npv_usd / 1e9, 2) + `<small>IRR ${r.at_market.irr == null ? "none" : pct(r.at_market.irr, 1)}</small>` : "-"}</td>
        ${mr != null ? `<td class="m-hide ${r.marr_decision === "accept" ? "pos" : r.marr_decision ? "neg" : ""}">${r.npv_marr_usd == null ? "-" : fmt(r.npv_marr_usd / 1e9, 2)}<small>${r.marr_decision ? esc(r.marr_decision) : ""}</small></td>` : ""}
        <td><button type="button" class="btn ghost sm" data-scen="${esc(r.id)}">${isBase(r) ? "Back to base" : "Try this"}</button></td></tr>`).join("")}
    </tbody></table>`;
    $("#scenNote").innerHTML = `Costs and prices in ${sub(u)}; profit in USD billion. Each row is one full model run on the same plant, sold at the realistic case's selling price (${fmt(s.price, 2)}), so NPV and IRR rank the scenarios; the market column re-prices every row at the market reference. Hover over a row to see its sources. "Try this" loads the row's inputs${isFact() ? "" : " and lets the model re-size the plant, so the answer can differ slightly from the row"}.${isNarrow() ? " Selling price and yearly return (IRR) are shown on a wider screen." : ""}`;
  }
  function tryScenario(id) {
    const row = S.scen && S.scen.rows.find((r) => r.id === id); if (!row) return;
    if (id === "base" || id === "realistic") { S.cfg = S.baseCfg ? JSON.parse(S.baseCfg) : defaultCfg(S.cfg.process); }
    else {
      S.cfg.overrides = { ...S.cfg.overrides, ...(row.overrides || {}) };
      const ms = (S.meta.scenarios || []).find((x) => x.id === id);
      if (ms && typeof ms.price === "string") { S.cfg.market_ref = ms.price; renderMarket(); }
    }
    syncInputs(); renderSites(); run(); flashAnswer();
  }
  function drawMC() {
    const el = $("#mc"), m = S.res.uncertainty;
    if (!m) { el.innerHTML = '<p class="footnote">The uncertainty check has not run.</p>'; $("#mcNote").textContent = ""; $("#mcCap").textContent = ""; return; }
    const w = W(el), narrow = w < 560, tp = narrow ? 40 : 26, h = 144 + tp, lp = 10, bp = 36, c = m.histogram.counts, e = m.histogram.edges, b = S.res.band;
    const x0 = Math.min(e[0], b.low != null ? b.low : e[0]), x1 = Math.max(e[e.length - 1], b.high != null ? b.high : e[0]);
    const x = (v) => lp + (w - 2 * lp) * (v - x0) / (x1 - x0), max = Math.max(...c);
    const y = (n) => tp + (h - tp - bp) * (1 - n / max), q = m.lcox;
    const mark = (v, t, cls, up) => `<line x1="${x(v)}" x2="${x(v)}" y1="${tp - (up ? 20 : 6)}" y2="${h - bp}" style="stroke:var(--ink-2)" stroke-dasharray="2 2"/><text x="${x(v)}" y="${tp - (up ? 24 : 10)}" text-anchor="middle" class="${cls}">${t} ${fmt(v)}</text>`;
    el.innerHTML = `<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="Spread of possible costs from random runs">
      ${b.low != null ? `<rect x="${x(b.low)}" y="${h - bp + 4}" width="${x(b.high) - x(b.low)}" height="6" style="fill:var(--band)"/><text x="${x(b.low)}" y="${h - bp + 22}" style="fill:var(--band-ink)">other studies ${fmt(b.low)} to ${fmt(b.high)}</text>` : ""}
      ${c.map((n, i) => `<rect class="bar" x="${x(e[i]) + 0.5}" y="${y(n)}" width="${Math.max(0.5, x(e[i + 1]) - x(e[i]) - 1)}" height="${y(0) - y(n)}" style="fill:var(--c-el)" opacity=".85"/><rect x="${x(e[i])}" y="${tp}" width="${Math.max(1, x(e[i + 1]) - x(e[i]))}" height="${h - bp - tp}" fill="transparent" data-tip="${n} of ${fmt(m.n)} runs landed between ${fmt(e[i])} and ${fmt(e[i + 1])}"/>`).join("")}
      ${mark(q.p10, "P10", "muted")}${mark(q.p50, "P50", "strong", narrow)}${mark(q.p90, "P90", "muted")}
      <line x1="${x(S.res.lcox)}" x2="${x(S.res.lcox)}" y1="${tp}" y2="${h - bp}" style="stroke:var(--warn)" stroke-width="2"/>
    </svg>
    <div class="legend"><span><i style="background:var(--c-el)"></i>${fmt(m.n)} runs</span><span><i style="background:var(--warn)"></i>today's answer ${fmt(S.res.lcox)}</span>${m.p_in_band != null ? `<span>Chance of landing inside the studies' range <b>${pct(m.p_in_band)}</b></span>` : ""}${m.p_npv_positive != null ? `<span>Chance of making a profit <b>${pct(m.p_npv_positive)}</b></span>` : ""}</div>`;
    $("#mcCap").textContent = `In 8 of 10 runs the cost lands between ${fmt(q.p10)} and ${fmt(q.p90)} ${S.res.unit}.`;
    $("#mcCtx").innerHTML = `${sub(S.res.unit)} · ${fmt(m.n)} random runs · seed ${m.seed}`;
    $("#mcNote").textContent = `Inputs varied at random (triangular: low / likely / high): ${m.inputs.map((i) => plabel(i.key)).join(", ")}. The plant design and weather stay fixed. Ranges with no published source (unsourced): ${m.flagged_ranges.map((k) => plabel(k)).join(", ") || "none"}. The same seed gives the same result.`;
  }

  // ------------------------------------------------------------------ economics (engine v0.6 result["economics"], ENGINE.md "Economics block")
  // Each panel hides itself when its block is missing (older engine, economics skipped, or no price for income/metrics).
  const E = () => (S.res && S.res.economics) || null;
  const isObj = (o) => o && typeof o === "object" && !Array.isArray(o);
  const num = (v) => typeof v === "number" && isFinite(v);
  const human = (k) => String(k).replace(/_usd_yr$/, "").replace(/_usd$/, "").replace(/_cf$/, " cash flow").replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
  const usdM = (v) => v == null ? "-" : (Math.abs(v) >= 1e9 ? usdB(v) : (v < 0 ? "-" : "") + "USD " + fmt(Math.abs(v) / 1e6, Math.abs(v) >= 1e8 ? 0 : 1) + " M");
  const M1 = (v) => num(v) ? fmt(v / 1e6, 1) : "-";
  const DEP_LABEL = { straight_line: "Straight line", macrs7: "MACRS 7-year" };
  const TPC_GROUP = { direct: "Direct production costs", fixed: "Fixed charges", overhead: "Plant overhead", general: "General expenses" };
  const TPC_SUB = { direct: "direct_production_usd_yr", fixed: "fixed_charges_usd_yr", overhead: "plant_overhead_usd_yr", general: "general_expenses" };
  function showEcon(id, on) { const el = $(id); if (el) el.hidden = !on; }
  function syncEconToggles() {
    const ec = S.cfg.economics || {};
    $$("#depMode button").forEach((b) => { const on = b.dataset.dep === (ec.depreciation || "straight_line"); b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); });
    $$("#o2Mode button").forEach((b) => { const on = (b.dataset.o2 === "on") === !!ec.o2_credit; b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); });
    const k = "economics.o2_price_usd_per_t", inp = $("#o2Price");
    $("#o2PriceWrap").hidden = !pdef(k);
    if (pdef(k) && document.activeElement !== inp) inp.value = +(+valueOf(k)).toPrecision(6);
  }
  function bindEcon() {
    $("#depMode").addEventListener("click", (e) => { const b = e.target.closest("[data-dep]"); if (!b) return;
      S.cfg.economics = { ...(S.cfg.economics || {}), depreciation: b.dataset.dep }; syncEconToggles(); markReportStale(); run(); });
    $("#o2Mode").addEventListener("click", (e) => { const b = e.target.closest("[data-o2]"); if (!b) return;
      S.cfg.economics = { ...(S.cfg.economics || {}), o2_credit: b.dataset.o2 === "on" }; syncEconToggles(); markReportStale(); run(); });
    $("#o2Price").addEventListener("change", (e) => {
      const k = "economics.o2_price_usd_per_t", raw = e.target.value.trim(), v = +raw;
      if (!pdef(k)) return;
      if (raw === "") { setParam(k, pdef(k).value); run(); return; }
      if (!isFinite(v) || v < 0) { e.target.classList.add("bad"); return; }
      e.target.classList.remove("bad"); setParam(k, v); run();
    });
  }
  function renderEconomics() {
    const e = E();
    ["#tpcPanel", "#fciPanel", "#incomeKpis", "#bePanel", "#cftPanel", "#deprPanel", "#extraKpis"].forEach((id) => showEcon(id, false));
    $("#econNote").hidden = true;
    S._fci = null; S._be = null;
    if (!isObj(e)) return;
    const kpi = (v, l, s, cls, g, term) => `<div class="kpi"><div class="v ${cls || ""}">${v}</div><div class="l">${l}${info(g || "")}</div>${term ? `<div class="term">${term}</div>` : ""}${s ? `<div class="s">${s}</div>` : ""}</div>`;
    const flagged = (src) => /FLAGGED/i.test(String(src || ""));

    // total product cost, grouped the course way with subtotals
    const t = e.total_product_cost;
    if (isObj(t) && Array.isArray(t.items) && t.items.length) {
      showEcon("#tpcPanel", true);
      const groups = ["direct", "fixed", "overhead", "general"];
      const other = t.items.filter((i) => !groups.includes(i.group));
      const rowsFor = (items) => items.map((i) => `<tr title="${esc(i.src ? "Source: " + i.src : "")}"><td>${flagged(i.src) ? '<i class="ph" title="no published source yet"></i> ' : ""}${sub(i.label || human(i.key))}${i.basis ? `<small>${mathy(i.basis)}</small>` : ""}</td><td>${M1(i.usd_yr)}</td></tr>`).join("");
      let body = "";
      groups.forEach((g) => {
        const items = t.items.filter((i) => i.group === g); if (!items.length) return;
        body += `<tr class="grp"><td colspan="2">${TPC_GROUP[g]}</td></tr>${rowsFor(items)}`;
        if (num(t[TPC_SUB[g]])) body += `<tr class="sub"><td>Subtotal, ${TPC_GROUP[g].toLowerCase()}</td><td>${M1(t[TPC_SUB[g]])}</td></tr>`;
        if (g === "overhead" && num(t.manufacturing_cost)) body += `<tr class="total"><td>Manufacturing cost (direct + fixed + overhead)</td><td>${M1(t.manufacturing_cost)}</td></tr>`;
      });
      if (other.length) body += rowsFor(other);
      const pu = isObj(t.per_unit) ? t.per_unit : {};
      $("#tpcTable").innerHTML = `<table class="scen-table dc-table tpc-table"><thead><tr><th>Cost item</th><th>USD M per year</th></tr></thead><tbody>${body}
        ${num(t.total) ? `<tr class="total grand"><td>Total product cost (TPC)${num(pu.total) ? `<small>${fmt(pu.total)} ${sub(S.res.unit)}</small>` : ""}</td><td>${M1(t.total)}</td></tr>` : ""}
        ${num(t.total_excl_depreciation) ? `<tr><td>TPC without depreciation (cash cost)</td><td>${M1(t.total_excl_depreciation)}</td></tr>` : ""}</tbody></table>`;
      $("#tpcCtx").textContent = num(t.total) ? `${usdM(t.total)} a year at full output` : "";
      const lab = t.labour || {}, tc = t.turton_com_d || {};
      $("#tpcNote").innerHTML = [
        num(t.added_over_engine_usd_yr) ? `The engine's own running cost is ${usdM(t.engine_cash_cost_usd_yr)} a year; the textbook items add ${usdM(t.added_over_engine_usd_yr)} (labour, overhead, insurance, taxes, royalties, general expenses). The cost per tonne (levelised cost) does not include them; the break-even price and the selling price in §01 and §03 do.` : "",
        num(lab.operators) ? `Operating labour: ${fmt(lab.operators)} operators (${mathy(lab.equation || "")}).` : "",
        num(tc.value_usd_yr) ? `Cross-check, Turton COM<sub>d</sub>: ${usdM(tc.value_usd_yr)} a year${num(tc.ratio_to_tpc_excl_dep) ? `, ${fmt(tc.ratio_to_tpc_excl_dep, 2)} × the TPC without depreciation` : ""}.` : "",
        t.method ? mathy(t.method) : "", "A dot marks an item with no published source yet."].filter(Boolean).join(" ");
    }

    // FCI breakdown (Peters Table 6-9 split of the engine CAPEX)
    const f = e.fci_breakdown;
    if (isObj(f) && Array.isArray(f.items) && f.items.length) {
      showEcon("#fciPanel", true);
      S._fci = f;
      $("#fciCtx").textContent = `FCI ${usdM(f.fci_usd)}`;
      const ct = f.contingency || {};
      const kv = (l, v, s) => `<div class="kpi"><div class="v">${v}</div><div class="l">${l}</div>${s ? `<div class="s">${s}</div>` : ""}</div>`;
      $("#fciKpis").innerHTML = [
        num(f.isbl_usd) ? kv("Inside the battery limits (ISBL)", usdM(f.isbl_usd), "the process units themselves") : "",
        num(f.osbl_usd) ? kv("Outside the battery limits (OSBL)", usdM(f.osbl_usd), "buildings, yard, services") : "",
        num(ct.usd) ? kv("Contingency (already inside CAPEX)", usdM(ct.usd), `${pct(ct.frac_of_direct, 1)} of direct cost${ct.meets_minimum ? ", meets the 10% minimum" : ", below the 10% minimum"}`) : "",
        num(f.tci_usd) ? kv("Total capital investment (TCI)", usdM(f.tci_usd), num(f.working_capital_usd) ? `FCI + ${usdM(f.working_capital_usd)} working capital` : "") : "",
      ].join("");
      $("#fciNote").innerHTML = [f.basis, f.note].filter(Boolean).map(mathy).concat([ num(f.tci_with_startup_usd) ? `With start-up cost (${f.startup_status === "flagged" ? "no published source yet" : "sourced"}): ${usdM(f.tci_with_startup_usd)}.` : "", f.src ? "Source: " + esc(f.src) : ""]).filter(Boolean).join(" ");
    }

    const inc = e.income, met = e.metrics;
    if (!isObj(inc) && e.note) { $("#econNote").hidden = false; $("#econNote").textContent = e.note; }
    // income statement KPIs
    if (isObj(inc)) {
      const cells = [];
      if (num(inc.total_revenue)) cells.push(kpi(usdM(inc.total_revenue), "Money in per year", num(inc.by_product_credit_usd_yr) && inc.by_product_credit_usd_yr > 0 ? `includes ${usdM(inc.by_product_credit_usd_yr)} oxygen credit` : "sales at full output", "", "tr", "Total revenue (TR)"));
      if (num(inc.total_product_cost)) cells.push(kpi(usdM(inc.total_product_cost), "All yearly costs, textbook layout", "includes depreciation", "", "tpc", "Total product cost (TPC)"));
      if (num(inc.gross_profit)) cells.push(kpi(usdM(inc.gross_profit), "Profit before tax per year", "TR minus TPC", inc.gross_profit >= 0 ? "pos" : "neg", "gross_profit", "Gross profit"));
      if (num(inc.net_profit)) cells.push(kpi(usdM(inc.net_profit), "Profit after tax per year", num(inc.tax) ? `tax ${usdM(inc.tax)}` : "", inc.net_profit >= 0 ? "pos" : "neg", "net_profit", "Net profit"));
      if (cells.length) { showEcon("#incomeKpis", true); $("#incomeKpis").innerHTML = cells.join(""); }
      if (Array.isArray(inc.cash_flow_table) && inc.cash_flow_table.length) { showEcon("#cftPanel", true); renderCFT(inc); }
    }
    // break-even chart
    if (isObj(e.breakeven_chart) && Array.isArray(e.breakeven_chart.series) && e.breakeven_chart.series.length) { S._be = e.breakeven_chart; showEcon("#bePanel", true); }
    // depreciation comparison
    if (isObj(met) && isObj(met.depreciation) && isObj(met.depreciation.methods)) { showEcon("#deprPanel", true); renderDepr(met.depreciation); }
    // PVR, EAW, EAC, O2 credit
    const extra = [];
    if (isObj(met)) {
      if (num(met.pvr)) extra.push(kpi(fmt(met.pvr, 2), "Money in ÷ money out, in today's money", met.pvr >= 1 ? "above 1: pays for itself with interest" : "below 1: does not cover its cost with interest", met.pvr >= 1 ? "pos" : "neg", "pvr", "Present value ratio (PVR)"));
      if (num(met.eaw_usd_yr)) extra.push(kpi(usdM(met.eaw_usd_yr), "NPV as an even yearly amount", `over ${fmt(met.horizon_yr)} years`, met.eaw_usd_yr >= 0 ? "pos" : "neg", "eaw", "Equivalent annual worth (EAW)"));
      if (num(met.eac_usd_yr)) extra.push(kpi(usdM(met.eac_usd_yr), "All money out as an even yearly amount", "", "", "", "Equivalent annual cost (EAC)"));
    }
    const o2 = e.o2_credit;
    if (isObj(o2)) {
      extra.push(kpi(o2.enabled ? usdM(o2.credit_usd_yr) + "/yr" : "off", "Oxygen sold as a by-product",
        `${fmt(o2.o2_t_yr / 1e3)} kt O₂ a year at ${fmt(o2.price_usd_per_t)} USD/t${o2.price_status === "flagged" ? " (no sourced price yet)" : ""}`, "", "o2_credit", "O₂ by-product credit"));
      $("#o2Hint").textContent = o2.enabled && !(o2.credit_usd_yr > 0) ? "The credit is on but worth 0: there is no sourced oxygen price yet. Type one to test it." : (o2.note ? "Oxygen (O₂) is vented in the base case: no compression, storage or buyer is costed. To test selling it, choose \"Yes, count it\" and type an oxygen price; the credit adds revenue only." : "");
    }
    if (extra.length) { showEcon("#extraKpis", true); $("#extraKpis").innerHTML = extra.join(""); }
  }
  function renderCFT(inc) {
    const rows = inc.cash_flow_table;
    const order = ["year", "phase", "capex", "wc", "salvage", "revenue", "tpc_cash", "depreciation", "taxable_income", "tax", "net_profit", "cash_flow", "cumulative_cf", "discounted_cf", "cumulative_discounted_cf"]
      .filter((k) => k in rows[0]).concat(Object.keys(rows[0]).filter((k) => !["year", "phase", "capex", "wc", "salvage", "revenue", "tpc_cash", "depreciation", "taxable_income", "tax", "net_profit", "cash_flow", "cumulative_cf", "discounted_cf", "cumulative_discounted_cf"].includes(k) && typeof rows[0][k] !== "object"));
    const H = { year: "Year", phase: "Phase", capex: "Build cost", wc: "Working capital", salvage: "Salvage", revenue: "Revenue", tpc_cash: "Cash cost",
      depreciation: "Depreciation", taxable_income: "Taxable income", tax: "Tax", net_profit: "Net profit", cash_flow: "Cash flow",
      cumulative_cf: "Running total", discounted_cf: "Today's money", cumulative_discounted_cf: "Running, today's money" };
    const cell = (k, v) => v == null ? "-" : k === "year" ? String(v) : typeof v !== "number" ? esc(v) : (Math.abs(v) < 5e4 ? (v === 0 ? "0" : fmt(v / 1e6, 2)) : fmt(v / 1e6, 1));
    $("#cftTable").innerHTML = `<table class="scen-table dc-table"><thead><tr>${order.map((k) => `<th>${esc(H[k] || human(k))}</th>`).join("")}</tr></thead><tbody>
      ${rows.map((r) => `<tr>${order.map((k) => { const v = r[k], neg = typeof v === "number" && v < 0 && /flow|profit|cumulative|income/.test(k);
        return `<td class="${neg ? "neg" : ""}">${cell(k, v)}</td>`; }).join("")}</tr>`).join("")}</tbody></table>`;
    $("#cftCtx").textContent = `${rows.length} years · USD million · ${DEP_LABEL[(E() || {}).depreciation_method] || ""} depreciation`;
    $("#cftNote").textContent = `${inc.cash_flow_table_basis || ""} Build cost and working capital are money going out (shown as positive amounts in their own columns; the cash flow column carries the sign).${inc.npv_matches_profitability ? " The discounted running total ends at the same NPV as the profit panel." : ""}`;
  }
  function renderDepr(dep) {
    const m = dep.methods, sel = dep.selected;
    const card = (id) => { const x = m[id]; if (!isObj(x)) return "";
      return `<div class="kpi${id === sel ? " cur" : ""}"><div class="v ${x.npv_usd >= 0 ? "pos" : "neg"}">${usdB(x.npv_usd)}</div><div class="l">NPV with ${DEP_LABEL[id] || id}${id === sel ? " (in use)" : ""}</div>
        <div class="s">IRR ${x.irr == null ? "none" : pct(x.irr, 1)} · PVR ${num(x.pvr) ? fmt(x.pvr, 2) : "-"}${num(x.npv_marr_usd) ? ` · NPV at MARR ${usdB(x.npv_marr_usd)}` : ""}</div></div>`; };
    const ids = Object.keys(m);
    const n = Math.max(...ids.map((id) => (m[id].schedule || []).length));
    const sched = n ? `<div class="scen-wrap" style="margin-top:14px"><table class="scen-table dc-table"><thead><tr><th>Tax year</th>${ids.map((id) => `<th>${esc(DEP_LABEL[id] || id)}</th>`).join("")}</tr></thead><tbody>
      ${Array.from({ length: n }, (_, i) => `<tr><td>${i + 1}</td>${ids.map((id) => `<td>${(m[id].schedule || [])[i] == null ? "-" : pct(m[id].schedule[i], 2)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>` : "";
    $("#deprBody").innerHTML = `<div class="kpis kpis-top">${ids.map(card).join("")}</div>${sched}`;
    $("#deprCtx").textContent = "share of the plant cost written off each tax year";
    $("#deprNote").innerHTML = mathy(["The break-even and selling price always use straight-line depreciation; this switch changes only this comparison and the year-by-year table.", dep.note, dep.straight_line_src ? "Straight line: " + dep.straight_line_src : "", dep.macrs7_src ? "MACRS: " + dep.macrs7_src : ""].filter(Boolean).join(" "));
  }
  function drawFCI() {
    const el = $("#fciChart"), f = S._fci; if (!f || !el || $("#fciPanel").hidden) return;
    const rows = f.items.filter((i) => num(i.usd) && i.usd > 0).sort((a, b) => b.usd - a.usd);
    const w = W(el), lw = w < 420 ? 140 : 230, vw = 104, rh = 26, h = rows.length * rh + 4, max = rows[0].usd;
    const cScope = { ISBL: "var(--c-el)", OSBL: "var(--c-wind)", indirect: "var(--c-pv)" };
    const short = (s) => s.length > (w < 420 ? 20 : 34) ? s.slice(0, w < 420 ? 19 : 33) + "…" : s;
    el.innerHTML = `<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="What the fixed capital investment buys">
      ${rows.map((r, i) => { const y = i * rh, c = cScope[r.scope] || "var(--c-buf)";
        const tip = `${r.item}: ${usdM(r.usd)}, ${pct(r.frac_of_fci, 1)} of FCI · ${r.pct_of_delivered_equipment}% of delivered equipment · ${r.scope}`;
        return `<g data-tip="${esc(tip)}"><rect x="0" y="${y}" width="${w}" height="${rh}" fill="transparent"/>
        <text x="0" y="${y + 17}" class="lbl">${esc(short(r.item))}</text>
        <rect x="${lw}" y="${y + 7}" width="${w - lw - vw}" height="12" rx="1.5" style="fill:var(--rule-2)"/>
        <rect class="bar" x="${lw}" y="${y + 7}" width="${Math.max(1, r.usd / max * (w - lw - vw))}" height="12" rx="1.5" style="fill:${c}"/>
        <text x="${w}" y="${y + 17}" text-anchor="end"><tspan class="strong">${fmt(r.usd / 1e6)}</tspan><tspan class="muted"> M · ${pct(r.frac_of_fci)}</tspan></text></g>`; }).join("")}
    </svg>
    <div class="legend"><span><i style="background:var(--c-el)"></i>inside battery limits (ISBL)</span><span><i style="background:var(--c-wind)"></i>outside (OSBL)</span><span><i style="background:var(--c-pv)"></i>indirect costs</span><span>USD million</span></div>`;
  }
  function drawBE() {
    const el = $("#beChart"), be = S._be; if (!el || !be || $("#bePanel").hidden) return;
    const s = be.series, w = W(el), h = 260, lp = 50, bp = 40, tp = 18, rp = 10;
    const xs = s.map((p) => p.output_t_yr), xmax = Math.max(...xs) || 1;
    const ys = s.flatMap((p) => [p.tr_usd_yr, p.tc_usd_yr]).concat(num(be.fixed_charges_usd_yr) ? [be.fixed_charges_usd_yr] : []);
    const ymax = Math.max(...ys) * 1.06 || 1;
    const X = (v) => lp + (w - lp - rp) * v / xmax, Y = (v) => tp + (h - tp - bp) * (1 - v / ymax);
    const path = (k) => s.map((p, i) => (i ? "L" : "M") + X(p.output_t_yr).toFixed(1) + "," + Y(p[k]).toFixed(1)).join("");
    const yt = niceTicks(0, ymax / 1e6, 4), xt = niceTicks(0, xmax / 1e3, w < 480 ? 3 : 5);
    const q = be.breakeven_output_t_yr, inRange = num(q) && q <= xmax;
    const cap = be.capacity_t_yr;
    el.innerHTML = `<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="Break-even chart: total revenue and total cost against output">
      ${yt.map((t) => `<line x1="${lp}" x2="${w - rp}" y1="${Y(t * 1e6)}" y2="${Y(t * 1e6)}" class="grid"/><text x="${lp - 8}" y="${Y(t * 1e6) + 4}" text-anchor="end" class="muted">${fmt(t)}</text>`).join("")}
      ${xt.map((t) => `<text x="${X(t * 1e3)}" y="${h - bp + 16}" text-anchor="middle" class="muted">${fmt(t)}</text>`).join("")}
      <line x1="${lp}" x2="${w - rp}" y1="${Y(0)}" y2="${Y(0)}" class="axis"/>
      ${num(be.fixed_charges_usd_yr) ? `<line x1="${lp}" x2="${w - rp}" y1="${Y(be.fixed_charges_usd_yr)}" y2="${Y(be.fixed_charges_usd_yr)}" style="stroke:var(--ink-3)" stroke-dasharray="4 3"/>` : ""}
      <path d="${path("tc_usd_yr")}" fill="none" style="stroke:var(--bad);stroke-width:2.2"/>
      <path d="${path("tr_usd_yr")}" fill="none" style="stroke:var(--ok);stroke-width:2.2"/>
      ${num(cap) ? `<line x1="${X(cap)}" x2="${X(cap)}" y1="${tp}" y2="${h - bp}" class="base"/><text x="${X(cap) - 4}" y="${tp + 10}" text-anchor="end" class="muted">design output</text>` : ""}
      ${inRange ? `<line x1="${X(q)}" x2="${X(q)}" y1="${tp}" y2="${h - bp}" style="stroke:var(--warn)" stroke-dasharray="3 3"/><circle cx="${X(q)}" cy="${Y(be.fixed_charges_usd_yr + be.variable_cost_usd_per_t * q)}" r="5" style="fill:var(--warn);stroke:var(--sheet)" stroke-width="2"/>
        <text x="${X(q) + (X(q) > w - 180 ? -6 : 6)}" y="${tp + 26}" text-anchor="${X(q) > w - 180 ? "end" : "start"}" style="fill:var(--warn);font-weight:600">break-even ${tpy(q)}/yr</text>` : ""}
      <text x="${lp}" y="${h - 4}" class="muted">output, thousand t per year</text>
      <text x="${lp}" y="${tp - 6}" class="muted">USD M per year</text>
      ${s.map((p) => `<g class="yr" data-tip="${tpy(p.output_t_yr)}/yr: revenue ${fmt(p.tr_usd_yr / 1e6)} M · total cost ${fmt(p.tc_usd_yr / 1e6)} M USD a year"><rect x="${X(p.output_t_yr) - (w - lp) / s.length / 2}" y="${tp}" width="${(w - lp) / s.length}" height="${h - tp - bp}" fill="transparent"/><line class="xh" x1="${X(p.output_t_yr)}" x2="${X(p.output_t_yr)}" y1="${tp}" y2="${h - bp}"/></g>`).join("")}
    </svg>
    <div class="legend"><span><i style="background:var(--ok)"></i>total revenue (TR)</span><span><i style="background:var(--bad)"></i>total cost (TC)</span><span><i style="background:var(--ink-3)"></i>fixed charges</span></div>`;
    $("#beCtx").textContent = num(be.revenue_usd_per_t) ? `selling at ${fmt(be.revenue_usd_per_t)} USD per tonne` : "";
    $("#beNote").innerHTML = mathy((inRange ? `The plant must run at ${pct(be.breakeven_operating_rate)} of its design output to cover its costs. ` : num(q) ? `Break-even needs ${tpy(q)} a year, ${pct(be.breakeven_operating_rate)} of design output: more than the plant can make, so it loses money at every output. ` : "") + (be.basis || ""));
  }

  // ------------------------------------------------------------------ plant-design project checks
  let dcTimer = null;
  function runDC() { clearTimeout(dcTimer); if (!hasCap("design_checks")) { S.dc = null; return; } dcTimer = setTimeout(runDCNow, 150); }
  async function runDCNow() {
    const my = ++S.dcSeq;
    try {
      const dc = await api("api/design-checks", { config: JSON.parse(cfgKey()), inputs: S.dcIn, site_matrix: S.smIn });
      if (my !== S.dcSeq) return;
      S.dc = dc; renderDC();
    } catch (err) {
      if (my !== S.dcSeq) return;
      $("#cfWarns").innerHTML = `<div class="warn">${esc(err.message)}</div>`;
    }
  }
  const setIn = (el, v) => { if (document.activeElement !== el) el.value = v == null || v === "" ? "" : +(+v).toPrecision(6); };
  function readDC(el) {
    const k = el.dataset.k, sc = +(el.dataset.scale || 1), raw = el.value.trim();
    if (raw === "") { delete S.dcIn[k]; return true; }
    const v = +raw; if (!isFinite(v)) return false;
    S.dcIn[k] = v * sc; return true;
  }
  function renderDC() {
    const d = S.dc; if (!d) return;
    const c = d.capacity, x = d.capex_scaling, b = d.balance, u = S.res ? S.res.unit : "USD/t NH3";
    const yrsDC = (v) => v == null ? "never" : fmt(v, 1) + " yr";
    const kpi = (v, l, s) => `<div class="kpi"><div class="v">${v}</div><div class="l">${l}</div>${s ? `<div class="s">${s}</div>` : ""}</div>`;
    $("#capKpis").innerHTML = [
      kpi(tpy(c.target_t_yr) + "/yr", "Our chosen size" + info("load_factor"), `${fmt(c.nameplate_tpd)} t per day × 365 days × ${fmt(c.load_factor, 2)} uptime (load factor)`),
      kpi(tpy(c.engine_output_t_yr) + "/yr", "What the model's plant makes", c.engine_vs_target_pct == null ? "" : `${fmt(c.engine_vs_target_pct, 1)}% different from our choice`),
      kpi(fmt(c.engine_loop_nameplate_tpd) + " t/d", "Ammonia unit maximum (nameplate)" + info("nameplate"), `busy ${c.engine_loop_cf == null ? "-" : pct(c.engine_loop_cf)} of the year`),
      kpi(fmt(c.electrolyser_mw_at_nameplate) + " MW", "Electrolysers if power were steady", `the model builds ${fmt(c.engine_electrolyser_mw)} MW because sun and wind come and go`),
    ].join("");
    $("#capRefs").innerHTML = `<table class="scen-table"><thead><tr><th>Real project (reference plant)</th><th>tonnes NH₃ per year</th><th>size compared with ours (×)</th></tr></thead><tbody>
      ${c.references.map((r) => `<tr title="${esc(r.src)}"><td>${esc(r.label)}<small>${r.derived ? "converted from its hydrogen output" : ""}</small></td><td>${fmt(r.t_yr)}</td><td>${fmt(r.ratio_to_target, 2)}</td></tr>`).join("")}
    </tbody></table>`;
    $("#capNote").innerHTML = mathy(`${c.note} Why this size: ${c.src.nameplate_tpd || ""}. Uptime source: ${c.src.load_factor || ""}`);
    const fin = (k, v) => ({ ref_cost_usd: v.reference.cost_usd, ref_capacity: v.reference.capacity, exponent: v.exponent,
      cepci_ref: v.cepci_ref, cepci_new: v.cepci_new, fixed_opex_frac: v.fixed_opex_frac }[k]);
    if (x.ok) {
      $$("#cfForm input").forEach((el) => setIn(el, fin(el.dataset.k, x) == null ? "" : fin(el.dataset.k, x) / +(el.dataset.scale || 1)));
      $("#cfFormula").innerHTML = `<span class="eq">C<sub>n</sub> = C<sub>0</sub> &times; f<sub>e</sub> &times; ${frac("Q<sub>1</sub>", "Q<sub>0</sub>", true)}<sup>x</sup></span><span class="eq">= ${usdM(x.reference.cost_usd)} &times; ${fmt(x.fe, 3)} &times; ${frac(fmt(x.new_capacity, 1), fmt(x.reference.capacity), true)}<sup>${fmt(x.exponent, 2)}</sup> = <b>${usdM(x.capex_usd)}</b></span><span class="eq-note">size ratio ${frac("Q<sub>1</sub>", "Q<sub>0</sub>")} = ${fmt(x.capacity_ratio, 3)}</span>`;
      const e = x.engine, s = x.scaled, gap = x.capex_gap_pct;
      const row = (l, a, b2, cls) => `<tr><td>${l}</td><td>${a}</td><td class="${cls || ""}">${b2}</td></tr>`;
      const sign = (v) => v == null ? "" : v >= 0 ? "pos" : "neg";
      $("#cfTable").innerHTML = `<table class="scen-table dc-table"><thead><tr><th></th><th>Model (part by part)</th><th>Scaled from a known plant</th></tr></thead><tbody>
        ${row("Build cost (CAPEX)", usdM(e.capex_usd), usdM(s.capex_usd) + (gap == null ? "" : `<small>${fmt(gap)}% different from the model</small>`))}
        ${row("Fixed running cost per year", usdM(e.fixed_opex_usd_yr), usdM(s.fixed_opex_usd_yr) + `<small>${fmt(x.fixed_opex_frac * 100, 1)}% of CAPEX</small>`)}
        ${row("Running cost that varies with output, per year", usdM(e.variable_opex_usd_yr), usdM(s.variable_opex_usd_yr) + "<small>water + grid, taken from the model</small>")}
        ${row(`Cost per tonne, ${sub(u)}`, fmt(e.lcox), fmt(s.lcox))}
        ${x.price != null ? row("NPV", `<span class="${sign(e.npv_usd)}">${usdM(e.npv_usd)}</span>`, usdM(s.npv_usd), sign(s.npv_usd)) : ""}
        ${x.price != null ? row("IRR", e.irr == null ? "none" : pct(e.irr, 1), s.irr == null ? "none" : pct(s.irr, 1)) : ""}
        ${x.price != null ? row("Years to pay back (from start-up)", yrsDC(e.payback_yr), yrsDC(s.payback_yr)) : ""}
        ${row(`Lowest break-even price, ${sub(u)}`, fmt(e.breakeven_price), fmt(s.breakeven_price))}
      </tbody></table>`;
      $("#cfWarns").innerHTML = x.warnings.map((w) => `<div class="warn">${esc(w)}</div>`).join("");
      $("#cfNote").innerHTML = mathy(`Known plant: ${x.reference.label}. ${x.reference.src} Our size is based on: ${x.new_capacity_basis}. Exponent source: ${x.exponent_src} Fixed running cost source: ${x.fixed_opex_src} Price index (CEPCI) source: ${x.cepci_src} ${x.note}${x.price != null ? ` Profit worked out at ${fmt(x.price)} ${u}.` : ""}`);
    } else {
      $("#cfTable").innerHTML = ""; $("#cfWarns").innerHTML = `<div class="warn">${esc(x.note || "not available for this product")}</div>`;
    }
    setIn($("#balForm input"), b.basis_tpd);
    $("#balCtx").innerHTML = `at ${fmt(b.basis_tpd)} t NH₃ per day = ${fmt(b.basis_nh3_kg_h)} kg per hour`;
    const sim = S.dcIn.sim || {};
    $("#balTable").innerHTML = `<table class="scen-table dc-table"><thead><tr><th>Stream</th><th>By hand (hand calc)</th><th title="Type the matching number from your simulation (e.g. HYSYS)">Your simulation</th><th>Difference %</th></tr></thead><tbody>
      ${b.rows.map((r) => `<tr><td>${sub(r.item)}<small>${esc(r.unit)}</small></td><td>${fmt(r.calc, r.calc < 100 ? 2 : 0)}</td>
        <td><input class="num sm" data-sim="${r.id}" type="number" step="any" min="0" placeholder="type a value" aria-label="Simulation value: ${esc(r.item)}" value="${sim[r.id] != null ? sim[r.id] : ""}"></td>
        <td>${r.pct_diff == null ? "-" : fmt(r.pct_diff, 2) + "%"}</td></tr>`).join("")}
    </tbody></table>`;
    const big = b.largest_diff;
    $("#balNote").textContent = `Mass in vs mass out matches to ${fmt(b.closure_pct, 3)}% (mass closure). Energy efficiency (power in vs fuel value out, LHV) ${b.efficiency_lhv == null ? "-" : pct(b.efficiency_lhv, 1)}.${big ? ` Biggest gap: ${big.item}, ${fmt(big.pct_diff, 2)}%. Check this before using the number later.` : ""} ${b.note} ${b.method}`;
    const subw = (s) => esc(s).replace(/\bH2\b/g, "H₂").replace(/\bNH3\b/g, "NH₃");
    const tagc = (st) => st === "modelled" ? "ok" : st === "screened" || st === "partial" ? "lower" : "";
    const tagt = { modelled: "Fully modelled", screened: "Quick check", partial: "Partly covered", "report only": "Write it up in the report" };
    $("#consTable").innerHTML = `<table class="scen-table dc-table"><thead><tr><th>Type</th><th>Design limit (constraint)</th><th>What the tool does with it</th><th>Covered?</th></tr></thead><tbody>
      ${d.constraints.rows.map((r) => `<tr><td>${esc(r.type)}</td><td>${subw(r.constraint)}${r.values.length ? `<small>${r.values.map((v) => `${esc(plabel(v.key))} ${fmt(v.v, v.v < 1 ? 2 : 0)}${v.unit && v.unit !== "-" ? " " + esc(v.unit) : ""}`).join(" · ")}</small>` : ""}</td><td>${subw(r.tool)}</td><td><span class="tag ${tagc(r.status)}" title="${esc(r.status)}">${esc(tagt[r.status] || r.status)}</span></td></tr>`).join("")}
    </tbody></table>`;
    const n = (st) => d.constraints.rows.filter((r) => r.status === st).length;
    $("#consCtx").textContent = `${n("modelled")} fully modelled · ${n("screened") + n("partial")} partly · ${n("report only")} report only`;
    $("#consNote").textContent = `Grouping based on: ${d.constraints.src}.`;
  }
  function bindDC() {
    ["#cfForm", "#balForm"].forEach((id) => $(id).addEventListener("change", (e) => { if (e.target.dataset.k && readDC(e.target)) runDC(); }));
    $("#balTable").addEventListener("change", (e) => {
      const k = e.target.dataset.sim; if (!k) return;
      const raw = e.target.value.trim(), sim = { ...(S.dcIn.sim || {}) };
      if (raw === "") delete sim[k]; else { const v = +raw; if (!isFinite(v) || v <= 0) return; sim[k] = v; }
      if (Object.keys(sim).length) S.dcIn.sim = sim; else delete S.dcIn.sim;
      runDC();
    });
    $("#exportMd").addEventListener("click", () => {
      if (!S.dc) { $("#exportMd").title = isNH3() ? "Still working out the checks, try again in a moment." : "The report map is built for the ammonia plant."; return; }
      const blob = new Blob([S.dc.report_markdown], { type: "text/markdown" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = `report-map-${(S.cfg.site || "site").split(" ")[0].toLowerCase()}.md`;
      document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    });
  }
  function bindMarr() {
    $("#marrForm").addEventListener("submit", (e) => e.preventDefault());
    $("#marrIn").addEventListener("change", (e) => {
      const raw = e.target.value.trim(), v = +raw;
      if (!pdef("finance.marr")) return;
      if (raw === "") { setParam("finance.marr", pdef("finance.marr").value); run(); return; }
      if (!isFinite(v) || v < 0 || v > 60) { e.target.classList.add("bad"); return; }
      e.target.classList.remove("bad");
      setParam("finance.marr", v / 100); run();
    });
  }

  // ------------------------------------------------------------------ site factor matrix (scores/weights editable; totals from the API)
  let smTimer = null;
  function runSM() { clearTimeout(smTimer); smTimer = setTimeout(runSMNow, 120); }
  async function runSMNow() {
    const my = ++S.smSeq;
    try {
      const sm = await api("api/site-matrix", { config: JSON.parse(cfgKey()), site_matrix: S.smIn });
      if (my !== S.smSeq) return;
      S.sm = sm; S.smErr = null;
    } catch (err) { if (my !== S.smSeq) return; S.smErr = err.message; }
    renderSM();
  }
  function renderSM() {
    const el = $("#smTable"), m = S.sm;
    if (S.smErr) { el.innerHTML = `<div class="warn">Could not build the site matrix: ${esc(S.smErr)}</div>`; return; }
    if (!m) { el.innerHTML = '<p class="footnote">Scoring sites...</p>'; return; }
    const factById = Object.fromEntries(m.facts.map((f) => [f.id, f]));
    const ns = Array.isArray(m.not_scored) ? m.not_scored : [];
    const nsHead = ns.map((s) => `<th class="ns" title="No site-factor scores on file yet">${esc(siteShort(s))}</th>`).join("");
    const nsCell = (txt) => ns.map(() => `<td class="ns">${txt}</td>`).join("");
    const head = `<tr><th>Factor</th><th title="Weight: how much this factor counts (0 = ignore)">Weight</th>${m.rows.map((r) => `<th>${esc(siteShort(r.site))}</th>`).join("")}${nsHead}</tr>`;
    const body = m.factors.map((f, i) => `<tr><td>${esc(f.label)}</td>
      <td><input class="num sm sm-w" data-w="${esc(f.id)}" type="number" min="0" max="10" step="0.5" value="${f.weight}" aria-label="Weight: ${esc(f.label)}"></td>
      ${m.rows.map((r) => { const c = r.cells[i];
        const tip = [c.why, ...c.facts.map((id) => factById[id] ? `${factById[id].fact} (${factById[id].src}${factById[id].verified ? "" : ", UNVERIFIED"})` : id)].filter(Boolean).join(" | ");
        return c.status === "computed"
          ? `<td title="${esc(tip)}"><span>${fmt(c.score, 1)}</span><small>${esc(c.why)}</small></td>`
          : `<td title="${esc(tip || "no fact on file")}"><input class="num sm sm-s${c.user ? " changed" : ""}" data-site="${esc(r.site)}" data-f="${esc(c.factor)}" type="number" min="1" max="5" step="0.5" value="${c.score}" aria-label="Score: ${esc(siteShort(r.site))}, ${esc(f.label)}">${c.status === "flagged" ? '<i class="sm-flag" title="no verified source for this score">&bull;</i>' : ""}</td>`; }).join("")}${nsCell(i === 0 ? "not scored yet" : "")}</tr>`).join("");
    const best = m.ranking[0];
    const foot = `<tr class="base"><td><b>Weighted total</b></td><td></td>${m.rows.map((r) => `<td class="${r.site === best ? "pos" : ""}"><b>${fmt(r.weighted_total, 2)}</b></td>`).join("")}${nsCell("-")}</tr>
      <tr><td>Rank (cost-only rank)</td><td></td>${m.rows.map((r) => `<td><b>${r.rank}</b>${r.lcoa_rank && !(S.cmp && S.cmp.site_independent) ? `<small>cost rank ${r.lcoa_rank}</small>` : ""}</td>`).join("")}${nsCell("-")}</tr>`;
    el.innerHTML = `<table class="scen-table dc-table sm-table"><thead>${head}</thead><tbody>${body}${foot}</tbody></table>`;
    $("#smRank").textContent = `Best overall: ${m.ranking.map(siteShort).join(" > ")}.${ns.length ? ` ${ns.map(siteShort).join(" and ")} ${ns.length > 1 ? "are" : "is"} not scored yet (no site facts on file), so ${ns.length > 1 ? "they are" : "it is"} left out of the ranking.` : ""}`;
    $("#smCtx").textContent = `${m.factors.length} factors · scores 1 to 5 · ${m.flagged_cells.length} scores without a verified fact`;
    $("#smFacts").innerHTML = m.facts.map((f) => `<li><b>${esc(f.site === "all" ? "All sites" : siteShort(f.site))} · ${esc(f.factor)}</b> ${esc(f.fact)} <span class="muted">${f.url ? `<a href="${esc(f.url)}" target="_blank" rel="noopener">${esc(f.src)}</a>` : esc(f.src)}, ${esc(f.year || "n.d.")}${f.verified ? "" : " · UNVERIFIED (search snippet only)"}</span></li>`).join("");
    $("#smNote").textContent = `How it adds up: ${m.method} Scores and weights are judgements made from the facts, not published numbers; the cost row comes from the site comparison above. Weights: ${m.weights_src}${m.researched ? " Facts researched " + m.researched + "." : ""}`;
  }
  function bindSM() {
    $("#smTable").addEventListener("change", (e) => {
      const t = e.target, raw = t.value.trim(), v = +raw;
      if (t.dataset.w) {
        if (raw === "" || !isFinite(v) || v < 0 || v > 10) { t.classList.add("bad"); return; }
        S.smIn.weights[t.dataset.w] = v;
      } else if (t.dataset.f) {
        if (raw === "" || !isFinite(v) || v < 1 || v > 5) { t.classList.add("bad"); return; }
        (S.smIn.scores[t.dataset.site] = S.smIn.scores[t.dataset.site] || {})[t.dataset.f] = v;
      } else return;
      t.classList.remove("bad"); runSM(); runDC();
    });
    $("#smReset").addEventListener("click", () => { S.smIn = { weights: {}, scores: {} }; runSM(); runDC(); });
  }

  // ------------------------------------------------------------------ simulation upload -> balance values (parsed and mapped by the API)
  function fileB64(file) {
    return new Promise((res, rej) => { const r = new FileReader(); r.onload = () => res(String(r.result).split(",")[1] || ""); r.onerror = () => rej(new Error("could not read the file")); r.readAsDataURL(file); });
  }
  async function simParse(mapping) {
    const st = $("#simStatus");
    st.textContent = "Reading " + S.simFile.name + "...";
    try {
      const out = await api("api/sim-import", { filename: S.simFile.name, content_b64: S.simFile.b64, mapping: mapping || undefined });
      S.simImp = out;
      const sim = {};
      out.mapping.forEach((m) => { if (m.value != null && m.value > 0) sim[m.key] = +m.value.toPrecision(6); });
      if (Object.keys(sim).length) S.dcIn.sim = sim; else delete S.dcIn.sim;
      st.textContent = `${S.simFile.name}: ${out.format === "template" ? "template" : "workbook"}, ${out.items.length} values found, ${Object.keys(sim).length} of 6 filled in below. Check the mapping.`;
      renderSim(); runDC();
    } catch (err) { st.textContent = "Could not read the file: " + err.message; $("#simMap").innerHTML = ""; }
  }
  function renderSim() {
    const out = S.simImp, el = $("#simMap");
    if (!out) { el.innerHTML = ""; return; }
    const tag = { auto: ["ok", "matched"], user: ["ok", "set by you"], check: ["lower", "check"], missing: ["", "not found"] };
    el.innerHTML = `<table class="scen-table dc-table sim-table"><thead><tr><th>Value</th><th>Streams used (from the file; select to change)</th><th>Total</th><th>Status</th></tr></thead><tbody>
      ${out.mapping.map((m) => { const pool = out.items.filter((i) => i.kind === m.kind);
        return `<tr><td>${sub(m.label)}<small>${esc(m.unit)}</small></td>
        <td><select multiple class="select sim-sel" data-key="${esc(m.key)}" size="${Math.min(4, Math.max(2, pool.length))}" aria-label="Streams for ${esc(m.label)}">
          ${pool.map((i) => `<option value="${esc(i.id)}"${m.items.includes(i.id) ? " selected" : ""}>${esc(i.stream)} · ${fmt(i.raw, Math.abs(i.raw) < 100 ? 2 : 0)} ${esc(i.unit)}${i.assumed_unit ? " (unit assumed)" : ""}${i.sheet && i.sheet !== "csv" && i.sheet !== "template" ? " · " + esc(i.sheet) : ""}</option>`).join("")}
        </select>${m.note ? `<small>${esc(m.note)}</small>` : ""}</td>
        <td>${m.value == null ? "-" : fmt(m.value, m.value < 100 ? 2 : 0)}</td>
        <td><span class="tag ${(tag[m.status] || ["", m.status])[0]}">${esc((tag[m.status] || ["", m.status])[1])}</span></td></tr>`; }).join("")}
    </tbody></table>${out.warnings.length ? out.warnings.map((w) => `<div class="warn">${esc(w)}</div>`).join("") : ""}<p class="footnote">${esc(out.method)} Hold Ctrl (Cmd on a Mac) to pick several streams.</p>`;
  }
  function bindSim() {
    $("#simFile").addEventListener("change", async (e) => {
      const f = e.target.files && e.target.files[0]; if (!f) return;
      if (f.size > 5 * 1024 * 1024) { $("#simStatus").textContent = "File too large (max 5 MB)."; return; }
      try { S.simFile = { name: f.name, b64: await fileB64(f) }; } catch (err) { $("#simStatus").textContent = err.message; return; }
      e.target.value = "";
      S.simMapping = null;
      simParse(null);
    });
    $("#simMap").addEventListener("change", (e) => {
      const sel = e.target.closest(".sim-sel"); if (!sel || !S.simFile) return;
      S.simMapping = { ...(S.simMapping || {}), [sel.dataset.key]: Array.from(sel.selectedOptions).map((o) => o.value) };
      simParse(S.simMapping);
    });
  }

  function renderEnv() {
    const e = S.res.environment;
    if (!e) return;
    const kpi = (v, l) => `<div class="kpi"><div class="v">${v}</div><div class="l">${l}</div></div>`;
    if (S.res.engine === "factored") {
      $("#envKpis").innerHTML = "";
      $("#hseList").innerHTML = `<li><span class="tag">Note</span><div><b>Not modelled for this product</b>${esc(e.note || "")}</div></li>`;
      return;
    }
    $("#envKpis").innerHTML = [
      kpi(fmt(e.water_m3_yr / 1e6, 2) + " Mm³", "Clean water used per year"),
      kpi(fmt(e.water_m3_per_t_product, 2) + " m³", `Water per tonne of ${sub(S.res.process.product)}`),
      kpi(e.co2_avoided_t_yr == null ? "-" : fmt(e.co2_avoided_t_yr / 1e6, 2) + " Mt", e.co2_avoided_t_yr == null ? "CO₂ saved (no sourced fossil plant to compare with)" : `CO₂ saved vs ammonia from natural gas (${fmt(e.grey_reference_tco2_per_t, 1)} t CO₂ per t)`),
      kpi(fmt(e.grid_co2_t_yr / 1e3, 1) + " kt", "CO₂ from grid power per year"),
    ].join("");
    const tagc = (s) => s === "upper tier" ? "upper" : s === "lower tier" ? "lower" : s === "below threshold" ? "ok" : "";
    const tagt = { "upper tier": "Upper tier: strictest rules", "lower tier": "Lower tier: rules apply", "below threshold": "Below threshold: rules do not apply", note: "Note" };
    const items = [...e.items, { item: "Water source", status: "note", note: `We assume the plant desalinates seawater. Its cost is in the running costs. ${e.water_src || ""}`, src: "" }];
    $("#hseList").innerHTML = items.map((i) => `<li><span class="tag ${tagc(i.status)}" title="Tiers follow Seveso-type major-hazard storage thresholds">${esc(tagt[i.status] || i.status)}</span><div><b>${esc(i.item)}${i.value_t != null ? ` · ${fmt(i.value_t)} t` : ""}</b>${esc(i.note)}${i.src ? `<small>${esc(i.src)}</small>` : ""}</div></li>`).join("");
  }

  // ------------------------------------------------------------------ charts
  const W = (el) => Math.max(260, Math.floor(el.clientWidth));
  function niceTicks(lo, hi, n) {
    const span = hi - lo; if (!(span > 0)) return [lo];
    const raw = span / n, mag = Math.pow(10, Math.floor(Math.log10(raw)));
    const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => span / s <= n) || mag * 10;
    const out = []; for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) out.push(+v.toFixed(6));
    return out;
  }
  function drawGauge() {
    const el = $("#gauge"), w = W(el), r = S.res, b = r.band, h = 74;
    if (b.low == null) { el.innerHTML = ""; return; }
    const max = Math.max(b.high * 1.15, r.lcox * 1.1), x = (v) => 8 + (w - 16) * Math.min(v, max) / max;
    const ticks = niceTicks(0, max, w < 500 ? 4 : 8), mid = (b.low + b.high) / 2, lx = x(r.lcox);
    const anchor = lx > w - 100 ? "end" : lx < 100 ? "start" : "middle";
    el.innerHTML = `<div class="chart"><svg viewBox="0 0 ${w} ${h}" role="img" aria-label="Your cost ${fmt(r.lcox)} ${esc(r.unit)} compared with published studies, ${b.low} to ${b.high}">
      <rect x="8" y="30" width="${w - 16}" height="10" rx="2" style="fill:var(--rule)"/>
      <rect x="${x(b.low)}" y="30" width="${x(b.high) - x(b.low)}" height="10" style="fill:var(--band)" data-tip="Published range (other studies): ${fmt(b.low)} to ${fmt(b.high)}. Darker half = cheaper half."/>
      <rect x="${x(b.low)}" y="30" width="${x(mid) - x(b.low)}" height="10" style="fill:var(--band);filter:saturate(1.6) brightness(1.15)" data-tip="Cheaper half of the published range: ${fmt(b.low)} to ${fmt(mid)}"/>
      ${ticks.map((t) => `<line x1="${x(t)}" x2="${x(t)}" y1="42" y2="46" class="axis"/><text x="${x(t)}" y="60" text-anchor="middle" class="muted">${fmt(t)}</text>`).join("")}
      ${(() => { const txt = `${w < 560 ? "studies" : "other studies"} ${fmt(b.low)} to ${fmt(b.high)}`, bandMid = (x(b.low) + x(b.high)) / 2;
        const right = lx < bandMid;
        return `<text x="${right ? x(b.high) - 3 : x(b.low) + 3}" y="24" text-anchor="${right ? "end" : "start"}" style="fill:var(--band-ink)">${txt}</text>`; })()}
      <g data-tip="Your plant's cost per tonne: ${fmt(r.lcox)}"><line x1="${lx}" x2="${lx}" y1="20" y2="44" style="stroke:var(--warn)" stroke-width="2.5"/>
      <path d="M${lx - 5},${h - 2} L${lx + 5},${h - 2} L${lx},${h - 9} Z" style="fill:var(--warn)"/></g>
      <text x="${lx + (anchor === "start" ? -4 : anchor === "end" ? 4 : 0)}" y="12" text-anchor="${anchor}" style="fill:var(--warn);font-weight:600">your plant ${fmt(r.lcox)}</text>
    </svg></div>`;
  }
  function drawBreakdown() {
    const el = $("#breakdown"), w = W(el), rows = S.res.breakdown.filter((b) => b.per_unit > 0.05), total = S.res.lcox;
    const lw = w < 400 ? 128 : 170, vw = 96, bw = w - lw - vw, rh = 28, top = 30;
    const max = Math.max(...rows.map((r) => r.per_unit));
    let acc = 0;
    const strip = rows.map((r) => { const x0 = acc / total * w; acc += r.per_unit; return `<rect x="${x0}" y="0" width="${Math.max(0, r.per_unit / total * w - 1.5)}" height="12" rx="1" style="fill:${col(r.item)}" data-tip="${esc(itemName(r.item))}: ${fmt(r.share * 100)}% of the total"/>`; }).join("");
    const h = top + rows.length * rh + 4;
    el.innerHTML = `<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="What each part adds to the cost per tonne">
      <g>${strip}</g>
      ${rows.map((r, i) => { const y = top + i * rh, key = ITEM_KEY[r.item], tip = `${esc(itemName(r.item))}: ${fmt(r.per_unit)} USD/t, ${fmt(r.share * 100)}% of the cost${key ? ". Click to test it." : ""}`;
        return `<g class="${key ? "hit" : ""}"${key ? ` tabindex="0" role="button" data-key="${key}" aria-label="${tip}"` : ""} data-tip="${tip}">
        <rect class="hl" x="-4" y="${y + 1}" width="${w + 8}" height="${rh - 2}" rx="4"/>
        <text x="0" y="${y + 17}" class="lbl">${sub(itemName(r.item))}</text>
        <rect x="${lw}" y="${y + 7}" width="${bw - 8}" height="12" style="fill:var(--rule-2)" rx="1.5"/>
        <rect class="bar" x="${lw}" y="${y + 7}" width="${Math.max(1, r.per_unit / max * (bw - 8))}" height="12" style="fill:${col(r.item)}" rx="1.5"/>
        <text x="${w}" y="${y + 17}" text-anchor="end"><tspan class="strong">${fmt(r.per_unit)}</tspan><tspan class="muted"> · ${fmt(r.share * 100)}%</tspan></text></g>`; }).join("")}
    </svg>
    <div class="legend"><span>Total&nbsp;<b>${fmt(total)} ${sub(S.res.unit)}</b></span><span>build cost + upkeep, spread over ${fmt(valueOf("plant.life_yr"))} years at a ${fmt(valueOf("plant.wacc") * 100, 1)}% cost of capital (WACC)</span></div>`;
  }
  function drawNpvTornado() {
    const el = $("#npvTornado"), t = S.res.npv_tornado;
    if (!t || !t.rows || !t.rows.length) { el.innerHTML = '<p class="footnote">Not available for this run.</p>'; $("#ntNote").textContent = ""; return; }
    const irr = S.ntMetric === "irr";
    $$("#ntMetric button").forEach((b) => b.classList.toggle("on", b.dataset.v === (irr ? "irr" : "npv")));
    const V = (r, w) => irr ? r["irr_" + w] : r["npv_" + w] / 1e6;
    const rows = t.rows.filter((r) => !(irr && r.key === "plant.wacc")).filter((r) => V(r, "low") != null && V(r, "high") != null);
    const base = irr ? t.base_irr : t.base_npv_usd / 1e6, F = (v) => irr ? pct(v, 1) : fmt(v);
    const w = W(el), lw = w < 400 ? 124 : 210, pad = 52, rh = 28, top = 22;
    const lo = Math.min(...rows.map((r) => Math.min(V(r, "low"), V(r, "high")))), hi = Math.max(...rows.map((r) => Math.max(V(r, "low"), V(r, "high"))));
    const span = Math.max(hi - base, base - lo, irr ? 0.001 : 1) * 1.04;
    const x = (v) => lw + pad + (w - lw - 2 * pad) * ((v - (base - span)) / (2 * span));
    const h = top + rows.length * rh + 26;
    el.innerHTML = `<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="Which inputs change the ${irr ? "IRR" : "NPV"} most">
      <text x="${x(base) - 6}" y="10" text-anchor="end" class="muted">less profit</text>
      <text x="${x(base) + 6}" y="10" text-anchor="start" class="muted">more profit</text>
      ${rows.map((r, i) => {
        const y = top + i * rh, l = V(r, "low"), hgh = V(r, "high"), a = Math.min(l, hgh), b = Math.max(l, hgh);
        const tip = `${r.input}: 20% lower gives ${F(l)}, 20% higher gives ${F(hgh)}${irr ? "" : " USD M"}${r.note ? " (" + r.note + ")" : ""}.`;
        return `<g class="hit" tabindex="0" aria-label="${esc(tip)}" data-tip="${esc(tip)}">
        <rect class="hl" x="-4" y="${y + 1}" width="${w + 8}" height="${rh - 2}" rx="4"/>
        <text x="0" y="${y + 17}" class="lbl">${sub(r.input.length > 30 ? r.input.slice(0, 29) + "…" : r.input)}</text>
        <rect class="tbar" x="${x(Math.min(l, base))}" y="${y + 6}" width="${Math.abs(x(l) - x(base))}" height="14" style="fill:var(--signal)" rx="1.5"/>
        <rect class="tbar" x="${x(Math.min(hgh, base))}" y="${y + 6}" width="${Math.abs(x(hgh) - x(base))}" height="14" style="fill:var(--c-pv)" rx="1.5"/>
        <text x="${x(a) - 5}" y="${y + 17}" text-anchor="end">${F(a)}</text>
        <text x="${x(b) + 5}" y="${y + 17}">${F(b)}</text></g>`; }).join("")}
      <line x1="${x(base)}" x2="${x(base)}" y1="${top - 2}" y2="${top + rows.length * rh + 2}" class="base"/>
      <text x="${x(base)}" y="${h - 4}" text-anchor="middle" class="strong">today's ${irr ? "IRR" : "NPV"} ${F(base)}${irr ? "" : " USD M"}</text>
    </svg>
    <div class="legend"><span><i style="background:var(--signal)"></i>input 20% lower</span><span><i style="background:var(--c-pv)"></i>input 20% higher</span></div>`;
    $("#ntNote").textContent = t.basis + (irr ? " The WACC row is left out of the IRR view." : "") + " Utilisation can only go down (100% is the design output).";
  }
  function drawTornado() {
    const el = $("#tornado"), t = S.res.tornado;
    if (!t || !t.rows || !t.rows.length) { el.innerHTML = '<p class="footnote">Not available for this run.</p>'; return; }
    const w = W(el), rows = t.rows, base = t.base, lw = w < 400 ? 124 : 196, pad = 44, rh = 28, top = 22;
    const lo = Math.min(...rows.map((r) => Math.min(r.low, r.high))), hi = Math.max(...rows.map((r) => Math.max(r.low, r.high)));
    const span = Math.max(hi - base, base - lo, 1) * 1.04;
    const x = (v) => lw + pad + (w - lw - 2 * pad) * ((v - (base - span)) / (2 * span));
    const h = top + rows.length * rh + 26;
    const short = (s) => s.length > (w < 400 ? 17 : 29) ? s.slice(0, w < 400 ? 16 : 28) + "…" : s;
    el.innerHTML = `<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="Which inputs change the cost most">
      <text x="${x(base) - 6}" y="10" text-anchor="end" class="muted">cheaper</text>
      <text x="${x(base) + 6}" y="10" text-anchor="start" class="muted">more expensive</text>
      ${rows.map((r, i) => {
        const y = top + i * rh, a = Math.min(r.low, r.high), b = Math.max(r.low, r.high), nm = r.key ? plabel(r.key) : r.input;
        const tip = `${nm}: 20% lower gives ${fmt(r.low)}, 20% higher gives ${fmt(r.high)}. Click to test it.`;
        return `<g class="hit" tabindex="0" role="button" data-key="${esc(r.key || "")}" aria-label="${esc(tip)}" data-tip="${esc(tip)}">
        <rect class="hl" x="-4" y="${y + 1}" width="${w + 8}" height="${rh - 2}" rx="4"/>
        <text x="0" y="${y + 17}" class="lbl">${sub(short(nm))}</text>
        <rect class="tbar" x="${x(Math.min(r.low, base))}" y="${y + 6}" width="${Math.abs(x(r.low) - x(base))}" height="14" style="fill:var(--signal)" rx="1.5"/>
        <rect class="tbar" x="${x(Math.min(r.high, base))}" y="${y + 6}" width="${Math.abs(x(r.high) - x(base))}" height="14" style="fill:var(--c-pv)" rx="1.5"/>
        <text x="${x(a) - 5}" y="${y + 17}" text-anchor="end">${fmt(a)}</text>
        <text x="${x(b) + 5}" y="${y + 17}">${fmt(b)}</text></g>`; }).join("")}
      <line x1="${x(base)}" x2="${x(base)}" y1="${top - 2}" y2="${top + rows.length * rh + 2}" class="base"/>
      <text x="${x(base)}" y="${h - 4}" text-anchor="middle" class="strong">today's answer ${fmt(base)}</text>
    </svg>
    <div class="legend"><span><i style="background:var(--signal)"></i>input 20% lower</span><span><i style="background:var(--c-pv)"></i>input 20% higher</span></div>`;
  }
  function drawSites() {
    const el = $("#sitecmp");
    if (S.cmpErr) { el.innerHTML = `<div class="warn">Could not compare sites: ${esc(S.cmpErr)} <button type="button" class="link" data-retry>Retry</button></div>`; return; }
    if (!S.cmp) { el.innerHTML = '<p class="footnote">Comparing sites...</p>'; return; }
    const fct = S.cmp.rank_by === "breakeven_price";
    $("#siteKicker").textContent = fct ? "same plant, each site's tariffs, land and incentives" : "plant redesigned for each site";
    $("#siteIntro").textContent = fct ? "The same plant at each Omani site, ranked by break-even price: each site's own tariffs, land lease, infrastructure and zone incentives (tax holiday, customs, VAT). Click a site to move the plant there."
      : "The same plant redesigned for each Omani site, ranked by cost. Click a site to move the plant there.";
    drawSiteTable();
    if (S.cmp.site_independent) {
      el.innerHTML = `<p class="hint">A factored estimate has no site-dependent input (no weather, no local prices), so the cost is the same everywhere: <b>${fmt(S.cmp.rows[0] && S.cmp.rows[0].lcox)} ${sub(S.cmp.rows[0] ? S.cmp.rows[0].unit : "")}</b>. Choose the site on the map and in the site factor matrix below (port, land, water, industry, climate, community).</p>`;
      $("#siteNote").textContent = ""; return;
    }
    const w = W(el), b = S.cmp.band, lw = w < 400 ? 124 : 170, rw = 100, rh = 42, top = 8;
    const rows = S.cmp.rows.map((r) => fct ? { ...r, lcox: r.breakeven_price } : r);
    const vals = rows.map((r) => r.lcox), lo = Math.min(...vals), hi = Math.max(...vals);
    const padv = Math.max(lo * 0.02, (hi - lo) * 0.3), d0 = lo - padv, d1 = hi + padv;
    const x = (v) => lw + (w - lw - rw) * (v - d0) / (d1 - d0);
    const ticks = niceTicks(d0, d1, w < 400 ? 3 : 5), h = top + rows.length * rh + 26;
    el.innerHTML = `<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="Cost per tonne at each site">
      ${ticks.map((t) => `<line x1="${x(t)}" x2="${x(t)}" y1="${top}" y2="${top + rows.length * rh}" class="grid"/><text x="${x(t)}" y="${h - 6}" text-anchor="middle" class="muted">${fmt(t)}</text>`).join("")}
      ${rows.map((r, i) => {
        const y = top + i * rh, cy = y + rh / 2, nm = siteShort(r.site), sel = r.site === S.cfg.site;
        const tip = `${nm}: ${fmt(r.lcox)} USD/t · solar busy ${pct(r.pv_cf)} · wind busy ${pct(r.wind_cf)} of the year${sel ? " (current site)" : ". Click to move the plant here."}`;
        return `<g class="hit site-row" tabindex="0" role="button" data-site="${esc(r.site)}" aria-label="${esc(tip)}" data-tip="${esc(tip)}">
          <rect class="hl" x="-4" y="${y + 1}" width="${w + 8}" height="${rh - 2}" rx="4"/>
          <text x="0" y="${cy - 2}" class="lbl" ${sel ? 'style="font-weight:600"' : ""}>${esc(nm)}</text>
          <text x="0" y="${cy + 13}" class="muted" style="font-size:11px">${fct ? (r.cit_holiday_yr ? r.cit_holiday_yr + "-yr tax holiday" : "no tax holiday") + (r.missing && r.missing.length ? " · data gaps" : "") : `solar ×${fmt(r.pv_ratio, 1)} · wind ×${fmt(r.wind_ratio, 1)}`}</text>
          <line x1="${x(d0)}" x2="${x(r.lcox)}" y1="${cy}" y2="${cy}" style="stroke:${sel ? "var(--signal)" : "var(--line-2)"}" stroke-width="${sel ? 2 : 1}"/>
          <circle cx="${x(r.lcox)}" cy="${cy}" r="${sel ? 6 : 4.5}" style="fill:${sel ? "var(--signal)" : "var(--ink)"};stroke:var(--sheet)" stroke-width="2"/>
          <text x="${w}" y="${cy - 1}" text-anchor="end" class="${sel ? "sel" : "strong"}">${fmt(r.lcox)}</text>
          <text x="${w}" y="${cy + 13}" text-anchor="end" class="muted" style="font-size:11px">${i === 0 ? "cheapest" : "+" + fmt(r.lcox - lo) + " per tonne"}</text></g>`; }).join("")}
    </svg>`;
    if (fct) { $("#siteNote").innerHTML = `Break-even price, ${sub(S.cmp.rows[0].unit)} (after-tax NPV = 0). The axis is zoomed in: the gap between best and worst is ${fmt(hi - lo)}. A site marked "data gaps" has an unpublished tariff or land rate that is NOT costed, so it may look cheaper than it is. ${esc(S.cmp.note || "")}`; return; }
    const inBand = b.low != null && rows.every((r) => r.lcox >= b.low && r.lcox <= b.high);
    $("#siteNote").innerHTML = `${sub(rows[0].unit)}. The axis is zoomed in, so the real gap between best and worst is ${fmt(hi - lo)}. "solar ×1.6" means 1.6 MW of solar built for every 1 MW of electrolyser. ${b.low == null ? "" : inBand ? "All sites are within the range of published studies. " : "Not every site is within the range of published studies. "}Wind data: NASA POWER hourly pattern, corrected to the Global Wind Atlas average at 100 m height.`;
  }
  function drawSiteTable() {
    const el = $("#siteTable"); if (!el) return;
    if (!S.cmp || !S.cmp.rows || !S.cmp.rows.length || S.cmp.rows[0].breakeven_price === undefined) { el.innerHTML = ""; return; }
    const u = sub(S.cmp.rows[0].unit);
    el.innerHTML = `<table class="scen-table dc-table"><thead><tr><th>Site</th><th>Regime</th><th>Holiday</th><th>Land, USD M/yr</th><th>Lev. cost</th><th>Break-even</th><th>Data gaps</th></tr></thead><tbody>
      ${S.cmp.rows.map((r) => `<tr${r.site === S.cfg.site ? ' class="on"' : ""}><td><b>${esc(siteShort(r.site))}</b></td><td title="${esc(r.regime || "")}">${esc(r.regime_short || r.regime || "-")}</td><td>${r.cit_holiday_yr ? r.cit_holiday_yr + " yr" : "none"}</td><td>${r.land_usd_yr ? fmt(r.land_usd_yr / 1e6, 2) : "not costed"}</td><td>${fmt(r.lcox)}</td><td><b>${fmt(r.breakeven_price)}</b></td><td class="src">${(r.missing || []).length ? esc(r.missing.map((m) => m.replace(/ \(one-time\)|Site infrastructure \/ /g, "")).join(", ")) : "none"}</td></tr>`).join("")}</tbody></table>
      <p class="footnote">${u}. Each row uses that site's default zone regime. Break-even = the selling price at which the after-tax NPV is zero. Hover a regime for its full name.</p>`;
  }
  function drawMonthly() {
    const el = $("#monthly"), w = W(el), ms = S.res.monthly, h = 190, lp = 40, bp = 22, tp = 16;
    const vals = ms.map((m) => m.h2_t / 1000), max = Math.max(...vals) * 1.1, bw = (w - lp) / 12;
    const y = (v) => tp + (h - tp - bp) * (1 - v / max);
    const mean = vals.reduce((s, v) => s + v, 0) / 12, ticks = niceTicks(0, max, 4);
    el.innerHTML = `<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="Monthly hydrogen output">
      <rect x="${lp + bw * 5}" y="${tp - 12}" width="${bw * 4}" height="${h - tp - bp + 12}" style="fill:var(--rule-2)"/>
      <text x="${lp + bw * 7}" y="${tp - 2}" text-anchor="middle" class="muted">Khareef season</text>
      ${ticks.map((t) => `<line x1="${lp}" x2="${w}" y1="${y(t)}" y2="${y(t)}" class="grid"/><text x="${lp - 8}" y="${y(t) + 4}" text-anchor="end" class="muted">${fmt(t, t < 10 && t % 1 ? 1 : 0)}</text>`).join("")}
      ${ms.map((m, i) => {
        const v = vals[i], pvw = m.pv_cf / ((m.pv_cf + m.wind_cf) || 1);
        const hh = y(0) - y(v), x0 = lp + i * bw + bw * 0.18, bwid = bw * 0.64;
        return `<g data-tip="${esc(m.month)}: ${fmt(v, 1)} thousand t H₂ · electrolysers busy ${pct(m.el_cf)} · solar ${pct(m.pv_cf)} · wind ${pct(m.wind_cf)}">
          <rect x="${lp + i * bw}" y="${tp}" width="${bw}" height="${h - tp - bp}" fill="transparent"/>
          <rect class="bar" x="${x0}" y="${y(v)}" width="${bwid}" height="${hh}" style="fill:var(--c-el)" rx="1.5"/>
          <rect x="${x0}" y="${y(v)}" width="${bwid}" height="3" style="fill:${pvw > 0.5 ? "var(--c-pv)" : "var(--c-wind)"}"/></g>
        <text x="${lp + i * bw + bw / 2}" y="${h - 6}" text-anchor="middle" class="muted" style="font-size:${w < 420 ? 10 : 11.5}px">${w < 420 ? m.month[0] : m.month}</text>`;
      }).join("")}
      <line x1="${lp}" x2="${w}" y1="${y(mean)}" y2="${y(mean)}" class="base"/>
      <text x="${w}" y="${y(mean) - 5}" text-anchor="end" class="strong">monthly average ${fmt(mean, 1)}</text>
    </svg>
    <div class="legend"><span><i style="background:var(--c-el)"></i>Hydrogen made</span><span><i style="background:var(--c-pv)"></i>top stripe: mostly solar that month</span><span><i style="background:var(--c-wind)"></i>mostly wind that month</span></div>`;
  }
  // only the visible section is drawn (hidden charts have no width); a section switch redraws
  function drawCharts() {
    if (!S.res) return;
    drawGap();
    const v = S.view;
    if (v === 1 && S.res.monthly) { drawMonthly(); }
    if (v === 2) { drawGauge(); drawBreakdown(); renderOpexSplit(); if (S.res.uncertainty) drawMC(); drawFCI(); }
    if (v === 3) { drawCashflow(); drawBE(); }
    if (v === 4) { drawTornado(); drawNpvTornado(); drawSites(); drawScenarios(); }
  }
  let rz = null;
  window.addEventListener("resize", () => { clearTimeout(rz); rz = setTimeout(() => { drawCharts(); setBarH(); if (S.map && S.view === 1) S.map.resize(); }, 120); });

  // ------------------------------------------------------------------ chart interactions: click to focus a slider / switch site / retry
  function focusParam(key) {
    if (!key) return;
    let row = $(`.slider-row[data-key="${CSS.escape(key)}"]`);
    if (row) {
      showView(4, { scroll: false });
      requestAnimationFrame(() => {
        row = $(`.slider-row[data-key="${CSS.escape(key)}"]`);
        row.scrollIntoView({ behavior: motionOK() ? "smooth" : "auto", block: "center" });
        row.classList.add("flash"); setTimeout(() => row.classList.remove("flash"), 1400);
        row.querySelector("input[type=range]").focus({ preventScroll: true });
      });
      return;
    }
    const prow = $(`.prow[data-key="${CSS.escape(key)}"]`); if (!prow) return;
    showView(1, { scroll: false });
    $("#moreSettings").open = true;
    requestAnimationFrame(() => {
      prow.scrollIntoView({ behavior: motionOK() ? "smooth" : "auto", block: "center" });
      prow.classList.add("flash"); setTimeout(() => prow.classList.remove("flash"), 1400);
      const inp = prow.querySelector("input"); if (!inp.disabled) inp.focus({ preventScroll: true });
    });
  }
  function activateHit(g) {
    if (g.dataset.site) { if (g.dataset.site !== S.cfg.site) { chooseSite(g.dataset.site, false); flashAnswer(); } return; }
    focusParam(g.dataset.key);
  }
  function bindCharts() {
    ["#breakdown", "#tornado", "#sitecmp"].forEach((id) => {
      const el = $(id);
      el.addEventListener("click", (e) => { const g = e.target.closest(".hit"); if (g) activateHit(g); });
      el.addEventListener("keydown", (e) => { const g = e.target.closest(".hit"); if (g && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); activateHit(g); } });
    });
    document.addEventListener("click", (e) => {
      if (e.target.closest("[data-retry]")) { const cfg = JSON.parse(cfgKey()); S.cmpErr = S.scenErr = null; drawSites(); drawScenarios(); runSecondary(S.seq, cfg); }
      const sb = e.target.closest("[data-scen]"); if (sb) tryScenario(sb.dataset.scen);
    });
  }
  function flashAnswer() {
    const sl = $("#slim"); sl.classList.add("flash"); setTimeout(() => sl.classList.remove("flash"), 1200);
  }

  // ------------------------------------------------------------------ shared tooltip (#tip): glossary "?" buttons + chart marks
  const tip = $("#tip");
  let tipFor = null, tipPinned = false;
  function glossHTML(k, srcParam) {
    const g = GLOSS[k]; if (!g) return "";
    let src = "";
    if (srcParam && S.meta) { const q = pdef(srcParam); if (q && q.src) src = q.src; }
    else if (S.res) {
      if (k === "lcoa" || k === "band") src = S.res.band && S.res.band.src ? "Published range: " + S.res.band.src : "";
      if (k === "aace" || k === "capex") src = S.res.capex_estimate ? S.res.capex_estimate.src : "";
      if (k === "npv" || k === "breakeven") { const o = (S.res.profitability || {}).price_option; src = o && o.src && o.src !== "user input" ? "Price: " + o.src : ""; }
    }
    return `<b>${esc(g[0])}</b><span>${esc(g[1])}</span>${src ? `<small>Source: ${esc(src.length > 360 ? src.slice(0, 357) + "..." : src)}</small>` : ""}`;
  }
  function placeTip(rect, px, py) {
    tip.hidden = false;
    const tw = tip.offsetWidth, th = tip.offsetHeight, vw = document.documentElement.clientWidth, vh = window.innerHeight;
    let left = px != null ? px + 12 : rect.left + rect.width / 2 - tw / 2;
    let top = py != null ? py + 16 : rect.bottom + 8;
    if (top + th > vh - 8) top = (py != null ? py - 12 : rect.top - 8) - th;
    left = Math.max(8, Math.min(left, vw - tw - 8)); top = Math.max(8, top);
    tip.style.left = left + "px"; tip.style.top = top + "px";
  }
  function showGloss(btn) {
    const html = glossHTML(btn.dataset.gloss, btn.dataset.srcParam); if (!html) return;
    tip.innerHTML = html; tip.className = "gloss-tip"; tipFor = btn; btn.setAttribute("aria-describedby", "tip");
    placeTip(btn.getBoundingClientRect());
  }
  function hideTip() { if (tipFor && tipFor.removeAttribute) tipFor.removeAttribute("aria-describedby"); tip.hidden = true; tipFor = null; tipPinned = false; }
  function bindTips() {
    document.addEventListener("pointerover", (e) => { if (e.pointerType === "touch") return; const b = e.target.closest(".info"); if (b) showGloss(b); });
    document.addEventListener("pointerout", (e) => { if (e.pointerType === "touch") return; const b = e.target.closest(".info"); if (b && tipFor === b && !b.matches(":focus")) hideTip(); });
    document.addEventListener("focusin", (e) => {
      const b = e.target.closest && e.target.closest(".info"); if (b) { if (b.matches(":focus-visible")) showGloss(b); return; }
      const g = e.target.closest && e.target.closest(".chart [data-tip]");
      if (g) { tip.textContent = g.dataset.tip; tip.className = "chart-tip"; tipFor = g; placeTip(g.getBoundingClientRect()); }
    });
    document.addEventListener("focusout", (e) => { if (tipFor && e.target === tipFor) hideTip(); });
    document.addEventListener("click", (e) => {
      const b = e.target.closest(".info");
      if (b) { e.preventDefault(); e.stopPropagation(); if (tipFor === b && !tip.hidden && tipPinned) hideTip(); else { showGloss(b); tipPinned = true; } return; }
      if (!e.target.closest("#tip") && !e.target.closest(".chart [data-tip]")) hideTip();
    }, true);
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") hideTip(); });
    window.addEventListener("scroll", () => { if (tipFor && tipFor.classList && tipFor.classList.contains("info")) placeTip(tipFor.getBoundingClientRect()); else if (!tip.hidden) hideTip(); }, { passive: true });
    const chartMove = (e) => {
      const g = e.target.closest && e.target.closest("[data-tip]");
      if (!g || !e.currentTarget.contains(g)) { if (tipFor && tipFor.closest && tipFor.closest(".chart")) hideTip(); return; }
      if (tipFor !== g) { tip.textContent = g.dataset.tip; tip.className = "chart-tip"; tipFor = g; }
      placeTip(null, e.clientX, e.clientY);
    };
    $$(".chart").forEach((c) => {
      c.addEventListener("pointermove", chartMove);
      c.addEventListener("pointerdown", (e) => { if (e.pointerType === "touch") chartMove(e); });
      c.addEventListener("pointerleave", (e) => { if (e.pointerType !== "touch") hideTip(); });
    });
  }

  // ------------------------------------------------------------------ AI: report
  const NUMRE = /[-+]?\d[\d,]*(?:\.\d+)?/g;
  function guarded(text, unv) {
    const bad = new Set(unv || []);
    return esc(text).replace(NUMRE, (m) => bad.has(m) ? `<mark class="unv" title="This number is not in the model's results">${m}</mark>` : m)
      // internal input keys (e.g. pv.capex_usd_per_kw) -> their plain labels; display only
      .replace(/\b[a-z][a-z0-9]*\.[a-z][a-z0-9_]*\b/g, (k) => { const l = plabel(k); return l && l !== k ? esc(l) : k; });
  }
  function guardBadge(texts, unv) {
    const n = (texts.join(" ").match(NUMRE) || []).length;
    return unv && unv.length
      ? `<span class="guard bad"><i class="gi">!</i>${unv.length} number${unv.length > 1 ? "s" : ""} not found in the model's results (highlighted). Do not use them.</span>`
      : `<span class="guard ok"><i class="gi ok"></i>All ${n} numbers checked against the model</span>`;
  }
  function markReportStale() { const st = $("#reportStale"); if (st) st.hidden = S.reportKey === cfgKey(); }
  async function genReport() {
    const box = $("#report"), btn = box.querySelector("button");
    if (btn) { btn.disabled = true; btn.textContent = "Reading the results..."; }
    const key = cfgKey();
    try {
      const r = await api("api/report", JSON.parse(key));
      S.reportKey = key;
      const all = [r.headline, ...r.drivers, ...r.risks, ...r.what_changes, r.bottom_line];
      const sec = (t, items) => `<div class="rep-sec"><h4>${t}</h4><ul>${items.map((i) => `<li>${guarded(i, r.unverified)}</li>`).join("")}</ul></div>`;
      box.innerHTML = `<div class="warn stale-banner" id="reportStale" hidden>You changed inputs after this was written. <button class="btn ghost sm" type="button" data-regen>Rewrite with my latest inputs</button></div>
        <p class="rep-headline">${guarded(r.headline, r.unverified)}</p>
        <div class="rep-cols">${sec("What drives the cost", r.drivers)}${sec("What could make this wrong", r.risks)}${sec("What would change the answer", r.what_changes)}</div>
        <div class="rep-bottom">${guarded(r.bottom_line, r.unverified)}</div>
        <div class="rep-foot">${guardBadge(all, r.unverified)}<button class="btn ghost" id="regen" type="button" data-regen>Rewrite with my latest inputs</button></div>
        ${r.note ? `<p class="hint">${esc(r.note)}</p>` : ""}`;
      $("#reportMeta").textContent = r.source === "llm" ? `written by ${String(r.model || "gpt-4o-mini").replace("openai:", "")} from the model's results` : "fill-in template (AI off)";
      $$("[data-regen]", box).forEach((b) => b.addEventListener("click", genReport));
      markReportStale();
    } catch (err) {
      const limited = err.status === 429;
      box.innerHTML = `<div class="report-empty"><div class="warn">${esc(err.message)}</div><button class="btn" id="genReport" type="button">${limited ? "Try again later" : "Try again"}</button></div>`;
      $("#genReport").addEventListener("click", genReport);
    }
  }

  // ------------------------------------------------------------------ AI assistant (slide-over, every section)
  // POST api/assistant streams NDJSON events: meta {mode, model, sources}, delta {text}, scenario {data}, reset, done
  // {unverified, source, model, note}. The reply is Markdown with [E] / [S#] / [W#] citation tags; numbers the server's
  // guard could not find in the evidence are highlighted once the reply is complete.
  const A = { msgs: [], busy: false, ctrl: null, meta: null, open: false };
  const ASST_KEY = "fdesk-assistant-v1";
  const saveChat = () => { try { sessionStorage.setItem(ASST_KEY, JSON.stringify(A.msgs.slice(-30))); } catch (e) { /* storage blocked */ } };
  const loadChat = () => { try { const v = JSON.parse(sessionStorage.getItem(ASST_KEY) || "[]"); return Array.isArray(v) ? v : []; } catch (e) { return []; } };

  // tiny, safe Markdown: input is escaped first; only http(s) links; tables, lists, code, quotes, headings, bold/italic
  const CITE_RE = /\[(E|S\d{1,2}|W\d{1,2})\]/g;
  function mdInline(s, bad) {
    const parts = [];
    const re = /(`[^`\n]+`)|\[(E|S\d{1,2}|W\d{1,2})\]|\[([^\]\n]{1,120})\]\((https?:\/\/[^\s)]+)\)/g;
    let last = 0, m;
    const plain = (t) => {
      let h = esc(t);
      if (bad && bad.size) h = h.replace(NUMRE, (x) => bad.has(x) ? `<mark class="unv" title="Not found in the model's results or the project files">${x}</mark>` : x);
      return h.replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>").replace(/(^|[\s(])\*([^*\s][^*]*?)\*(?=[\s).,;:!?]|$)/g, "$1<em>$2</em>")
        .replace(/(^|[\s(])_([^_\s][^_]*?)_(?=[\s).,;:!?]|$)/g, "$1<em>$2</em>");
    };
    while ((m = re.exec(s))) {
      parts.push(plain(s.slice(last, m.index)));
      if (m[1]) parts.push(`<code>${esc(m[1].slice(1, -1))}</code>`);
      else if (m[2]) parts.push(`<button type="button" class="cite" data-tag="${m[2]}" title="Show source ${m[2]}">${m[2]}</button>`);
      else parts.push(`<a href="${esc(m[4])}" target="_blank" rel="noopener noreferrer">${esc(m[3])}</a>`);
      last = re.lastIndex;
    }
    parts.push(plain(s.slice(last)));
    return parts.join("");
  }
  function md(src, bad) {
    const lines = String(src || "").replace(/\r/g, "").split("\n"), out = [];
    let i = 0;
    const isRow = (l) => /^\s*\|.*\|\s*$/.test(l);
    const cells = (l) => l.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
    while (i < lines.length) {
      const l = lines[i];
      if (/^\s*```/.test(l)) {
        const buf = []; i++;
        while (i < lines.length && !/^\s*```/.test(lines[i])) buf.push(lines[i++]);
        i++; out.push(`<pre><code>${esc(buf.join("\n"))}</code></pre>`); continue;
      }
      if (isRow(l) && i + 1 < lines.length && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1])) {
        const head = cells(l); i += 2; const rows = [];
        while (i < lines.length && isRow(lines[i])) rows.push(cells(lines[i++]));
        out.push(`<div class="md-table"><table><thead><tr>${head.map((c) => `<th>${mdInline(c, bad)}</th>`).join("")}</tr></thead><tbody>${rows.map((r) => `<tr>${r.map((c) => `<td>${mdInline(c, bad)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`);
        continue;
      }
      let h = /^(#{1,4})\s+(.*)$/.exec(l);
      if (h) { out.push(`<h5>${mdInline(h[2], bad)}</h5>`); i++; continue; }
      if (/^\s*([-*•]|\d+[.)])\s+/.test(l)) {
        const ordered = /^\s*\d+[.)]\s/.test(l), items = [];
        while (i < lines.length && /^\s*([-*•]|\d+[.)])\s+/.test(lines[i])) {
          let it = lines[i++].replace(/^\s*([-*•]|\d+[.)])\s+/, "");
          while (i < lines.length && /^\s{2,}\S/.test(lines[i]) && !/^\s*([-*•]|\d+[.)])\s+/.test(lines[i])) it += " " + lines[i++].trim();
          items.push(`<li>${mdInline(it, bad)}</li>`);
        }
        out.push(ordered ? `<ol>${items.join("")}</ol>` : `<ul>${items.join("")}</ul>`); continue;
      }
      if (/^\s*>/.test(l)) {
        const buf = []; while (i < lines.length && /^\s*>/.test(lines[i])) buf.push(lines[i++].replace(/^\s*>\s?/, ""));
        out.push(`<blockquote>${mdInline(buf.join(" "), bad)}</blockquote>`); continue;
      }
      if (!l.trim()) { i++; continue; }
      const buf = [];
      while (i < lines.length && lines[i].trim() && !/^\s*(```|#{1,4}\s|[-*•]\s|\d+[.)]\s|>)/.test(lines[i]) && !(isRow(lines[i]) && i + 1 < lines.length && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1]))) buf.push(lines[i++]);
      out.push(`<p>${buf.map((x) => mdInline(x, bad)).join("<br>")}</p>`);
    }
    return out.join("");
  }

  function scenCardHTML(s) {
    const up = s.change > 0;
    return `<div class="scen" data-w="${esc(s.tag || "")}"><div class="h"><span>${s.tag ? `<b class="wtag">${esc(s.tag)}</b> ` : ""}${esc(s.label)}</span><span>new model run</span></div>
      <div class="nums"><span class="from">${fmt(s.baseline_cost)}</span><span class="to">${fmt(s.scenario_cost)}</span><span class="u">${sub(s.unit)}</span>
      <span class="delta ${up ? "up" : "dn"}">${up ? "+" : ""}${fmt(s.change)} (${up ? "+" : ""}${fmt(s.change_pct, 1)}%)</span></div>
      <div class="vd">${esc(s.scenario_verdict)}${s.scenario_verdict !== s.baseline_verdict ? ` <span class="was">(before: ${esc(s.baseline_verdict)})</span>` : ""}</div>
      ${s.design_change && s.design_change.reoptimised && (s.design_change.changed || []).length ? `<div class="reopt">Plant re-optimised by the model: ${s.design_change.changed.map((c) => `${esc(c.part)} ${fmt(c.from)} → ${fmt(c.to)} ${esc(c.unit)}`).join(" · ")}</div>` : ""}
      <button class="btn ghost" type="button" data-use>Use these inputs</button></div>`;
  }
  function useScenario(s) {
    const c = s.scenario_config; if (!c) return;
    const was = S.cfg.process;
    S.cfg = { process: c.process, site: c.site, capacity_tpa: c.capacity_tpa, year: c.year, night_power: c.night_power, overrides: { ...c.overrides }, design: c.design,
      economics: c.economics || S.cfg.economics, margin: c.margin, breakeven_rate: c.breakeven_rate || "wacc", taxes: c.taxes || {}, market_ref: c.market_ref || null,
      ...(c.product ? { product: c.product } : {}) };
    if (c.process !== was) buildProcess();
    syncInputs(); renderSites(); run(); flashAnswer();
  }
  function srcList(m) {
    const used = new Set((m.content.match(CITE_RE) || []).map((x) => x.slice(1, -1)));
    const rows = [];
    if (used.has("E")) rows.push(`<li data-tag="E"><b>E</b> Live model result for your inputs at the time of the question</li>`);
    (m.sources || []).forEach((s) => { if (used.has(s.tag) || m.source === "rules") rows.push(`<li data-tag="${esc(s.tag)}"><b>${esc(s.tag)}</b> ${esc(s.title)}<small>${esc(s.excerpt)}</small></li>`); });
    (m.scenarios || []).forEach((s) => { if (s.tag) rows.push(`<li data-tag="${esc(s.tag)}"><b>${esc(s.tag)}</b> Model re-run: ${esc(s.label)}</li>`); });
    return rows.length ? `<details class="srcs"><summary>Sources (${rows.length})</summary><ol>${rows.join("")}</ol></details>` : "";
  }
  function msgHTML(m, idx) {
    if (m.role === "user") return `<div class="amsg user"><div class="bubble">${esc(m.content).replace(/\n/g, "<br>")}</div></div>`;
    const bad = m.done ? new Set(m.unverified || []) : null;
    const guardTxt = !m.done ? "" : m.source === "rules"
      ? `<span class="guard ok">built-in rules: model numbers and file search only</span>`
      : (m.unverified && m.unverified.length ? `<span class="guard bad"><i class="gi">!</i>${m.unverified.length} number${m.unverified.length > 1 ? "s" : ""} not found in the sources (highlighted)</span>`
        : `<span class="guard ok"><i class="gi ok"></i>Every number traced to a source</span>`);
    return `<div class="amsg bot${m.done ? "" : " streaming"}${m.error ? " err" : ""}" data-i="${idx}">
      ${(m.scenarios || []).map(scenCardHTML).join("")}
      <div class="md">${m.content ? md(m.content, bad) : (m.done ? "" : `<span class="typing" aria-label="Thinking"><i></i><i></i><i></i></span>`)}</div>
      ${m.done ? `${srcList(m)}<div class="ameta">${guardTxt}${m.model ? `<span class="mdl">${esc(m.model)}</span>` : ""}${m.content ? `<button type="button" class="link copy" data-copy="${idx}">Copy</button>` : ""}</div>${m.note ? `<p class="hint">${esc(m.note)}</p>` : ""}` : ""}
    </div>`;
  }
  function renderAsst() {
    const log = $("#asstLog");
    if (!A.msgs.length) {
      const st = (A.meta && A.meta.starters) || [];
      log.innerHTML = `<div class="asst-empty"><h3>Ask about this project</h3>
        <p>I answer from the model's live results for your inputs and from the project's own files (assumptions and their sources, the engine notes, the feasibility checklist, the case-study gap map, the questions for the doctor). I can also re-run the model for a what-if. Every number comes with its source.</p>
        <div class="starters">${st.map((q) => `<button type="button" data-q="${esc(q)}">${esc(q)}</button>`).join("")}</div></div>`;
      return;
    }
    log.innerHTML = A.msgs.map(msgHTML).join("");
    log.scrollTop = log.scrollHeight;
  }
  let rafPending = false;
  function paintLast() {
    if (rafPending) return; rafPending = true;
    requestAnimationFrame(() => {
      rafPending = false;
      const i = A.msgs.length - 1, el = $(`#asstLog .amsg[data-i="${i}"]`), log = $("#asstLog");
      const stick = log.scrollHeight - log.scrollTop - log.clientHeight < 80;
      if (el) el.outerHTML = msgHTML(A.msgs[i], i); else renderAsst();
      if (stick) log.scrollTop = log.scrollHeight;
    });
  }
  function syncAsstCtx() {
    const el = $("#asstCtx"); if (!el || !S.cfg) return;
    const r = S.res;
    el.innerHTML = `Using your current inputs: <b>${esc(siteShort(S.cfg.site))}</b> · ${tpy(S.cfg.capacity_tpa)}/yr · weather ${esc(S.cfg.year)}` +
      (r ? ` · cost ${fmt(r.lcox)} USD/t` : "") + (Object.keys(S.cfg.overrides || {}).length ? ` · ${Object.keys(S.cfg.overrides).length} changed input${Object.keys(S.cfg.overrides).length > 1 ? "s" : ""}` : "");
  }
  function setSend(busy) {
    A.busy = busy;
    const b = $("#asstSend"); b.textContent = busy ? "Stop" : "Send"; b.classList.toggle("stop", busy);
    b.setAttribute("aria-label", busy ? "Stop the answer" : "Send the message");
  }
  async function sendAsst(q) {
    q = String(q || "").trim(); if (!q || A.busy) return;
    openAsst();
    A.msgs.push({ role: "user", content: q.slice(0, 1000) });
    const m = { role: "assistant", content: "", sources: [], scenarios: [], done: false };
    A.msgs.push(m); renderAsst(); setSend(true);
    const history = A.msgs.filter((x) => x !== m && x.content && !x.error).map((x) => ({ role: x.role, content: x.content }));
    A.ctrl = new AbortController();
    try {
      const resp = await fetch("api/assistant", { method: "POST", headers: { "Content-Type": "application/json" }, signal: A.ctrl.signal,
        body: JSON.stringify({ config: JSON.parse(cfgKey()), messages: history }) });
      if (!resp.ok) { const d = await resp.json().catch(() => ({})); const e = new Error(d.detail || ("HTTP " + resp.status)); e.status = resp.status; throw e; }
      const rd = resp.body.getReader(), dec = new TextDecoder();
      let buf = "";
      const handle = (ev) => {
        if (ev.t === "meta") { m.sources = ev.sources || []; m.model = ev.model; }
        else if (ev.t === "delta") m.content += ev.text;
        else if (ev.t === "reset") { m.content = ""; m.scenarios = []; }
        else if (ev.t === "scenario") m.scenarios.push(ev.data);
        else if (ev.t === "done") { m.done = true; m.unverified = ev.unverified || []; m.source = ev.source; m.model = ev.model || null; m.note = ev.note || null; }
        else if (ev.t === "error") { m.content += (m.content ? "\n\n" : "") + ev.message; m.error = true; }
        paintLast();
      };
      for (;;) {
        const { value, done } = await rd.read();
        if (value) buf += dec.decode(value, { stream: true });
        let nl;
        while ((nl = buf.indexOf("\n")) >= 0) { const line = buf.slice(0, nl).trim(); buf = buf.slice(nl + 1); if (line) { try { handle(JSON.parse(line)); } catch (e) { /* partial line */ } } }
        if (done) break;
      }
      if (!m.done) { m.done = true; m.note = "The answer was cut off. Try again."; }
    } catch (err) {
      m.done = true;
      if (err.name === "AbortError") m.note = "Stopped.";
      else { m.error = true; m.content = m.content || (err.status === 429 ? "AI call limit reached. The calculator still works; try the assistant again later." : "Could not reach the assistant: " + err.message); }
    } finally {
      A.ctrl = null; setSend(false); paintLast(); saveChat();
    }
  }
  function openAsst(focus) {
    if (A.open) { if (focus) $("#asstInput").focus(); return; }
    A.open = true; $("#asst").hidden = false; $("#asstScrim").hidden = !isNarrow();
    document.body.classList.add("asst-open");
    $("#askBtn").setAttribute("aria-expanded", "true");
    syncAsstCtx(); renderAsst();
    requestAnimationFrame(() => $("#asst").classList.add("in"));
    if (focus) setTimeout(() => $("#asstInput").focus(), 60);
  }
  function closeAsst() {
    if (!A.open) return;
    A.open = false; $("#asst").classList.remove("in"); $("#asst").hidden = true; $("#asstScrim").hidden = true;
    document.body.classList.remove("asst-open");
    $("#askBtn").setAttribute("aria-expanded", "false"); $("#askBtn").focus();
  }
  async function copyText(t) {
    try { await navigator.clipboard.writeText(t); return true; } catch (e) {
      const ta = document.createElement("textarea"); ta.value = t; ta.style.position = "fixed"; ta.style.opacity = "0"; document.body.appendChild(ta); ta.select();
      let ok = false; try { ok = document.execCommand("copy"); } catch (e2) { ok = false; } ta.remove(); return ok;
    }
  }
  function bindAssistant() {
    A.msgs = loadChat().filter((m) => m && (m.role === "user" || m.role === "assistant") && typeof m.content === "string").map((m) => ({ ...m, done: true }));
    api("api/assistant/meta").then((meta) => {
      A.meta = meta;
      const on = meta.mode === "llm";
      $("#asstMode").textContent = on ? `AI on · ${meta.model}` : "AI off · built-in rules + file search";
      $("#asstMode").classList.toggle("off", !on);
      $("#askMode").textContent = on ? "AI on" : "AI off: built-in rules";
      if (A.open && !A.msgs.length) renderAsst();
    }).catch(() => { $("#asstMode").textContent = "assistant unavailable"; });
    $("#askBtn").addEventListener("click", () => A.open ? closeAsst() : openAsst(true));
    $("#askOpen").addEventListener("click", () => openAsst(true));
    $("#suggest").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) sendAsst(b.dataset.q || b.textContent); });
    $("#asstClose").addEventListener("click", closeAsst);
    $("#asstScrim").addEventListener("click", closeAsst);
    $("#asstClear").addEventListener("click", () => { if (A.ctrl) A.ctrl.abort(); A.msgs = []; saveChat(); renderAsst(); $("#asstInput").focus(); });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && A.open && !document.querySelector("#tip:not([hidden])")) closeAsst(); });
    const inp = $("#asstInput");
    const grow = () => { inp.style.height = "auto"; inp.style.height = Math.min(160, inp.scrollHeight) + "px"; };
    inp.addEventListener("input", grow);
    inp.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("#asstForm").requestSubmit(); } });
    $("#asstForm").addEventListener("submit", (e) => {
      e.preventDefault();
      if (A.busy) { if (A.ctrl) A.ctrl.abort(); return; }
      const q = inp.value; inp.value = ""; grow(); sendAsst(q);
    });
    $("#asstLog").addEventListener("click", async (e) => {
      const st = e.target.closest(".starters button"); if (st) { sendAsst(st.dataset.q); return; }
      const cp = e.target.closest("[data-copy]");
      if (cp) { const ok = await copyText(A.msgs[+cp.dataset.copy].content); cp.textContent = ok ? "Copied" : "Copy failed"; setTimeout(() => { cp.textContent = "Copy"; }, 1400); return; }
      const use = e.target.closest("[data-use]");
      if (use) { const mi = +use.closest(".amsg").dataset.i, w = use.closest(".scen").dataset.w; const s = (A.msgs[mi].scenarios || []).find((x) => (x.tag || "") === w) || (A.msgs[mi].scenarios || [])[0];
        if (s) { useScenario(s); use.textContent = "Loaded: the answer bar shows it"; } return; }
      const c = e.target.closest(".cite");
      if (c) {
        const msg = c.closest(".amsg"), tag = c.dataset.tag;
        if (tag[0] === "W") { const card = msg.querySelector(`.scen[data-w="${tag}"]`); if (card) { card.scrollIntoView({ block: "nearest", behavior: "smooth" }); card.classList.add("flash"); setTimeout(() => card.classList.remove("flash"), 900); return; } }
        const d = msg.querySelector("details.srcs"); if (!d) return;
        d.open = true; $$("li", d).forEach((li) => li.classList.toggle("hl", li.dataset.tag === tag));
        const li = d.querySelector(`li[data-tag="${tag}"]`); if (li) li.scrollIntoView({ block: "nearest", behavior: "smooth" });
      }
    });
    window.addEventListener("resize", () => { if (A.open) $("#asstScrim").hidden = !isNarrow(); });
  }

  // ------------------------------------------------------------------ sections (§01 to §05), map, theme
  const isNarrow = () => window.matchMedia("(max-width: 760px)").matches;
  function setBarH() { document.documentElement.style.setProperty("--bar-h", $("#top").offsetHeight + "px"); }
  function showView(n, opt = {}) {
    n = Math.max(1, Math.min(5, +n || 1));
    const was = S.view; S.view = n;
    $$(".view").forEach((v) => { v.hidden = +v.dataset.view !== n; });
    $$("#stepper a, #mobsteps a").forEach((a) => a.toggleAttribute("aria-current", +a.dataset.view === n));
    $("#slim").classList.toggle("on", n !== 1 && !!S.res);
    if (location.hash !== "#s" + n) history.replaceState(null, "", "#s" + n);
    if (n === 1) {
      ensureMap();
      if (S.map) { S.map.resize(); if (S.flownTo !== S.cfg.site && was !== 1) { S.map.select(S.cfg.site, true); S.flownTo = S.cfg.site; } }
    }
    hideTip();
    drawCharts();
    if (opt.scroll !== false) window.scrollTo({ top: 0, behavior: "auto" });
  }
  function ensureMap() {
    if (S.map || !window.SiteMap) return;
    S.map = window.SiteMap($("#map"), {
      isMobile: () => window.innerWidth < 1100,
      onSelect: (id) => chooseSite(id, true),
      setMode: (t) => { const m = $("#mapMode"); m.hidden = !t; m.textContent = t; },
      setAttrib: (h) => { $("#attrib").innerHTML = h; },
    });
    S.flownTo = null;
    renderSites();
  }
  const isLight = () => document.documentElement.dataset.theme === "light";
  function syncThemeBtn() { const l = isLight(); $("#themeBtn").textContent = l ? "Dark" : "Light"; $("#themeBtn").setAttribute("aria-label", l ? "Switch to dark pages" : "Switch to light pages"); }
  function bindChrome() {
    setBarH();
    const nav = (e) => { const a = e.target.closest("a[data-view]"); if (!a) return; e.preventDefault(); showView(a.dataset.view); };
    $("#stepper").addEventListener("click", nav); $("#mobsteps").addEventListener("click", nav); $("#slim").addEventListener("click", nav);
    window.addEventListener("hashchange", () => { const m = /^#s([1-5])$/.exec(location.hash); if (m && +m[1] !== S.view) showView(m[1]); });
    $("#mapOver").addEventListener("click", () => { if (S.map) S.map.overview(); });
    $("#toBase").addEventListener("click", () => { S.cfg = JSON.parse(S.baseCfg); S.dcIn = {}; if (proc()) buildProcess(); syncInputs(); renderSites(); run(); });
    $("#setBase").addEventListener("click", () => { S.base = S.res; S.baseCfg = cfgKey(); renderAnswer(); });
    $("#ansRetry").addEventListener("click", () => { if (!S.meta) boot(); else runNow(); });
    syncThemeBtn();
    $("#themeBtn").addEventListener("click", () => {
      if (isLight()) delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = "light";
      try { localStorage.setItem("fdesk-theme", isLight() ? "light" : "dark"); } catch (e) { /* storage blocked */ }
      syncThemeBtn(); drawCharts();
    });
    $("#glossList").innerHTML = Object.values(GLOSS).sort((a, b) => a[0].localeCompare(b[0])).map(([t, d]) => `<dt>${esc(t)}</dt><dd>${esc(d)}</dd>`).join("");
    $("#glossCount").textContent = Object.keys(GLOSS).length + " terms";
  }

  // "How to use" strip on section 01: shown until the visitor hides it (remembered per browser)
  function bindHowto() {
    const el = $("#howto"); if (!el) return;
    try { if (localStorage.getItem("fdesk-howto") === "hidden") el.hidden = true; } catch (e) {}
    $("#howtoClose").addEventListener("click", () => { el.hidden = true; try { localStorage.setItem("fdesk-howto", "hidden"); } catch (e) {} });
  }

  // ------------------------------------------------------------------ boot
  let chromeBound = false;
  async function boot() {
    if (!chromeBound) { bindChrome(); bindTips(); bindHowto(); chromeBound = true; }
    try { S.meta = await api("api/meta"); }
    catch (err) {
      $("#runline").className = "runline err"; $("#runline").textContent = "Cannot reach the calculator. Is the server running? (" + err.message + ")";
      $("#ansErrMsg").textContent = "Cannot reach the calculator. Is the server running? (" + err.message + ")"; $("#ansErr").hidden = false;
      return;
    }
    // ammonia only: the API's hidden "preview" products (green hydrogen) are deliberately not merged in
    S.cfg = defaultCfg();
    buildStatic(); buildProcess(); bindEcon(); syncInputs(); bindDC(); bindSM(); bindSim(); bindMarr(); bindCharts();
    const m = /^#s([1-5])$/.exec(location.hash);
    showView(m ? m[1] : 1, { scroll: false });
    runNow();
    $("#genReport").addEventListener("click", genReport);
    bindAssistant();
  }
  boot();
})();
