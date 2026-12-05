# Phase 2 & 3 Pipeline Summary: Home Ledger ("The Silent Fleet")

**Execution Date:** 2026-12-05  
**Script:** `pipeline.py` (completed in `31.21s`; all inline assertions passed)  
**Generated Artifacts (`data/`):**
- `data/cards.parquet` (`54` rows, `47,421` bytes)
- `data/call_list.csv` (`15` ranked rows + scripts, `7,912` bytes)
- `data/area_summary.csv` (`12` area rows + verdict, `4,676` bytes)
- `data/demo_traces.parquet` (`2,199,668` raw-vs-clean rows across `21` target units, `49,433,904` bytes)
- `data/fix_log.json` (`3,428` bytes)

---

## 1. `data/fix_log.json` Summary & Cohort Hunch Test

### 1.1 Ingestion, Cleaning & Sign Verification
| Metric | Exact Count / Value |
|---|---:|
| Total Fleet Units | `54` (`42` `fw 2.x`, `12` `fw 1.x` rescued) |
| `fw 1.x` Units Rescued | `SV-0001`, `SV-0006`, `SV-0016`, `SV-0020`, `SV-0022`, `SV-0023`, `SV-0029`, `SV-0032`, `SV-0033`, `SV-0036`, `SV-0046`, `SV-0048` |
| Raw Rows Loaded | `5,658,105` (`4,401,170` `fw 2.x` + `1,256,935` `fw 1.x`) |
| Clean Rows Final | `5,650,471` |
| Epoch-Reset Rows Excluded (`< 2025-05-01` or `> 2026-04-30`) | `240` (`SV-0054`: `2000-01-01` timestamps) |
| Out-of-Order Devices Sorted | `14` (`12/12` `fw 1.x`, `2/42` `fw 2.x`: `SV-0015`, `SV-0054`) |
| Duplicates Dropped `(device_id, timestamp)` | `7,394` total (`5,812` in `2.x`: `5,804` exact + `8` conflicting in `SV-0015`; `1,582` exact in `1.x`) |
| Sentinel Outliers Flagged & Masked (`soc > 100` / `< 0`) | `86` (`20` in `1.x`, `66` in `2.x` — all `255.0` sentinels) |
| Sentinel Outliers Flagged & Masked (`temp < -5°C` / `> 75°C`) | `113` (`30` in `1.x` `-40°F`, `83` in `2.x` `-40°C`) |
| Sentinel Voltage Outliers Flagged (`< 0` / `> 320V`) | `0` |
| Undocumented `1.x` `err` Codes Preserved | `E_UNDOC_33`: `118` rows; `E_UNDOC_17`: `117` rows |
| Current Sign Agreement (`fw 2.x` & `fw 1.x` post-negation) | `100.00%` (`discharging` -> `+A`, `charging` -> `-A`) |

### 1.2 Part 2 Diagnosis Breakdown (All `54` Fleet Units)
| `primary_diagnosis` | Units (`n`) | `call_type` |
|---|---:|---|
| No clear signature | 17 | `None` |
| Thermal / Cell Wear Risk | 13 | `Protect` |
| Overload Trip | 9 | `Fix` |
| Early Backup Cutoff | 7 | `Fix` (6) / `Advise` (1) |
| 11 AM Full / Solar Waste | 5 | `Advise` |
| Solar Bill Mismatch — Stale/Blank Setting | 3 | `Fix` |

*(Fleet `call_type` totals: `Fix` = `18`, `None` = `17`, `Protect` = `13`, `Advise` = `6`.)*

### 1.3 Technician Hunch Test (`scipy.stats.spearmanr` vs `soh_slope_per_yr`, LFP Cohorts)
Note: `lead_acid` (`25` units) has `100%` null `battery_soh_pct` and `cell_imbalance_mv`; `grid_tie_solar` (`4` units) has no battery. Hunch test runs on LFP units (`n=14` in `Helios 3750` and `n=25` pooled LFP).

