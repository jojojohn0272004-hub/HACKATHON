# Phase 1 Gate Summary: Home Ledger ("The Silent Fleet")

**Audit Date:** 2026-12-05  
**Source Files Audited (Read-Only in `data/raw/`):**
- `data/raw/devices.csv` (`54` rows, `22` columns)
- `data/raw/catalogue.csv` (`26` rows, `13` columns)
- `data/raw/all_devices.parquet` (`4,401,170` rows, `42` `fw 2.x` units)
- `data/raw/telemetry/*.csv` (`54` CSVs; `12` `fw 1.x` CSVs totaling `1,256,935` rows)
- `data/raw/data_dictionary.md`

---

## 1. Gate Pass/Fail Scorecard (`G-01` to `G-09`)

| Gate | Check | Verdict | Exact Observed Numbers | Pipeline / MVP Impact |
|---|---|---|---|---|
| **G-01** | Fleet inventory, `system_type`, chemistry, firmware & `1.x` join | **PASS** | `54` unique `device_id`s (`0` duplicates): `home_ups` (`25`), `solar_hybrid` (`25`), `grid_tie_solar` (`4`). `all_devices.parquet` covers `42` `fw 2.x` units; all `12` missing units (`SV-0001`, `SV-0006`, `SV-0016`, `SV-0020`, `SV-0022`, `SV-0023`, `SV-0029`, `SV-0032`, `SV-0033`, `SV-0036`, `SV-0046`, `SV-0048`) are `fw 1.3.8`/`1.4.2` and match `devices.csv` **100%** after `unit` hyphenation (`SV0020` -> `SV-0020`). | Process `all_devices.parquet` (`42` units) + `12` `fw 1.x` CSVs (`5,658,105` total raw rows). Keep `grid_tie_solar` (`n=4`) strictly isolated from battery metrics. |
| **G-02** | Outage visibility (`<140V` rows vs timestamp gaps) | **PASS** | `39,137` rows (`0.69%` of fleet) have `grid_voltage_v < 140V` (`29,864` in `2.x`, `9,273` in `1.x`), occurring in **54/54** devices (`0` devices with zero `<140V` rows). `battery_status == 'discharging'` on `26,630` (`68.0%`) of `<140V` rows (`idle`: `5,749`, `charging`: `4,921`, `NaN`/`grid_tie_solar`: `1,837`). Sags (`140–200V`): `5,191` rows (`0.09%`). | Outage episodes are directly observable via `grid_voltage_v < 140V`. Missing timestamp gaps remain strictly `unknown_silence` (never counted as outages). |
| **G-03** | Energy & power balance reconciliation (`load` vs `grid + pv + vbat*ibat`) | **PASS** | Across sampled `home_ups` and `solar_hybrid` units (`2.x` & `1.x`), median absolute power residual is `13.9 W–40.0 W` (`5.4%–12.0%` relative): `SV-0005` (`2.x` UPS): `16.0 W` (`5.4%`); `SV-0001` (`1.x` UPS): `13.9 W` (`9.8%`); `SV-0002` (`2.x` hybrid): `40.0 W` (`9.1%`); `SV-0016` (`1.x` hybrid): `20.0 W` (`12.0%`). On `grid_tie_solar` (`SV-0003`), `load_power_w` is `100%` null and `grid_power_w + pv_power_w == 0.0 W` at all quantiles. | Power balance reconciles cleanly within ~15–40 W inverter tare/conversion loss. Confirmed `1.x` `p_grid` has the same sign as `2.x`. |
| **G-04** | Fault-code fill by model (`fault_code` / `err`) | **PARTLY** | `10` models (`36` units) have `0.0%` null `fault_code`/`err`; `5` `home_ups` models (`Aria 800`, `Aria 1100`, `Aria Max 1600`, `Aria Pro 1000`, `Aria Pro 1100`; `18` units) have `100.0%` null. Observed codes across fleet: `E00` (`3,728,393`), `NaN` (`1,885,892`), `E01` (`27,362`), `E04` (`11,266`), `E05` (`2,964`), `E03` (`1,993`), `E_UNDOC_33` (`118`), `E_UNDOC_17` (`117`); `0` `E02` or `E06`. | Use `"not_reported"` for missing `fault_code` (never `E00`). Pair fault codes with behavioural rules (`high_load_pct`, `deep_discharge_pct`, `hot_hours`) so non-reporting `Aria` units still receive diagnoses. |
| **G-05** | `catalogue.csv` completeness (`price_inr` & `usable_kwh`) | **PASS (with join alias)** | `26` SKUs total. `price_inr` is `100%` populated (`26/26`). `usable_kwh` is populated for all `7` `battery` SKUs (`0.96–4.86 kWh`), `NaN` for inverters/hybrids/kits/services. `devices.sku` joins `catalogue.sku` **100%** (`0` unmatched); `catalogue.csv` uses `product_name` rather than `model` (`devices.model` matches `product_name` 100%). | Join `devices` to `catalogue` on `sku`. For existing household battery capacity, map `battery_capacity_ah` + `system_voltage_v` + `battery_chemistry` to the `7` battery SKUs (or derive `ah * v * DoD / 1000` tagged `[Derived]`). |
| **G-06** | BMS health (`SOH`, `temp`, `imbalance`) movement & coverage | **PARTLY (LFP only)** | **`lfp` (`25` units):** `100%` non-null for `battery_soh_pct`, `battery_temp_c`, and `cell_imbalance_mv`. Per-unit `SOH` min–max spread is `1.7%–11.1%` (mean `5.3%`); first-30d vs last-30d median `SOH` delta ranges `-7.5%` to `+4.7%` (median `-3.9%`). **`lead_acid` (`25` units):** `battery_soh_pct` and `cell_imbalance_mv` are **100% null**; only `battery_temp_c` is `100%` populated. **`none` (`4` units):** all 3 are `100%` null. | Run the Part 2 SOH-slope cohort hunch test strictly on **`lfp`** cohorts (note: `lead_acid` has no BMS SOH/imbalance telemetry). |
| **G-07** | Hybrid settings (`output_priority`, `charger_priority`), `city`, & wind check | **PASS (with 20% hybrid blanks)** | `city = Bengaluru` for all `54/54` units. Zero wind fields/models. Among `25` `solar_hybrid` units: `output_priority` has `solar_first` (`18`), `utility_first` (`2`), `NaN` (`5` = `20.0%`); `charger_priority` has `solar_only` (`17`), `solar_and_utility` (`3`), `NaN` (`5` = `20.0%`). `home_ups` & `grid_tie_solar` are `100%` null. | Flag blank hybrid settings as `"not_entered"` / `"inferred"` when comparing against observed sunny-hour grid draw. |
| **G-08** | Area sample sizes & `(model, chemistry)` cohort sizes | **THIN (`n < 8` per area)** | All `12` `area`s have `n = 3..7` (`Whitefield` `7`, `Peenya Industrial Area` `6`, `Electronic City Phase 1` `5`, `Koramangala` `5`, `7` areas with `4`, `Marathahalli` `3`). `area_type` counts: `Residential` (`16`), `Commercial` (`15`), `IT Corridor` (`12`), `Mixed` (`7`), `Semi-Urban` (`4`). Only `(Suryavolt Helios 3750, lfp)` has `n >= 8` (`n=14`); pooled `lfp` has `n=25`. | Display `n` prominently in `area_summary.csv`, flag all `12` areas (`n < 8`) as `Thin Sample`, and include `area_type` rollup + Kruskal-Wallis test across areas (`n >= 3`) to evaluate market separation honestly. |
| **G-09** | Viable Part 4 households in candidate top high-outage area | **PASS** | Top outage area `Peenya Industrial Area` (`n=6`, median `176.5` `<140V` hrs) has `6` complete-data units (`104,086–104,718` unique timestamps each) spanning `home_ups` (`4`) and `solar_hybrid` (`2`). Runner-up `Whitefield` (`n=7`, median `125.2` `<140V` hrs) has `home_ups` (`3`), `solar_hybrid` (`3`, incl. `SV-0028` with blank `output_priority`), and `grid_tie_solar` (`1`), all with `104,650–104,739` unique timestamps. | At least `6` complete-data candidate households exist in the #1 outage area (`Peenya Industrial Area`) and `7` in #2 (`Whitefield`) for Part 4 demonstration. |

