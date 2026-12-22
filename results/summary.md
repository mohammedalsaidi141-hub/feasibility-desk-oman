# green_ammonia in Oman - site screening (engine 0.2.0)

NASA POWER hourly 2023, 8760 h; night power for the loop: **battery**; wind scaled to Global Wind Atlas where available.

| Rank | Site | LCOx USD/t NH3 | PV MW/GW EL | Wind MW/GW EL | Battery MWh | H2 buffer t | EL CF | Loop CF | Curtailed | Verdict |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | Thumrait (Dhofar, inland) | 1050 | 1550 | 1400 | 212 | 1313 | 80% | 83% | 16% | pass |
| 2 | Duqm (Al Wusta) | 1326 | 1750 | 1700 | 259 | 3248 | 76% | 80% | 26% | pass |
| 3 | Masirah Island | 1489 | 2050 | 2000 | 266 | 4027 | 76% | 80% | 33% | above_band |
| 4 | Salalah (Dhofar) | 1753 | 2400 | 200 | 1355 | 921 | 39% | 58% | 22% | above_band |

Night-power option (same sites, re-optimised):

| Site | battery | ideal | grid |
|---|---|---|---|
| Thumrait (Dhofar, inland) | 1050 | 1062 | 1038 |
| Duqm (Al Wusta) | 1326 | 1331 | 1310 |
| Masirah Island | 1489 | 1490 | 1471 |
| Salalah (Dhofar) | 1753 | 1585 | 1542 |

Inter-annual spread (optimum re-found each year):

| Site | 2019 | 2020 | 2021 | 2022 | 2023 |
|---|---|---|---|---|---|
| Thumrait (Dhofar, inland) | 1084 | 1087 | 1118 | 1073 | 1050 |
| Duqm (Al Wusta) | 1297 | 1268 | 1349 | 1349 | 1326 |
| Masirah Island | 1431 | 1393 | 1507 | 1514 | 1489 |
| Salalah (Dhofar) | 1670 | 1702 | 1694 | 1810 | 1753 |

## Thumrait (Dhofar, inland)

Cost breakdown (USD/t NH3): PV 169, Wind 259, Electrolyser 323, Synthesis 107, H2 buffer 97, Battery 11, Electrolyser stacks 80, Water 4
Output per GW electrolyser: 741,461 t/yr; capex USD 6.23 bn; wind mean at 100 m used 8.38 m/s (NASA 6.87, scale 1.2198)

Sensitivity (+/-20%, fixed design):

- Electrolyser energy use: 891 to 1211
- WACC: 957 to 1148
- Electrolyser capex: 969 to 1130
- Wind capex: 1011 to 1089
- PV capex: 1020 to 1080
- Loop minimum load: 1025 to 1077
- Synthesis capex: 1028 to 1071
- H2 buffer cost: 1030 to 1069

## Duqm (Al Wusta)

Cost breakdown (USD/t NH3): PV 199, Wind 328, Electrolyser 337, Synthesis 111, H2 buffer 251, Battery 14, Electrolyser stacks 81, Water 4
Output per GW electrolyser: 709,468 t/yr; capex USD 7.71 bn; wind mean at 100 m used 7.89 m/s (NASA 7.056, scale 1.1182)

Sensitivity (+/-20%, fixed design):

- Electrolyser energy use: 1147 to 1508
- WACC: 1205 to 1453
- Electrolyser capex: 1242 to 1410
- Loop minimum load: 1265 to 1394
- H2 buffer cost: 1276 to 1376
- Wind capex: 1276 to 1376
- PV capex: 1291 to 1361
- Synthesis capex: 1304 to 1348

## Masirah Island

Cost breakdown (USD/t NH3): PV 235, Wind 389, Electrolyser 340, Synthesis 111, H2 buffer 314, Battery 15, Electrolyser stacks 81, Water 4
Output per GW electrolyser: 704,314 t/yr; capex USD 8.69 bn; wind mean at 100 m used 7.55 m/s (NASA 7.2, scale 1.0486)

Sensitivity (+/-20%, fixed design):

- Electrolyser energy use: 1290 to 1689
- WACC: 1351 to 1633
- Electrolyser capex: 1404 to 1573
- Loop minimum load: 1414 to 1567
- H2 buffer cost: 1426 to 1551
- Wind capex: 1430 to 1548
- PV capex: 1447 to 1530
- Synthesis capex: 1466 to 1511

## Salalah (Dhofar)

Cost breakdown (USD/t NH3): PV 531, Wind 75, Electrolyser 655, Synthesis 153, H2 buffer 138, Battery 147, Electrolyser stacks 50, Water 4
Output per GW electrolyser: 365,348 t/yr; capex USD 5.43 bn; wind mean at 100 m used 3.7 m/s (NASA 5.999, scale 0.6168)

Sensitivity (+/-20%, fixed design):

- Electrolyser energy use: 1528 to 1985
- WACC: 1588 to 1926
- Electrolyser capex: 1611 to 1894
- PV capex: 1659 to 1846
- Loop minimum load: 1706 to 1796
- Synthesis capex: 1722 to 1783
- H2 buffer cost: 1725 to 1780
- Wind capex: 1741 to 1764

**Flagged (unsourced) inputs (5):** electrolyser.stack_replacement_frac, plant.wind_shear_alpha, pv.tracker_max_deg, storage.h2_buffer_opex_frac, storage.h2_buffer_usd_per_kg

Limitations: one weather year per run (see inter-annual table); NASA POWER is ~0.5 deg reanalysis (Salalah and Thumrait share a solar cell); no ramp limits on the loop; no export logistics; no electrolyser efficiency degradation; synthesis loop sized for full H2 conversion.

Figures: figures\fig_monthly_h2.png, figures\fig_cost_waterfall.png, figures\fig_tornado.png, figures\fig_site_comparison.png, figures\fig_dispatch_week.png