| Cohort (`n`) | Exposure Metric | `n_valid` | Spearman $\rho$ | $p$-value | Interpretation |
|---|---|---:|---:|---:|---|
| `Suryavolt Helios 3750` (`lfp`, `n=14`) | `imbalance_p90_mv` | 14 | **`-0.5330`** | **`0.0497`** | Significant: higher cell imbalance associates with faster SOH decline |
| `Suryavolt Helios 3750` (`lfp`, `n=14`) | `deep_discharge_pct` | 14 | `-0.3068` | `0.2859` | Negative direction, not statistically significant at $n=14$ |
| `Suryavolt Helios 3750` (`lfp`, `n=14`) | `hot_hours` | 14 | `-0.1988` | `0.4957` | Weak negative direction, not statistically significant |
| Pooled `lfp` (`n=25`) | `imbalance_p90_mv` | 25 | **`-0.4485`** | **`0.0245`** | Significant: cell voltage spread consistently tracks faster SOH loss |
| Pooled `lfp` (`n=25`) | `hot_hours` | 25 | `-0.3037` | `0.1400` | Moderate negative trend, $p = 0.14$ |
| Pooled `lfp` (`n=25`) | `deep_discharge_pct` | 25 | `-0.2456` | `0.2367` | Weak negative trend, $p = 0.24$ |

---

## 2. Top 15 Call List (`data/call_list.csv`)

*(All 15 rows carry tailored plain-English `customer_script` strings in `data/call_list.csv`.)*

| Rank | `device_id` | `area` | `model` | `call_type` | `primary_diagnosis` | `severity_score` | `evidence_summary` |
|---:|---|---|---|---|---|---:|---|
| 1 | `SV-0019` | Whitefield | Suryavolt Helios 3750 | `Protect` | Thermal / Cell Wear Risk | 130.69 | `E01=4, E03=183, pv_curtail=1632h, soh_slope=-6.7%/yr, deep_dsg=48.6%` |
| 2 | `SV-0044` | Electronic City Phase 1 | Suryavolt Helios 1800 | `Protect` | Thermal / Cell Wear Risk | 127.75 | `E01=1539, E03=261, soh_slope=-7.8%/yr, deep_dsg=64.4%` |
| 3 | `SV-0013` | Kadugodi | Suryavolt Helios 3750 | `Protect` | Thermal / Cell Wear Risk | 125.90 | `E01=5, E03=86, pv_curtail=1631h, soh_slope=-6.6%/yr, deep_dsg=49.3%` |
| 4 | `SV-0038` | Kengeri | Suryavolt Helios 1800 | `Protect` | Thermal / Cell Wear Risk | 123.23 | `E01=3, E03=108, pv_curtail=1240h, soh_slope=-7.1%/yr, deep_dsg=53.5%` |
| 5 | `SV-0017` | Marathahalli | Suryavolt Helios 1800 | `Protect` | Thermal / Cell Wear Risk | 118.54 | `E01=3, E03=22, pv_curtail=1180h, soh_slope=-7.3%/yr, deep_dsg=53.4%` |
| 6 | `SV-0004` | Sarjapur Road | Suryavolt Helios 3750 | `Protect` | Thermal / Cell Wear Risk | 112.63 | `E01=4, E03=6, E04=3925, pv_curtail=1569h, deep_dsg=49.8%` |
| 7 | `SV-0054` | Whitefield | Suryavolt Helios 2750 | `Fix` | Early Backup Cutoff | 105.99 | `E01=689, E03=409, E04=4398, deep_dsg=65.1%` |
| 8 | `SV-0043` | Peenya Industrial Area | Suryavolt Helios 3750 | `Fix` | Early Backup Cutoff | 104.59 | `E01=6472, E03=645, high_load=11.2%, deep_dsg=84.3%` |
| 9 | `SV-0014` | Indiranagar | Suryavolt Helios 3750 | `Protect` | Thermal / Cell Wear Risk | 97.98 | `E01=146, pv_curtail=459h, soh_slope=-6.3%/yr, deep_dsg=47.1%` |
| 10 | `SV-0007` | Marathahalli | Suryavolt Helios 2750 | `Protect` | Thermal / Cell Wear Risk | 94.19 | `E01=743, E03=30, soh_slope=-5.4%/yr, deep_dsg=63.0%` |
| 11 | `SV-0030` | Koramangala | Suryavolt Helios 3750 | `Fix` | Overload Trip | 88.07 | `E01=6403, E03=13, high_load=11.6%, deep_dsg=77.6%` |
| 12 | `SV-0002` | Koramangala | Suryavolt Helios 3750 | `Fix` | Solar Bill Mismatch — Stale/Blank Setting | 83.08 | `E01=3, daytime_bypass=2067kWh (yield=0.01, prio=solar_first)` |
| 13 | `SV-0023` | Kadugodi | Suryavolt Helios 1800 | `Fix` | Early Backup Cutoff | 70.15 | `E01=1176, E03=137, E_UNDOC=84, deep_dsg=73.8%` |
| 14 | `SV-0035` | BTM Layout | Suryavolt Helios 3750 | `Protect` | Thermal / Cell Wear Risk | 66.31 | `E01=3, E04=2936, pv_curtail=836h` |
| 15 | `SV-0015` | Marathahalli | Suryavolt Aria Connect 1650 | `Protect` | Thermal / Cell Wear Risk | 66.31 | `E01=3111, high_load=5.1%, hot=341h` |