---

## 2. Exact Schemas & Column Mappings

### 2.1 `devices.csv` (`54` rows × `22` columns)

| Column | Dtype | Null Count | Null % | Unique | Notes |
|---|---|---:|---:|---:|---|
| `device_id` | `str` | 0 | 0.00% | 54 | Primary key (`SV-0001` .. `SV-0054`) |
| `system_type` | `str` | 0 | 0.00% | 3 | `home_ups`, `solar_hybrid`, `grid_tie_solar` |
| `model` | `str` | 0 | 0.00% | 15 | Matches `catalogue.product_name` 100% |
| `sku` | `str` | 0 | 0.00% | 15 | Joins `catalogue.sku` 100% |
| `rated_va` | `int64` | 0 | 0.00% | 14 | `775` to `8750` |
| `rated_w` | `int64` | 0 | 0.00% | 13 | `620` to `7000` |
| `wave_type` | `str` | 0 | 0.00% | 2 | `pure_sine`, `modified_sine` |
| `system_voltage_v` | `float64` | 4 | 7.41% | 3 | Null only on `grid_tie_solar` (`12`, `24`, `48` V) |
| `battery_chemistry` | `str` | 0 | 0.00% | 3 | `lead_acid`, `lfp`, `none` |
| `battery_capacity_ah` | `float64` | 4 | 7.41% | 5 | Null only on `grid_tie_solar` |
| `pv_capacity_wp` | `int64` | 0 | 0.00% | 11 | `0` for `home_ups` |
| `output_priority` | `str` | 34 | 62.96% | 2 | `20.0%` null (`5/25`) on `solar_hybrid`; `100%` null on others |
| `charger_priority` | `str` | 34 | 62.96% | 2 | `20.0%` null (`5/25`) on `solar_hybrid`; `100%` null on others |
| `install_date` | `str` | 0 | 0.00% | 54 | `2022-11-02` to `2024-12-04` |
| `battery_install_date` | `str` | 4 | 7.41% | 49 | `2022-11-26` to `2025-01-16`; `0` rows `< install_date` |
| `area` | `str` | 0 | 0.00% | 12 | `12` Bengaluru neighborhoods |
| `city` | `str` | 0 | 0.00% | 1 | `Bengaluru` (`54/54`) |
| `area_type` | `str` | 0 | 0.00% | 5 | `Residential`, `Commercial`, `IT Corridor`, `Mixed`, `Semi-Urban` |
| `lat` | `float64` | 0 | 0.00% | 54 | Present for all units |
| `lon` | `float64` | 0 | 0.00% | 53 | Present for all units |
| `gateway_fw` | `str` | 0 | 0.00% | 4 | `2.3.1`, `2.2.0`, `1.4.2`, `1.3.8` |
| `app_connected` | `bool` | 0 | 0.00% | 2 | `True` (`43`), `False` (`11`) |

