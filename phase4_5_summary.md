# Phase 4 & 5 Summary: Advisor, Streamlit UI & Chart Exports

**Completion Date:** 2026-12-05  
**Implemented Files:**
- `advisor.py` (Deterministic Part 4 Showroom Advisor + CLI runner)
- `app.py` (4-Tab Interactive Streamlit UI with PyArrow filter pushdown)
- `export_charts.py` (300-DPI slide chart exporter + offline HTML backup)

---

## 1. Verification Status

| Check Command | Status | Observed Result |
|---|---|---|
| `python advisor.py` | **PASSED** | Printed all 4 preset ladders; passed all assertions (`Buy Nothing` present, `budget_inr=0`, `monthly_bill_inr=500`, `grid_tie_solar`, and exact slab round-trip `kwh_to_bill(bill_to_kwh(3500)) == 3500`). |
| `python export_charts.py` | **PASSED** | Exported 3 high-DPI PNGs (`300 dpi`) + offline HTML backup into `outputs/`. |
| `python -c "import app; print('app.py syntax & imports OK')"` | **PASSED** | `app.py syntax & imports OK` + `app.load_device_traces('SV-0054')` returned `104,821` rows (`bad_ts=240`) via PyArrow filter pushdown. |

---

## 2. Exported Files in `outputs/`

| File Path | Size (Bytes) | Purpose |
|---|---:|---|
| `outputs/slide2_cohort_hunch.png` | `275,378` | Slide 2: LFP cell imbalance (`p90 mV`) vs annualized SOH slope (`Helios 3750` `n=14` $\rho=-0.533, p=0.0497$; pooled LFP `n=25` $\rho=-0.449, p=0.0245$). |
| `outputs/slide3_area_outages.png` | `289,566` | Slide 3: 12 Bengaluru areas ranked by median outage hours (`176.1h` Peenya down to `3.1h` Indiranagar), annotated with `n=` counts, SKU plays, and Kruskal-Wallis $H=52.56, p=2.16 \times 10^{-7}$. |
| `outputs/slide4_advisor_ladders.png` | `207,847` | Slide 4: Side-by-side Net Cost, Monthly Savings, and Critical Load Outage Cover for `SV-0050`, `SV-0036`, and `SV-0043` in Peenya Industrial Area. |
| `outputs/advisor_static.html` | `15,803` | Offline HTML fallback containing all 4 preset ladders, sanity checks, sensitivity notes, and sourced tariff/subsidy references. |

---

## 3. Exact Computed Option Ladders (`PRESET_HOUSEHOLDS`)

### 3.1 `SV-0050` — Peenya Industrial Area (`home_ups`, Aria Pro 2250, `1.80 kWh`)
- **Scenario Inputs `[Assumed]`:** Bill `₹2,200/mo` (`262.2 kWh/mo` implied) · Budget `₹60,000` · Roof `0 sq ft` · Never-off `350 W`
- **Sanity Check:** `[Measured]` Backed-up circuit load = `162.3 kWh/mo` (floor) vs `[Assumed]` bill-implied `262.2 kWh/mo`
- **Recommended Verdict:** **`0. Buy Nothing (Current)`**
- **Sensitivity:** Verdict holds unless roof space `>=100 sq ft` unlocks rooftop solar OR critical load rises above `900 W`.