---

## 3. Part 3 Area Ranking & Market Verdict (`data/area_summary.csv`)

- **Kruskal-Wallis Market Tests (Device Telemetry Only):**
  - Across `12` `area`s (`n = 3..7`): `outage_hours_total` **$H = 52.56, p = 2.16 \times 10^{-7}$**; `low_volt_sag_pct` **$H = 52.72, p = 2.01 \times 10^{-7}$**.
  - Across `5` `area_type`s (`n = 4..16`): `outage_hours_total` **$H = 17.75, p = 0.00138$**.
- **`market_verdict`:** **Multiple distinct micro-markets** (`57.2x` spread in median annual outage hours, `3.08 hrs/yr` in Indiranagar vs `176.12 hrs/yr` in Peenya Industrial Area; note all `12` individual areas are tagged `Thin Sample (n<8)`).

| Rank | `area` | `n` | `area_type` | Mix (`UPS/Hyb/GT`) | Med Outage (hrs) | Med Sag % | Med High-Load % | Med Solar Yield | `sample_flag` | Recommended SKU Play |
|---:|---|---:|---|---|---:|---:|---:|---:|---|---|
| 1 | Peenya Industrial Area | 6 | Commercial | `4 / 2 / 0` | 176.12 | 0.18% | 2.70% | 3.85 | `Thin Sample (n<8)` | `HELIOS-3750` + `BAT-LFP-48-100` |
| 2 | Whitefield | 7 | IT Corridor | `3 / 3 / 1` | 125.17 | 0.16% | 1.08% | 3.12 | `Thin Sample (n<8)` | `HELIOS-3750` + `BAT-LFP-48-100` |
| 3 | Electronic City Phase 1 | 5 | IT Corridor | `2 / 3 / 0` | 84.67 | 0.13% | 0.00% | 2.50 | `Thin Sample (n<8)` | `HELIOS-2750` + `BAT-LFP-24-100` / `ARIA-PRO-1100` |
| 4 | Kengeri | 4 | Semi-Urban | `2 / 2 / 0` | 41.38 | 0.13% | 0.00% | 3.24 | `Thin Sample (n<8)` | `HELIOS-2750` + `BAT-LFP-24-100` / `ARIA-PRO-1100` |
| 5 | Yelahanka | 4 | Residential | `2 / 2 / 0` | 37.92 | 0.09% | 0.03% | 1.30 | `Thin Sample (n<8)` | `HELIOS-2750` + `BAT-LFP-24-100` + `PV-KIT-1KW` |
| 6 | Kadugodi | 4 | Residential | `2 / 2 / 0` | 52.75 | 0.05% | 1.01% | 2.95 | `Thin Sample (n<8)` | `HELIOS-2750` + `BAT-LFP-24-100` + `PV-KIT-1KW` |
| 7 | Marathahalli | 3 | Mixed | `1 / 2 / 0` | 21.83 | 0.07% | 2.26% | 3.15 | `Thin Sample (n<8)` | `ARIA-PRO-1000` + `BAT-TUB-150` / `HELIOS-GT-3K` |
| 8 | Koramangala | 5 | Commercial | `2 / 2 / 1` | 18.83 | 0.07% | 2.55% | 4.04 | `Thin Sample (n<8)` | `HELIOS-GT-3K` + `PV-KIT-1KW`; `SVC-CONFIG` |
| 9 | BTM Layout | 4 | Residential | `2 / 2 / 0` | 26.50 | 0.05% | 0.00% | 3.32 | `Thin Sample (n<8)` | `HELIOS-GT-3K` + `PV-KIT-1KW`; `SVC-CONFIG` |
| 10 | Jayanagar | 4 | Residential | `1 / 2 / 1` | 9.66 | 0.04% | 0.00% | 4.09 | `Thin Sample (n<8)` | `HELIOS-GT-3K` / `HELIOS-GT-5K` + `PV-KIT-1KW` |
| 11 | Sarjapur Road | 4 | Mixed | `2 / 2 / 0` | 14.34 | 0.01% | 0.00% | 2.14 | `Thin Sample (n<8)` | `ARIA-PRO-1000` + `BAT-TUB-150` / `HELIOS-GT-3K` |
| 12 | Indiranagar | 4 | Commercial | `2 / 1 / 1` | 3.08 | 0.02% | 0.00% | 3.66 | `Thin Sample (n<8)` | `HELIOS-GT-3K` / `HELIOS-GT-5K` + `PV-KIT-1KW` |