### 2.2 Full `catalogue.csv` (`26` rows × `13` columns)

**Join Key Confirmed:** `devices.sku == catalogue.sku` (`0` unmatched). Note: `catalogue.csv` uses `product_name` (not `model`).

| `sku` | `category` | `product_name` | `rated_va` | `rated_w` | `system_voltage_v` | `wave_type` | `solar_input` | `max_pv_wp` | `smart_app` | `usable_kwh` | `price_inr` | `description` |
|---|---|---|---:|---:|---:|---|---|---:|---|---:|---:|---|
| `ARIA-800` | `home_ups` | Suryavolt Aria 800 | 775 | 620 | 12 | `modified_sine` | False | 0 | False | `NaN` | 4800 | Entry backup for fans, lights, TV, router |
| `ARIA-1100` | `home_ups` | Suryavolt Aria 1100 | 950 | 760 | 12 | `modified_sine` | False | 0 | False | `NaN` | 6200 | Everyday family backup: fans, lights, TV, laptop, mixer |
| `ARIA-PRO-1000` | `home_ups` | Suryavolt Aria Pro 1000 | 1000 | 800 | 12 | `pure_sine` | False | 0 | False | `NaN` | 7600 | Pure sine wave, quiet; good for electronics and work-from-home |
| `ARIA-PRO-1100` | `home_ups` | Suryavolt Aria Pro 1100 | 1100 | 880 | 12 | `pure_sine` | False | 0 | False | `NaN` | 8700 | Pure sine wave, fast charging |
| `ARIA-MAX-1600` | `home_ups` | Suryavolt Aria Max 1600 | 1400 | 1120 | 24 | `pure_sine` | False | 0 | False | `NaN` | 11500 | Larger homes with heavier appliances |
| `ARIA-CONNECT-1650` | `home_ups` | Suryavolt Aria Connect 1650 | 1300 | 1040 | 24 | `pure_sine` | False | 0 | True | `NaN` | 13200 | App and voice-assistant control |
| `ARIA-PRO-2250` | `home_ups` | Suryavolt Aria Pro 2250 | 2250 | 1800 | 24 | `pure_sine` | False | 0 | True | `NaN` | 17500 | High load, long backup |
| `ARIA-CONNECT-3750` | `home_ups` | Suryavolt Aria Connect 3750 | 3750 | 3000 | 48 | `pure_sine` | False | 0 | True | `NaN` | 34000 | Flagship backup; can carry an inverter AC |
| `HELIOS-1150` | `solar_hybrid` | Suryavolt Helios 1150 | 1150 | 920 | 12 | `pure_sine` | True | 600 | True | `NaN` | 15500 | Entry solar hybrid |
| `HELIOS-1800` | `solar_hybrid` | Suryavolt Helios 1800 | 1800 | 1440 | 24 | `pure_sine` | True | 1500 | True | `NaN` | 23500 | Solar hybrid for mid-size homes |
| `HELIOS-2750` | `solar_hybrid` | Suryavolt Helios 2750 | 2750 | 2200 | 24 | `pure_sine` | True | 2500 | True | `NaN` | 33000 | Solar hybrid for larger homes |
| `HELIOS-3750` | `solar_hybrid` | Suryavolt Helios 3750 | 3750 | 3000 | 48 | `pure_sine` | True | 4000 | True | `NaN` | 44000 | Solar hybrid, whole-home |
| `HELIOS-8750` | `solar_hybrid` | Suryavolt Helios 8750 | 8750 | 7000 | 48 | `pure_sine` | True | 6000 | True | `NaN` | 108000 | Commercial solar hybrid |
| `HELIOS-GT-3K` | `grid_tie_solar` | Suryavolt Helios GT 3K | 3000 | 3000 | `NaN` | `pure_sine` | True | 3600 | True | `NaN` | 42000 | Grid-tie solar inverter (no battery) |
| `HELIOS-GT-5K` | `grid_tie_solar` | Suryavolt Helios GT 5K | 5000 | 5000 | `NaN` | `pure_sine` | True | 6000 | True | `NaN` | 62000 | Grid-tie solar inverter (no battery) |
| `BAT-TUB-100` | `battery` | TallTubular 100Ah 12V (lead-acid) | `NaN` | `NaN` | 12 | `NaN` | `NaN` | `NaN` | `NaN` | 0.96 | 11500 | Flooded tubular lead-acid, needs topping up |
| `BAT-TUB-150` | `battery` | TallTubular 150Ah 12V (lead-acid) | `NaN` | `NaN` | 12 | `NaN` | `NaN` | `NaN` | `NaN` | 1.44 | 14500 | Flooded tubular lead-acid, needs topping up |
| `BAT-TUB-200` | `battery` | TallTubular 200Ah 12V (lead-acid) | `NaN` | `NaN` | 12 | `NaN` | `NaN` | `NaN` | `NaN` | 1.92 | 18500 | Flooded tubular lead-acid, needs topping up |
| `BAT-LFP-12-100` | `battery` | LithiumCore 12V 100Ah (LFP) | `NaN` | `NaN` | 12 | `NaN` | `NaN` | `NaN` | `NaN` | 1.22 | 28000 | LFP with BMS, app-visible health |
| `BAT-LFP-24-100` | `battery` | LithiumCore 24V 100Ah (LFP) | `NaN` | `NaN` | 24 | `NaN` | `NaN` | `NaN` | `NaN` | 2.43 | 52000 | LFP with BMS, app-visible health |
| `BAT-LFP-48-50` | `battery` | LithiumCore 48V 50Ah (LFP) | `NaN` | `NaN` | 48 | `NaN` | `NaN` | `NaN` | `NaN` | 2.43 | 54000 | LFP with BMS, app-visible health |
| `BAT-LFP-48-100` | `battery` | LithiumCore 48V 100Ah (LFP) | `NaN` | `NaN` | 48 | `NaN` | `NaN` | `NaN` | `NaN` | 4.86 | 98000 | LFP with BMS, app-visible health |
| `PV-KIT-1KW` | `solar_kit` | Rooftop panel kit, 1 kWp (panels, structure, cabling, installation) | `NaN` | `NaN` | `NaN` | `NaN` | `NaN` | `NaN` | `NaN` | `NaN` | 42000 | Per kWp; inverter not included |
| `SVC-HEALTH-PLAN` | `service` | Battery Health Plan, 1 year (remote monitoring + 2 visits) | `NaN` | `NaN` | `NaN` | `NaN` | `NaN` | `NaN` | `NaN` | `NaN` | 2400 | `NaN` |
| `SVC-AMC` | `service` | Annual maintenance contract | `NaN` | `NaN` | `NaN` | `NaN` | `NaN` | `NaN` | `NaN` | `NaN` | 1800 | `NaN` |
| `SVC-CONFIG` | `service` | Installer visit: settings audit and re-configuration | `NaN` | `NaN` | `NaN` | `NaN` | `NaN` | `NaN` | `NaN` | `NaN` | 600 | `NaN` |