| Rung | Recommended SKU | Upfront (₹) | Subsidy (₹) | Net Cost (₹) | Saving (₹/mo) | Payback (Mo) | Outage Cover (Hrs) | Fits Budget | Tags |
|---|---|---:|---:|---:|---:|---:|---:|---|---|
| `0. Buy Nothing (Current)` | `Keep ARIA-PRO-2250` | 0 | 0 | 0 | 0 | `N/A (Baseline)` | 5.1 | True | `[Measured]` |
| `1. Change a Setting` | `N/A` | 0 | 0 | 0 | 0 | `N/A` | 5.1 | True | `[Measured]` |
| `2. Add Rooftop Solar` | `PV-KIT-1KW (Blocked)` | 0 | 0 | 0 | 0 | `N/A` | 5.1 | False | `[Assumed]` |
| `3. Resize Battery / Inverter` | `Keep ARIA-PRO-2250 + Keep existing battery` | 0 | 0 | 0 | 0 | `Backup only (no bill ROI)` | 5.1 | True | `[Measured] [Sourced] [Derived]` |
| `4. Upgrade to Solar Hybrid` | `HELIOS-1800 + BAT-LFP-24-100 (No new PV)` | 75,500 | 0 | 75,500 | 0 | `Backup only (no new PV)` | 6.9 | False | `[Measured] [Sourced] [Derived] [Assumed]` |

---

### 3.2 `SV-0036` — Peenya Industrial Area (`fw 1.3.8` `home_ups`, Aria 1100, `0.96 kWh`, `452` hot hrs)
- **Scenario Inputs `[Assumed]`:** Bill `₹5,800/mo` (`662.5 kWh/mo` implied) · Budget `₹145,000` · Roof `350 sq ft` · Never-off `650 W`
- **Sanity Check:** `[Measured]` Backed-up circuit load = `219.8 kWh/mo` (floor) vs `[Assumed]` bill-implied `662.5 kWh/mo`
- **Recommended Verdict:** **`2. Add Rooftop Solar`** *(with `4. Upgrade to Solar Hybrid` also fitting budget at `₹109,000` net for `3.7h` LFP backup + `2 kWp` solar)*
- **Sensitivity:** Verdict holds unless grid tariff drops `>20%` or monthly bill falls below `₹1,700/mo` (payback `>72` months flips to Buy Nothing).

| Rung | Recommended SKU | Upfront (₹) | Subsidy (₹) | Net Cost (₹) | Saving (₹/mo) | Payback (Mo) | Outage Cover (Hrs) | Fits Budget | Tags |
|---|---|---:|---:|---:|---:|---:|---:|---|---|
| `0. Buy Nothing (Current)` | `Keep ARIA-1100` | 0 | 0 | 0 | 0 | `N/A (Baseline)` | 1.5 | True | `[Measured]` |
| `1. Change a Setting` | `N/A` | 0 | 0 | 0 | 0 | `N/A` | 1.5 | True | `[Measured]` |
| `2. Add Rooftop Solar` | `3x PV-KIT-1KW + HELIOS-GT-3K` | 168,000 | 78,000 | 90,000 | 2,649 | `34.0` | 1.5 | True | `[Measured] [Sourced] [Derived] [Assumed]` |
| `3. Resize Battery / Inverter` | `Keep ARIA-1100 + BAT-TUB-200` | 18,500 | 0 | 18,500 | 0 | `Backup only (no bill ROI)` | 3.0 | True | `[Measured] [Sourced] [Derived]` |
| `4. Upgrade to Solar Hybrid` | `HELIOS-2750 + BAT-LFP-24-100 + 2x PV-KIT-1KW` | 169,000 | 60,000 | 109,000 | 1,766 | `61.7` | 3.7 | True | `[Measured] [Sourced] [Derived] [Assumed]` |

---

### 3.3 `SV-0043` — Peenya Industrial Area (`solar_hybrid`, Helios 3750, `4.86 kWh`, `84.3%` deep discharge)
- **Scenario Inputs `[Assumed]`:** Bill `₹8,500/mo` (`962.8 kWh/mo` implied) · Budget `₹160,000` · Roof `80 sq ft` · Never-off `2,600 W`
- **Sanity Check:** `[Measured]` Backed-up circuit load = `783.5 kWh/mo` (floor) vs `[Assumed]` bill-implied `962.8 kWh/mo`
- **Recommended Verdict:** **`3. Resize Battery / Inverter`** *(isolate non-critical AC load so `HELIOS-3750` handles `2,600 W` critical load + add `BAT-LFP-48-50` for `2.8h` cover)*
- **Sensitivity:** Verdict holds for resilience regardless of electricity tariff (backup-only sizing for `2,600 W` across `177h/yr` area outages); flips to Buy Nothing if critical load drops below `2,430 W`.