---

## 4. Detailed Cards for #1 Part 3 Area (`Peenya Industrial Area`, `n=6`) — Part 4 Candidate Selection

| `device_id` | `fw` | `system_type` | `model` | `rated_w` | `pv_wp` | `usable_kwh` | `outage_hrs` (`eps` / `p90`) | `avg_load_w` (`p95`) | `monthly_load_kwh` | `high_load_%` | `solar_yield` | `hot_hrs` | `deep_dsg_%` | `soh_slope` | `primary_diagnosis` |
|---|---|---|---|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---|
| `SV-0006` | `1.x` | `home_ups` | Aria Max 1600 | 1120 | 0 | 1.20 | `187.17` (`283` / `1.33h`) | `413` (`667`) | 300.77 | 0.01% | `NaN` | 23.5 | 0.07% | `NaN` | `No clear signature` |
| `SV-0012` | `2.x` | `solar_hybrid` | Helios 8750 | 7000 | 5000 | 12.24 | `171.33` (`266` / `1.33h`) | `792` (`1711`) | 574.20 | 0.00% | 3.60 | 0.0 | 17.61% | -3.74 | `Early Backup Cutoff` |
| `SV-0036` | `1.x` | `home_ups` | Aria 1100 | 760 | 0 | 0.96 | `173.50` (`264` / `1.33h`) | `302` (`744`) | 219.78 | 6.53% | `NaN` | 452.0 | 0.18% | `NaN` | `Thermal / Cell Wear Risk` |
| `SV-0043` | `2.x` | `solar_hybrid` | Helios 3750 | 3000 | 2000 | 4.86 | `177.42` (`266` / `1.33h`) | `1077` (`3175`) | 783.47 | 11.24% | 4.10 | 2.3 | 84.34% | -3.46 | `Early Backup Cutoff` |
| `SV-0049` | `2.x` | `home_ups` | Aria Pro 1100 | 880 | 0 | 1.44 | `183.92` (`271` / `1.42h`) | `290` (`770`) | 210.78 | 5.39% | `NaN` | 132.3 | 0.03% | `NaN` | `Overload Trip` |
| `SV-0050` | `2.x` | `home_ups` | Aria Pro 2250 | 1800 | 0 | 1.80 | `174.83` (`276` / `1.33h`) | `223` (`391`) | 162.30 | 0.00% | `NaN` | 0.0 | 0.00% | `NaN` | `Overload Trip` (`E01=2`) |

### Recommended Contrasting Part 4 Demo Households (for `advisor.py` & `app.py`)
1. **`SV-0050` (`Peenya Industrial Area`, `home_ups`, Aria Pro 2250, `1.80 kWh`):** `avg_load = 223 W`, `p95_load = 391 W`, `0.00%` deep discharge, `1.80 kWh / 0.223 kW = 8.1 hrs` cover vs `1.33 hr` p90 outage -> demonstrates **"Buy Nothing"** (or solar-only if high monthly bill & roof).
2. **`SV-0006` (`Peenya Industrial Area`, `1.x` `home_ups`, Aria Max 1600, `1.20 kWh`) or `SV-0036` (`1.x` `home_ups`, Aria 1100, `0.96 kWh`, `452` hot hrs, `p95 = 744 W`):** Demonstrates **`1.x` rescued unit** where adding rooftop solar (`Add Rooftop Solar`) or resizing (`Resize Battery/Inverter`) pays off depending on bill/roof/never-off load.
3. **`SV-0043` (`Peenya Industrial Area`, `2.x` `solar_hybrid`, Helios 3750, `4.86 kWh`, `783.5 kWh/mo`, `84.3%` deep discharge, `p95 = 3,175 W`):** Demonstrates **undersized hybrid/battery** needing `Resize / Upgrade Hybrid` (`HELIOS-8750` + `BAT-LFP-48-100`).
4. *(Bonus fleet-wide setting-fix showcase)* **`SV-0002` (`Koramangala`) / `SV-0018` (`Yelahanka`) / `SV-0021` (`Electronic City Phase 1`):** `solar_hybrid` units drawing `739–2,067 kWh/yr` from the grid during daytime (`0.015–0.042 kWh/kWp/day` solar yield) where **"Change a Setting"** (`utility_first` -> `solar_first`, `₹0` hardware) unlocks immediate monthly bill savings.
