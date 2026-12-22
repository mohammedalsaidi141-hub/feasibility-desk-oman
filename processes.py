# -*- coding: utf-8 -*-
"""Process registry. A process = which blocks of the chain run + what the product is.

Adding a process (e.g. green methanol) means: a new entry here, its extra parameters in
assumptions.json, and (if it needs a new block) a branch in engine.dispatch/economics.
"""

PROCESSES = {
    "green_ammonia": {
        "id": "green_ammonia",
        "label": "Green ammonia (PV + wind -> alkaline electrolysis -> flexible Haber-Bosch)",
        "product": "NH3",
        "unit": "USD/t NH3",
        "synthesis": True,
        "product_per_t_h2": lambda a: 1.0 / a["synthesis.h2_t_per_t_nh3"],
        "benchmark": "green_ammonia",
        "sensitivity": [
            ("pv.capex_usd_per_kw", "PV capex"),
            ("wind.capex_usd_per_kw", "Wind capex"),
            ("electrolyser.capex_usd_per_kw", "Electrolyser capex"),
            ("electrolyser.kwh_per_kg_h2", "Electrolyser energy use"),
            ("synthesis.capex_usd_per_tpa", "Synthesis capex"),
            ("storage.h2_buffer_usd_per_kg", "H2 buffer cost"),
            ("synthesis.min_load_frac", "Loop minimum load"),
            ("plant.wacc", "WACC"),
        ],
    },
    "green_hydrogen": {
        "id": "green_hydrogen",
        "label": "Green hydrogen at the electrolyser outlet (no synthesis, no storage)",
        "product": "H2",
        "unit": "USD/t H2",
        "synthesis": False,
        "product_per_t_h2": lambda a: 1.0,
        "benchmark": "green_hydrogen",
        "sensitivity": [
            ("pv.capex_usd_per_kw", "PV capex"),
            ("wind.capex_usd_per_kw", "Wind capex"),
            ("electrolyser.capex_usd_per_kw", "Electrolyser capex"),
            ("electrolyser.kwh_per_kg_h2", "Electrolyser energy use"),
            ("plant.wacc", "WACC"),
        ],
    },
}