### 2.3 `all_devices.parquet` (`fw 2.x`: `4,401,170` rows × `15` columns)
- **Timestamp Range:** `2000-01-01 00:00:00` to `2026-04-30 23:55:00` (`0` NaT; `240` bad `2000-01-01` rows in `SV-0054`).

| `fw 2.x` Column | Dtype | Overall Null % | `home_ups` Null % | `solar_hybrid` Null % | `grid_tie_solar` Null % | Observed Min / Max |
|---|---|---:|---:|---:|---:|---|
| `device_id` | `str` | 0.00% | 0.0% | 0.0% | 0.0% | `42` units |
| `timestamp` | `datetime64[us]` | 0.00% | 0.0% | 0.0% | 0.0% | `2000-01-01` to `2026-04-30` |
| `grid_voltage_v` | `float64` | 0.00% | 0.0% | 0.0% | 0.0% | `0.0` / `245.1` V |
| `grid_power_w` | `Int64` | 0.00% | 0.0% | 0.0% | 0.0% | `-4479` / `8038` W |
| `pv_power_w` | `Int64` | 38.11% | 100.0% | 0.0% | 0.0% | `0` / `4479` W |
| `load_power_w` | `Int64` | 9.52% | 0.0% | 0.0% | 100.0% | `0` / `8339` W |
| `battery_voltage_v` | `float64` | 9.52% | 0.0% | 0.0% | 100.0% | `10.77` / `56.92` V |
| `battery_current_a` | `float64` | 9.52% | 0.0% | 0.0% | 100.0% | `-69.71` / `107.30` A |
| `battery_soc_pct` | `float64` | 9.52% | 0.0% | 0.0% | 100.0% | `0.0` / **`255.0`** % |
| `battery_soh_pct` | `float64` | 47.63% | 100.0% | 0.0% | 100.0% | `85.9` / `100.0` % |
| `battery_temp_c` | `float64` | 9.52% | 0.0% | 0.0% | 100.0% | **`-40.0`** / `41.0` °C |
| `cell_imbalance_mv` | `Int64` | 47.63% | 100.0% | 0.0% | 100.0% | `3` / `218` mV |
| `battery_status` | `str` | 9.52% | 0.0% | 0.0% | 100.0% | `idle`, `discharging`, `charging` |
| `fault_code` | `str` | 21.44% | 56.26% | 0.0% | 0.0% | `E00`, `E01`, `E03`, `E04`, `E05` |
| `cycle_count` | `Int64` | 9.52% | 0.0% | 0.0% | 100.0% | `0` / `631` |