| Rung | Recommended SKU | Upfront (₹) | Subsidy (₹) | Net Cost (₹) | Saving (₹/mo) | Payback (Mo) | Outage Cover (Hrs) | Fits Budget | Tags |
|---|---|---:|---:|---:|---:|---:|---:|---|---|
| `0. Buy Nothing (Current)` | `Keep HELIOS-3750` | 0 | 0 | 0 | 0 | `N/A (Baseline)` | 1.9 | True | `[Measured]` |
| `1. Change a Setting` | `Audit setting (SVC-CONFIG ₹600 optional)` | 0 | 0 | 0 | 0 | `N/A (Already active)` | 1.9 | True | `[Measured]` |
| `2. Add Rooftop Solar` | `PV-KIT-1KW (Blocked)` | 0 | 0 | 0 | 0 | `N/A` | 1.9 | False | `[Assumed]` |
| `3. Resize Battery / Inverter` | `Keep HELIOS-3750 + BAT-LFP-48-50` | 54,000 | 0 | 54,000 | 0 | `Backup only (no bill ROI)` | 2.8 | True | `[Measured] [Sourced] [Derived]` |
| `4. Upgrade to Solar Hybrid` | `HELIOS-3750 + 2x BAT-LFP-48-100 (No new PV)` | 196,000 | 0 | 196,000 | 0 | `Backup only (no new PV)` | 3.7 | False | `[Measured] [Sourced] [Derived] [Assumed]` |

---

### 3.4 `SV-0002` — Koramangala (Bonus `solar_hybrid`, `2,067 kWh/yr` daytime grid draw despite `solar_first` label)
- **Scenario Inputs `[Assumed]`:** Bill `₹6,500/mo` (`740.4 kWh/mo` implied) · Budget `₹50,000` · Roof `0 sq ft` · Never-off `1,000 W`
- **Sanity Check:** `[Measured]` Backed-up circuit load = `481.9 kWh/mo` (floor) vs `[Assumed]` bill-implied `740.4 kWh/mo`
- **Recommended Verdict:** **`1. Change a Setting`**
- **Sensitivity:** Verdict holds at any positive tariff (`>₹0/kWh`) because changing `output_priority` costs `₹0` hardware (or `₹600` technician visit) and saves `~₹1,549/mo`.

| Rung | Recommended SKU | Upfront (₹) | Subsidy (₹) | Net Cost (₹) | Saving (₹/mo) | Payback (Mo) | Outage Cover (Hrs) | Fits Budget | Tags |
|---|---|---:|---:|---:|---:|---:|---:|---|---|
| `0. Buy Nothing (Current)` | `Keep HELIOS-3750` | 0 | 0 | 0 | 0 | `N/A (Baseline)` | 4.9 | True | `[Measured]` |
| `1. Change a Setting` | `Switch to solar_first (₹0 DIY / ₹600 SVC-CONFIG)` | 0 | 0 | 0 | 1,549 | `0.0` | 4.9 | True | `[Measured] [Sourced] [Derived]` |
| `2. Add Rooftop Solar` | `PV-KIT-1KW (Blocked)` | 0 | 0 | 0 | 0 | `N/A` | 4.9 | False | `[Assumed]` |
| `3. Resize Battery / Inverter` | `Keep HELIOS-3750 + Keep existing battery` | 0 | 0 | 0 | 0 | `Backup only (no bill ROI)` | 4.9 | True | `[Measured] [Sourced] [Derived]` |
| `4. Upgrade to Solar Hybrid` | `HELIOS-3750 + BAT-LFP-48-100 (No new PV)` | 98,000 | 0 | 98,000 | 0 | `Backup only (no new PV)` | 4.9 | False | `[Measured] [Sourced] [Derived] [Assumed]` |