### 2.4 `fw 1.x` CSVs (`12` files, `1,256,935` rows × `15` columns)
Identical column header across all `12` `1.x` CSVs:
`['ts', 'unit', 'state', 'soc', 'vbat', 'ibat', 'tbat', 'vac_in', 'p_out', 'p_grid', 'p_pv', 'soh', 'dv_cell', 'err', 'cyc']`

| `1.x` Column | Canonical `2.x` Target | Null % (All `1.x`) | Observed Min / Max (Raw) | Transformation Rule |
|---|---|---:|---|---|
| `ts` | `timestamp` | 0.00% | `1746037800` to `1777574100` | UTC epoch seconds -> IST (`+05:30`, naive `2025-05-01 00:00:00` to `2026-04-30 23:55:00`) |
| `unit` | `device_id` | 0.00% | `SV0001` .. `SV0048` | Insert hyphen (`SV0020` -> `SV-0020`) |
| `state` | `battery_status` | 0.00% | `IDLE`, `CHG`, `DSG` | Map `CHG`->`charging`, `DSG`->`discharging`, `IDLE`->`idle` |
| `soc` | `battery_soc_pct` | 0.00% | `4.2` / **`255.0`** | Direct copy; flag `>100` (`255.0`) |
| `vbat` | `battery_voltage_v` | 0.00% | `10.72` / `27.95` V | Direct copy |
| `ibat` | `battery_current_a` | 0.00% | `-77.98` / `31.92` A | **Negate (`-ibat`)** so `+` = discharging |
| `tbat` | `battery_temp_c` | 0.00% | **`-40.0`** / `106.7` °F | Convert `(tbat - 32) * 5 / 9`; flag `<-5°C` (`-40.0°F = -40.0°C`) |
| `vac_in` | `grid_voltage_v` | 0.00% | `0.0` / `242.7` V | Direct copy |
| `p_out` | `load_power_w` | 0.00% | `0` / `3218` W | Direct copy |
| `p_grid` | `grid_power_w` | 0.00% | `0` / `3258` W | **Direct copy (`+` = grid import, same sign as `2.x`)** |
| `p_pv` | `pv_power_w` | 74.98% | `0` / `862` W | Direct copy (`NaN` on the `9` `home_ups` `1.x` units) |
| `soh` | `battery_soh_pct` | 74.98% | `91.3` / `97.2` % | Direct copy (`NaN` on the `9` `home_ups` `1.x` units) |
| `dv_cell` | `cell_imbalance_mv` | 74.98% | `7` / `75` mV | Direct copy (`NaN` on the `9` `home_ups` `1.x` units) |
| `err` | `fault_code` | 74.98% | `0`, `1`, `3`, `5`, **`17`**, **`33`** | Map `0..6` -> `E00..E06`; `17`/`33` -> `E_UNDOC_17`/`E_UNDOC_33`; `NaN` -> `"not_reported"` |
| `cyc` | `cycle_count` | 0.00% | `68` / `557` | Direct copy |

Sample 5 rows (`SV-0001.csv`):
```text
        ts   unit state   soc  vbat  ibat  tbat  vac_in  p_out  p_grid  p_pv  soh  dv_cell  err  cyc
1746037800 SV0001  IDLE 100.0 13.50  0.48  85.1   231.3    159     179   NaN  NaN      NaN  NaN  144
1746038100 SV0001  IDLE 100.0 13.49  0.50  85.1   228.7    181     201   NaN  NaN      NaN  NaN  144
1746038400 SV0001  IDLE 100.0 13.48  0.54  85.3   226.9    163     183   NaN  NaN      NaN  NaN  144
1746038700 SV0001  IDLE 100.0 13.50  0.50  85.6   233.6    157     177   NaN  NaN      NaN  NaN  144
1746039000 SV0001  IDLE 100.0 13.49  0.33  85.3   229.7    181     201   NaN  NaN      NaN  NaN  144
```

---

## 3. Confirmed `fw 1.x` Rules

- **`unit` ID Normalization:** Inserting `-` between alpha prefix and digits (`SV0001` -> `SV-0001`) matches all `12` absent devices (`SV-0001`, `SV-0006`, `SV-0016`, `SV-0020`, `SV-0022`, `SV-0023`, `SV-0029`, `SV-0032`, `SV-0033`, `SV-0036`, `SV-0046`, `SV-0048`) to `devices.csv` with **100% accuracy**.
- **`ts` Range (UTC -> IST):** Converting UTC epoch seconds to IST (`+05:30`) yields `2025-05-01 00:00:00+05:30` to `2026-04-30 23:55:00+05:30` (`0` out-of-window timestamps across all `1,256,935` rows).
- **`ibat` Sign:** Negated `ibat` (`-ibat > 0` for `DSG`, `-ibat < 0` for `CHG`) achieves **100.00%** agreement with `state == 'DSG'` (`n=54,374`) and **100.00%** agreement with `state == 'CHG'` (`n=100,171`), matching `fw 2.x` (`100.00%` agreement).
- **`p_grid` Sign (D-10):** Confirmed **same sign as `2.x` (`+` = grid import)** via power balance reconciliation (`SV-0001` median residual `13.9 W` vs `313.0 W` flipped; `SV-0016` median residual `20.0 W` vs `234.0 W` flipped). Note: during sunny high-PV hours (`10:00–15:00`, `n=8,957`), `p_grid` is `>= 0` (`~20 W` idle draw or net import while charging) because `solar_hybrid` units do not export to the grid (`0` negative `grid_power_w` rows in `1.x` or `2.x` `solar_hybrid`). Only `grid_tie_solar` (`2.x`) exports (`grid_power_w == -pv_power_w`).
- **`state` Values:** Exactly `IDLE` (`1,102,390`), `CHG` (`100,171`), `DSG` (`54,374`) — no undocumented `state` values.
- **`err` Codes:** `NaN` (`942,398`), `0` (`312,708`), `1` (`1,181`), `3` (`215`), `5` (`198`), plus undocumented codes **`17`** (`117` rows across `SV-0016`, `SV-0023`, `SV-0032`) and **`33`** (`118` rows across `SV-0016`, `SV-0023`, `SV-0032`). Median `soc` during `17`/`33` events is `19.6%–19.8%` with `vac_in ~225 V` and `p_out ~286–320 W`. Preserve as `E_UNDOC_17` and `E_UNDOC_33`.

---

## 4. Fleet Breakdown Tables

### 4.1 Fleet Overview (`54` Units)

| Dimension | Breakdown (`count`) |
|---|---|
| `system_type` | `home_ups` (`25`), `solar_hybrid` (`25`), `grid_tie_solar` (`4`) |
| `battery_chemistry` | `lead_acid` (`25`), `lfp` (`25`), `none` (`4`) |
| `gateway_fw` | `2.3.1` (`34`), `2.2.0` (`8`), `1.4.2` (`7`), `1.3.8` (`5`) |
| `app_connected` | `True` (`43`), `False` (`11`) |
| `city` | `Bengaluru` (`54`) |
| `area_type` | `Residential` (`16`), `Commercial` (`15`), `IT Corridor` (`12`), `Mixed` (`7`), `Semi-Urban` (`4`) |

### 4.2 `area` Counts & Outage/Sag Preview (`n` Units per `area`)

| `area` | `n` | `area_type` | `home_ups` | `solar_hybrid` | `grid_tie_solar` | `fw 1.x` | Sample Flag | Median `<140V` Hrs | Median Sag % |
|---|---:|---|---:|---:|---:|---:|---|---:|---:|
| Whitefield | 7 | IT Corridor | 3 | 3 | 1 | 0 | `n<8 (Thin)` | 125.2 | 0.16% |
| Peenya Industrial Area | 6 | Commercial | 4 | 2 | 0 | 2 | `n<8 (Thin)` | 176.5 | 0.18% |
| Electronic City Phase 1 | 5 | IT Corridor | 2 | 3 | 0 | 1 | `n<8 (Thin)` | 84.7 | 0.13% |
| Koramangala | 5 | Commercial | 2 | 2 | 1 | 0 | `n<8 (Thin)` | 18.9 | 0.07% |
| Jayanagar | 4 | Residential | 1 | 2 | 1 | 1 | `n<8 (Thin)` | 9.7 | 0.04% |
| Indiranagar | 4 | Commercial | 2 | 1 | 1 | 0 | `n<8 (Thin)` | 3.1 | 0.02% |
| BTM Layout | 4 | Residential | 2 | 2 | 0 | 1 | `n<8 (Thin)` | 26.5 | 0.05% |
| Kadugodi | 4 | Residential | 2 | 2 | 0 | 3 | `n<8 (Thin)` | 52.8 | 0.05% |
| Sarjapur Road | 4 | Mixed | 2 | 2 | 0 | 1 | `n<8 (Thin)` | 14.4 | 0.01% |
| Kengeri | 4 | Semi-Urban | 2 | 2 | 0 | 3 | `n<8 (Thin)` | 41.5 | 0.13% |
| Yelahanka | 4 | Residential | 2 | 2 | 0 | 0 | `n<8 (Thin)` | 38.0 | 0.09% |
| Marathahalli | 3 | Mixed | 1 | 2 | 0 | 0 | `n<8 (Thin)` | 21.8 | 0.07% |

### 4.3 `(model, battery_chemistry)` Cohort Counts (Part 2 Hunch Test)

| `model` | `battery_chemistry` | `system_type` | `n` | Cohort Flag | Fault Codes Populated? | SOH & Imbalance Populated? |
|---|---|---|---:|---|---|---|
| Suryavolt Helios 3750 | `lfp` | `solar_hybrid` | 14 | **`n>=8`** | Yes (`0%` null) | Yes (`100%`) |
| Suryavolt Helios 1800 | `lfp` | `solar_hybrid` | 6 | `n<8` | Yes (`0%` null) | Yes (`100%`) |
| Suryavolt Aria Pro 1100 | `lead_acid` | `home_ups` | 6 | `n<8` | No (`100%` null) | No (`0%`) |
| Suryavolt Aria 1100 | `lead_acid` | `home_ups` | 5 | `n<8` | No (`100%` null) | No (`0%`) |
| Suryavolt Helios 2750 | `lfp` | `solar_hybrid` | 3 | `n<8` | Yes (`0%` null) | Yes (`100%`) |
| Suryavolt Aria Pro 1000 | `lead_acid` | `home_ups` | 3 | `n<8` | No (`100%` null) | No (`0%`) |
| Suryavolt Aria Connect 1650 | `lead_acid` | `home_ups` | 3 | `n<8` | Yes (`0%` null) | No (`0%`) |
| Suryavolt Aria Connect 3750 | `lead_acid` | `home_ups` | 2 | `n<8` | Yes (`0%` null) | No (`0%`) |
| Suryavolt Aria Max 1600 | `lead_acid` | `home_ups` | 2 | `n<8` | No (`100%` null) | No (`0%`) |
| Suryavolt Aria 800 | `lead_acid` | `home_ups` | 2 | `n<8` | No (`100%` null) | No (`0%`) |
| Suryavolt Aria Pro 2250 | `lead_acid` | `home_ups` | 2 | `n<8` | Yes (`0%` null) | No (`0%`) |
| Suryavolt Helios GT 5K | `none` | `grid_tie_solar` | 2 | `n<8` | Yes (`0%` null) | N/A |
| Suryavolt Helios GT 3K | `none` | `grid_tie_solar` | 2 | `n<8` | Yes (`0%` null) | N/A |
| Suryavolt Helios 1150 | `lfp` | `solar_hybrid` | 1 | `n<8` | Yes (`0%` null) | Yes (`100%`) |
| Suryavolt Helios 8750 | `lfp` | `solar_hybrid` | 1 | `n<8` | Yes (`0%` null) | Yes (`100%`) |

### 4.4 Candidate Households in Top High-Outage Areas (Part 4 / G-09)

**Top Area #1 — Peenya Industrial Area (`n=6`, median `176.5` outage hrs):**
- `SV-0006` (`home_ups`, Aria Max 1600, `1.4.2`, `1,120 W`, `104,687` unique ts, `2,248` `<140V` rows)
- `SV-0012` (`solar_hybrid`, Helios 8750, `2.x`, `7,000 W`, `5,000 Wp`, `solar_first`, `104,086` unique ts, `2,058` `<140V` rows)
- `SV-0036` (`home_ups`, Aria 1100, `1.3.8`, `760 W`, `104,718` unique ts, `2,082` `<140V` rows)
- `SV-0043` (`solar_hybrid`, Helios 3750, `2.x`, `3,000 W`, `2,000 Wp`, `solar_first`, `104,704` unique ts, `2,138` `<140V` rows)
- `SV-0049` (`home_ups`, Aria Pro 1100, `2.x`, `880 W`, `104,718` unique ts, `2,211` `<140V` rows)
- `SV-0050` (`home_ups`, Aria Pro 2250, `2.x`, `1,800 W`, `104,678` unique ts, `2,098` `<140V` rows)

**Top Area #2 — Whitefield (`n=7`, median `125.2` outage hrs):**
- `SV-0009`, `SV-0011`, `SV-0025` (`home_ups`); `SV-0019`, `SV-0028` (blank `output_priority`), `SV-0054` (`solar_hybrid`); `SV-0042` (`grid_tie_solar`) — all `104,650–104,739` unique timestamps.

---

## 5. Discovered Traps & Required Guards for `pipeline.py`

1. **Epoch Reset Timestamps (`fw 2.x`):** `SV-0054` contains `240` rows stamped `2000-01-01 00:00:00` to `2000-01-01 19:55:00`. Flag and exclude timestamps outside `[2025-05-01, 2026-04-30 23:59:59]` before computing `valid_days`, `pct_missing_rows`, outage episodes, or SOH slopes.
2. **Sentinel Outliers (`255.0` SOC & `-40.0` Temp):**
   - `battery_soc_pct` / `soc == 255.0` (`66` rows in `2.x`, `20` rows in `1.x`).
   - `battery_temp_c == -40.0` (`83` rows in `2.x`) and `tbat == -40.0` °F (`30` rows in `1.x`, also `-40.0 °C`).
   - **Guard:** Flag into boolean columns, retain raw values in `demo_traces.parquet`, log exact counts in `fix_log.json`, and mask to `NaN` for all card metrics.
3. **Chronological Disorder & Duplicate Keys:**
   - `fw 1.x`: `12/12` devices have out-of-order rows + `1,582` exact duplicate rows.
   - `fw 2.x`: `2` devices (`SV-0015`, `SV-0054`) have out-of-order rows + `5,812` duplicate `(device_id, timestamp)` keys (`5,804` exact duplicates + `8` conflicting timestamps in `SV-0015` on `2026-02-02 00:00–00:35`).
   - **Guard:** Sort chronologically by `(device_id, timestamp)` and deduplicate (`keep='first'` after logging exact vs conflicting duplicate counts).
4. **Undocumented `1.x` `err` Codes & Model Nulls:** Map `17` -> `E_UNDOC_17` (`117` rows) and `33` -> `E_UNDOC_33` (`118` rows). Map null `fault_code` on the `5` non-reporting `Aria` models to `"not_reported"` (never `E00`).
5. **Product-Type & Chemistry Isolation:**
   - `grid_tie_solar` (`4` units): `load_power_w` and all battery fields are `100%` null (`NaN`). Never coerce to `0`; guard division/solar metrics against missing `load_power_w`.
   - `lead_acid` (`25` units): `battery_soh_pct` and `cell_imbalance_mv` are `100%` null (`NaN`). Thermal/DoD rules must evaluate without requiring SOH/imbalance; run the Part 2 SOH-slope cohort hunch test on `lfp` cohorts (`Helios 3750` `n=14` + pooled `lfp` `n=25`).
6. **Catalogue Join & `usable_kwh` Lookup:** Join `devices.csv` to `catalogue.csv` via `sku` (not `model`). Derive or look up `usable_kwh` for existing systems from the `7` `battery` SKUs matched by `(system_voltage_v, battery_capacity_ah, battery_chemistry)` (with `(ah * v * DoD) / 1000` fallback tagged `[Derived]`).
7. **Thin Area Counts (`n = 3..7`):** Every `area` has `n < 8`. Output explicit `unit_count` and `Thin Sample` flags on all `12` areas, alongside an `area_type` rollup (`n = 4..16`) and Kruskal-Wallis test.
8. **Outage Coverage & `solar_hybrid` Zero-Export Guard:** `solar_hybrid` units never export (`grid_power_w >= 0`). Detect `"11 AM Full / Solar Waste"` via `soc >= 98%` + falling `pv_power_w` + `grid_power_w >= 0` (`< ~50W`), and `"Solar Bill Mismatch"` via daytime `sunny_grid_import_kwh` (`10:00–15:00` IST).
