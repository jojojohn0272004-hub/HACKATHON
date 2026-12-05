"""Home Ledger deterministic Part 4 Showroom Advisor.

Computes an honest 5-rung option ladder (Buy Nothing -> Change a Setting ->
Add Rooftop Solar -> Resize Battery/Inverter -> Upgrade to Solar Hybrid) using
measured household evidence cards, area-calibrated solar yields, Suryavolt
catalogue prices, and sourced KERC/BESCOM + PM Surya Ghar rates.

Usage:
    python advisor.py
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

CARDS_PATH = Path("data/cards.parquet")
AREA_PATH = Path("data/area_summary.csv")
CATALOGUE_PATH = (
    Path("data/raw/catalogue.csv")
    if Path("data/raw/catalogue.csv").exists()
    else Path("data/catalogue.csv")
)

TARIFF_AND_SUBSIDY_SOURCES: dict[str, dict[str, Any]] = {
    "kerc_bescom_lt1": {
        "name": "KERC / BESCOM LT-1 Domestic Flat Tariff (Bengaluru)",
        "citation": "KERC Tariff Order dated 27.03.2025, Tariff Schedule LT-1, FY 2026–27 column; retrieved 2026-12-05",
        "effective_period": "FY 2026–27 (effective 1 April 2026)",
        "retrieved_date": "2026-12-05",
        "source_url": "https://kerc.karnataka.gov.in/ / https://bescom.karnataka.gov.in/",
        "energy_charge_inr_per_kwh": 5.80,
        "pg_surcharge_inr_per_kwh": 0.35,
        "fixed_charge_per_kw_inr": 150.0,
        "default_sanctioned_kw": 3.0,
        "electricity_tax_pct": 9.0,
        "tax_base": "energy_charge + fixed_charge",
        "effective_marginal_inr_per_kwh": round(5.80 * 1.09 + 0.35, 3),
        "provenance": "[Sourced]",
    },
    "pm_surya_ghar": {
        "name": "PM Surya Ghar: Muft Bijli Yojana Central Financial Assistance",
        "effective_period": "FY 2026–27 (Active)",
        "retrieved_date": "2026-12-05",
        "source_url": "https://pmsuryaghar.gov.in/ & https://pib.gov.in/",
        "tier1_upto_2kw_inr_per_kw": 30000.0,
        "tier2_2to3kw_inr_per_kw": 18000.0,
        "max_subsidy_cap_inr": 78000.0,
        "provenance": "[Sourced]",
    },
    "catalogue_pricing": {
        "name": "Suryavolt Indicative Retail Catalogue (incl. GST, excl. subsidy)",
        "effective_period": "Current Hackathon Catalogue",
        "retrieved_date": "2026-12-05",
        "source_url": "data/raw/catalogue.csv",
        "provenance": "[Sourced]",
    },
}

PRESET_HOUSEHOLDS: dict[str, dict[str, Any]] = {
    "SV-0050": {
        "label": "SV-0050 — Peenya (home_ups, Honest 'Buy Nothing' Case)",
        "monthly_bill_inr": 2200.0,
        "budget_inr": 60000.0,
        "roof_sqft": 0.0,
        "never_off_watts": 350.0,
    },
    "SV-0036": {
        "label": "SV-0036 — Peenya (fw 1.3.8 home_ups, Solar + LFP Upgrade Case)",
        "monthly_bill_inr": 5800.0,
        "budget_inr": 145000.0,
        "roof_sqft": 350.0,
        "never_off_watts": 650.0,
    },
    "SV-0043": {
        "label": "SV-0043 — Peenya (solar_hybrid, Undersized Resize Case)",
        "monthly_bill_inr": 8500.0,
        "budget_inr": 160000.0,
        "roof_sqft": 80.0,
        "never_off_watts": 2600.0,
    },
    "SV-0002": {
        "label": "SV-0002 — Koramangala (solar_hybrid, Bonus ₹0 'Change a Setting' Case)",
        "monthly_bill_inr": 6500.0,
        "budget_inr": 50000.0,
        "roof_sqft": 0.0,
        "never_off_watts": 1000.0,
    },
}


def kwh_to_bill(monthly_kwh: float, sanctioned_kw: float = 3.0) -> float:
    """Convert monthly kWh to estimated Bengaluru LT-1 domestic bill (FY 2026-27 flat tariff)."""
    tariff = TARIFF_AND_SUBSIDY_SOURCES["kerc_bescom_lt1"]
    kwh = max(0.0, float(monthly_kwh))
    fixed = tariff["fixed_charge_per_kw_inr"] * max(0.0, float(sanctioned_kw))
    energy = kwh * tariff["energy_charge_inr_per_kwh"]
    pg_surcharge = kwh * tariff["pg_surcharge_inr_per_kwh"]
    tax = (tariff["electricity_tax_pct"] / 100.0) * (energy + fixed)
    return round(energy + fixed + pg_surcharge + tax, 2)


def bill_to_kwh(monthly_bill_inr: float, sanctioned_kw: float = 3.0) -> float:
    """Invert KERC/BESCOM FY 2026-27 LT-1 flat tariff + fixed charge + P&G + 9% tax to kWh."""
    tariff = TARIFF_AND_SUBSIDY_SOURCES["kerc_bescom_lt1"]
    bill = max(0.0, float(monthly_bill_inr))
    fixed = tariff["fixed_charge_per_kw_inr"] * max(0.0, float(sanctioned_kw))
    tax_rate = tariff["electricity_tax_pct"] / 100.0
    fixed_with_tax = fixed * (1.0 + tax_rate)
    if bill <= fixed_with_tax:
        return 0.0

    marginal_rate = (
        tariff["energy_charge_inr_per_kwh"] * (1.0 + tax_rate)
        + tariff["pg_surcharge_inr_per_kwh"]
    )
    kwh = (bill - fixed_with_tax) / marginal_rate
    return round(kwh, 1)


def calculate_pm_surya_ghar_subsidy(kwp: float) -> float:
    """Calculate PM Surya Ghar central residential rooftop solar subsidy (INR)."""
    k = max(0.0, float(kwp))
    if k <= 0.0:
        return 0.0
    if k <= 2.0:
        return round(30000.0 * k, 0)
    if k <= 3.0:
        return round(60000.0 + 18000.0 * (k - 2.0), 0)
    return 78000.0


def _sku_price_map(catalogue_df: pd.DataFrame) -> dict[str, dict[str, Any]]:
    return catalogue_df.set_index("sku").to_dict(orient="index")


def _pick_battery_for_voltage(
    catalogue_df: pd.DataFrame, voltage_v: float, target_kwh: float, prefer_lfp: bool = True
) -> tuple[str, float, float]:
    """Select lowest-cost battery SKU (or 2x pack if >4.86 kWh) for voltage & kWh target."""
    bats = catalogue_df[
        (catalogue_df["category"] == "battery")
        & (catalogue_df["system_voltage_v"] == float(voltage_v))
    ].copy()
    if prefer_lfp:
        lfp_bats = bats[bats["sku"].str.contains("LFP", case=False, na=False)]
        if not lfp_bats.empty:
            bats = lfp_bats
    if bats.empty:
        bats = catalogue_df[catalogue_df["category"] == "battery"].copy()

    bats = bats.sort_values(["usable_kwh", "price_inr"])
    eligible = bats[bats["usable_kwh"] >= target_kwh]
    if not eligible.empty:
        row = eligible.sort_values("price_inr").iloc[0]
        return str(row["sku"]), float(row["price_inr"]), float(row["usable_kwh"])

    # Fallback: largest single pack (or 2x if needed)
    largest = bats.iloc[-1]
    mult = 2 if (target_kwh > float(largest["usable_kwh"]) * 1.15) else 1
    sku_label = f"{mult}x {largest['sku']}" if mult > 1 else str(largest["sku"])
    return sku_label, float(largest["price_inr"]) * mult, float(largest["usable_kwh"]) * mult


def evaluate_household(
    device_id: str,
    cards_df: pd.DataFrame,
    catalogue_df: pd.DataFrame,
    inputs: dict[str, float],
    area_df: pd.DataFrame | None = None,
) -> dict[str, Any]:
    """Compute the deterministic 5-rung Part 4 option ladder for a household."""
    row_match = cards_df[cards_df["device_id"] == device_id]
    if row_match.empty:
        raise ValueError(f"Unknown device_id: {device_id}")
    card = row_match.iloc[0]

    monthly_bill = max(0.0, float(inputs.get("monthly_bill_inr", 0.0)))
    budget = max(0.0, float(inputs.get("budget_inr", 0.0)))
    roof_sqft = max(0.0, float(inputs.get("roof_sqft", 0.0)))
    never_off_w = max(0.0, float(inputs.get("never_off_watts", 0.0)))

    skus = _sku_price_map(catalogue_df)
    pv_kw_price = float(skus["PV-KIT-1KW"]["price_inr"])

    est_total_kwh = bill_to_kwh(monthly_bill)
    meas_load_kwh = (
        float(card["monthly_load_kwh"]) if pd.notna(card["monthly_load_kwh"]) else np.nan
    )
    sys_type = str(card["system_type"])
    area_name = str(card["area"])

    # Area-calibrated solar yield (fallback 3.85 kWh/kWp/day)
    area_yield = 3.85
    if area_df is not None and not area_df.empty:
        am = area_df[area_df["area"] == area_name]
        if not am.empty and pd.notna(am.iloc[0]["median_solar_yield"]):
            area_yield = float(am.iloc[0]["median_solar_yield"])
    if pd.notna(card.get("solar_yield_kwh_per_kwp_day")) and float(
        card["solar_yield_kwh_per_kwp_day"]
    ) > 2.0:
        area_yield = float(card["solar_yield_kwh_per_kwp_day"])

    critical_kw = max(never_off_w, 150.0) / 1000.0
    p90_outage = float(card["p90_outage_hrs"]) if pd.notna(card["p90_outage_hrs"]) else 1.33
    existing_kwh = (
        float(card["existing_usable_kwh"])
        if pd.notna(card["existing_usable_kwh"])
        else 0.0
    )
    existing_rated_w = float(card["rated_w"])
    existing_pv_wp = float(card["pv_capacity_wp"])
    outage_hrs_yr = float(card["outage_hours_total"])

    if pd.notna(meas_load_kwh):
        sanity_check = (
            f"[Measured] Backed-up circuit load = {meas_load_kwh:.1f} kWh/mo (floor) vs. "
            f"[Assumed] bill-implied whole-home demand = {est_total_kwh:.1f} kWh/mo "
            f"from ₹{monthly_bill:,.0f}/mo."
        )
    else:
        sanity_check = (
            f"[Measured] grid_tie_solar unit does not meter backed-up circuits (load_power_w=NaN); "
            f"[Assumed] bill-implied whole-home demand = {est_total_kwh:.1f} kWh/mo."
        )

    rungs: list[dict[str, Any]] = []

    # ------------------------------------------------------------------
    # Rung 0: Buy Nothing (Baseline)
    # ------------------------------------------------------------------
    cover_0 = 0.0 if sys_type == "grid_tie_solar" else round(existing_kwh / critical_kw, 1)
    adequate_backup = (
        sys_type != "grid_tie_solar"
        and cover_0 >= max(p90_outage * 1.5, 2.0)
        and existing_rated_w >= never_off_w * 1.1
        and float(card["E01_count"]) < 50
        and float(card["E03_count"]) < 10
    )
    if sys_type == "grid_tie_solar":
        note_0 = "Zero backup during grid cuts (anti-islanding grid-tie)"
    elif adequate_backup:
        note_0 = (
            f"Existing {existing_kwh:.2f} kWh bank covers {cover_0:.1f}h "
            f"(>= {p90_outage:.2f}h p90 outage) with rated headroom"
        )
    else:
        gaps = []
        if cover_0 < max(p90_outage * 1.5, 2.0):
            gaps.append(f"short backup ({cover_0:.1f}h vs {p90_outage:.2f}h p90)")
        if existing_rated_w < never_off_w * 1.1 or float(card["E01_count"]) >= 50:
            gaps.append(f"inverter load stress ({existing_rated_w:.0f}W)")
        note_0 = "Baseline keeps " + (", ".join(gaps) if gaps else "current operating profile")

    rungs.append(
        {
            "Rung": "0. Buy Nothing (Current)",
            "Recommended_SKU": f"Keep {card['sku']}",
            "Upfront_Cost_INR": 0,
            "Subsidy_INR": 0,
            "Net_Cost_INR": 0,
            "Monthly_Saving_INR": 0,
            "Payback_Months": "N/A (Baseline)",
            "Outage_Cover_Hrs": cover_0,
            "Fits_Budget": True,
            "Provenance_Tags": "[Measured]",
            "Verdict_Note": note_0,
        }
    )

    # ------------------------------------------------------------------
    # Rung 1: Change a Setting (₹0 / SVC-CONFIG ₹600)
    # ------------------------------------------------------------------
    sunny_imp = float(card["sunny_grid_import_kwh"]) if pd.notna(card.get("sunny_grid_import_kwh")) else 0.0
    bypass_imp = (
        float(card["daytime_bypass_grid_kwh"])
        if pd.notna(card.get("daytime_bypass_grid_kwh"))
        else 0.0
    )
    out_prio = str(card["output_priority"]) if pd.notna(card["output_priority"]) else "N/A"
    setting_trigger = sys_type == "solar_hybrid" and (
        bypass_imp > 30.0 or sunny_imp > 30.0 or out_prio in ("utility_first", "not_entered")
    )
    if setting_trigger and bypass_imp > 100.0:
        recov_kwh_mo = min(est_total_kwh * 0.85, bypass_imp / 12.0)
        sav_1 = round(max(0.0, kwh_to_bill(est_total_kwh) - kwh_to_bill(est_total_kwh - recov_kwh_mo)))
        rungs.append(
            {
                "Rung": "1. Change a Setting",
                "Recommended_SKU": "Switch to solar_first (₹0 DIY / ₹600 SVC-CONFIG)",
                "Upfront_Cost_INR": 0,
                "Subsidy_INR": 0,
                "Net_Cost_INR": 0,
                "Monthly_Saving_INR": sav_1,
                "Payback_Months": "0.0",
                "Outage_Cover_Hrs": cover_0,
                "Fits_Budget": True,
                "Provenance_Tags": "[Measured] [Sourced] [Derived]",
                "Verdict_Note": (
                    f"Unit drew {bypass_imp:.0f} kWh/yr from grid in sunny hours "
                    f"(declared '{out_prio}'); switching recovers ~{recov_kwh_mo:.0f} kWh/mo"
                ),
            }
        )
    elif setting_trigger:
        rungs.append(
            {
                "Rung": "1. Change a Setting",
                "Recommended_SKU": "Audit setting (SVC-CONFIG ₹600 optional)",
                "Upfront_Cost_INR": 0,
                "Subsidy_INR": 0,
                "Net_Cost_INR": 0,
                "Monthly_Saving_INR": 0,
                "Payback_Months": "N/A (Already active)",
                "Outage_Cover_Hrs": cover_0,
                "Fits_Budget": True,
                "Provenance_Tags": "[Measured]",
                "Verdict_Note": (
                    f"Solar already generating ({area_yield:.2f} kWh/kWp/d); "
                    f"daytime grid draw reflects load exceeding {existing_pv_wp/1000:.1f} kWp array"
                ),
            }
        )
    else:
        rungs.append(
            {
                "Rung": "1. Change a Setting",
                "Recommended_SKU": "N/A",
                "Upfront_Cost_INR": 0,
                "Subsidy_INR": 0,
                "Net_Cost_INR": 0,
                "Monthly_Saving_INR": 0,
                "Payback_Months": "N/A",
                "Outage_Cover_Hrs": cover_0,
                "Fits_Budget": True,
                "Provenance_Tags": "[Measured]",
                "Verdict_Note": "Not applicable (already optimized / non-hybrid)",
            }
        )

    # ------------------------------------------------------------------
    # Rung 2: Add Rooftop Solar (PV-KIT-1KW + GT Inverter if home_ups)
    # ------------------------------------------------------------------
    max_roof_kwp = int(roof_sqft // 100.0)
    max_bill_kwp = max(1, int(round(est_total_kwh / max(area_yield * 30.0, 1.0))))
    target_kwp = min(max_roof_kwp, max_bill_kwp)

    if max_roof_kwp <= 0:
        rungs.append(
            {
                "Rung": "2. Add Rooftop Solar",
                "Recommended_SKU": "PV-KIT-1KW (Blocked)",
                "Upfront_Cost_INR": 0,
                "Subsidy_INR": 0,
                "Net_Cost_INR": 0,
                "Monthly_Saving_INR": 0,
                "Payback_Months": "N/A",
                "Outage_Cover_Hrs": cover_0,
                "Fits_Budget": False,
                "Provenance_Tags": "[Assumed]",
                "Verdict_Note": "Insufficient roof (<100 sq ft)",
            }
        )
    else:
        # Pick largest affordable kWp up to target_kwp (or show 1 kWp if budget is too low)
        chosen_kwp = 0
        chosen_inv_sku = ""
        chosen_upfront = 0.0
        chosen_sub = 0.0
        for k_try in range(max(1, target_kwp), 0, -1):
            inv_cost = 0.0
            inv_sku = ""
            if sys_type == "home_ups":
                inv_sku = "HELIOS-GT-3K" if k_try <= 3 else "HELIOS-GT-5K"
                inv_cost = float(skus[inv_sku]["price_inr"])
            up = k_try * pv_kw_price + inv_cost
            sub = calculate_pm_surya_ghar_subsidy(k_try)
            if up - sub <= budget:
                chosen_kwp = k_try
                chosen_inv_sku = inv_sku
                chosen_upfront = up
                chosen_sub = sub
                break

        if chosen_kwp == 0:
            k_try = 1
            inv_sku = "HELIOS-GT-3K" if sys_type == "home_ups" else ""
            inv_cost = float(skus[inv_sku]["price_inr"]) if inv_sku else 0.0
            up = k_try * pv_kw_price + inv_cost
            sub = calculate_pm_surya_ghar_subsidy(k_try)
            net_c = up - sub
            gen_kwh_mo = k_try * area_yield * 30.0 * 0.85
            sav_2 = round(max(0.0, kwh_to_bill(est_total_kwh) - kwh_to_bill(max(0.0, est_total_kwh - gen_kwh_mo))))
            pb_2 = round(net_c / sav_2, 1) if sav_2 > 0 else "N/A"
            sku_txt = f"1x PV-KIT-1KW + {inv_sku}" if inv_sku else "1x PV-KIT-1KW"
            rungs.append(
                {
                    "Rung": "2. Add Rooftop Solar",
                    "Recommended_SKU": sku_txt,
                    "Upfront_Cost_INR": int(round(up)),
                    "Subsidy_INR": int(round(sub)),
                    "Net_Cost_INR": int(round(net_c)),
                    "Monthly_Saving_INR": int(sav_2),
                    "Payback_Months": pb_2,
                    "Outage_Cover_Hrs": cover_0,
                    "Fits_Budget": False,
                    "Provenance_Tags": "[Measured] [Sourced] [Derived] [Assumed]",
                    "Verdict_Note": f"Exceeds ₹{budget:,.0f} budget (minimum 1 kWp net cost ₹{net_c:,.0f})",
                }
            )
        else:
            net_c = chosen_upfront - chosen_sub
            gen_kwh_mo = chosen_kwp * area_yield * 30.0 * 0.85
            sav_2 = round(max(0.0, kwh_to_bill(est_total_kwh) - kwh_to_bill(max(0.0, est_total_kwh - gen_kwh_mo))))
            pb_2 = round(net_c / sav_2, 1) if sav_2 > 0 else "N/A"
            sku_txt = (
                f"{chosen_kwp}x PV-KIT-1KW + {chosen_inv_sku}"
                if chosen_inv_sku
                else f"{chosen_kwp}x PV-KIT-1KW"
            )
            rungs.append(
                {
                    "Rung": "2. Add Rooftop Solar",
                    "Recommended_SKU": sku_txt,
                    "Upfront_Cost_INR": int(round(chosen_upfront)),
                    "Subsidy_INR": int(round(chosen_sub)),
                    "Net_Cost_INR": int(round(net_c)),
                    "Monthly_Saving_INR": int(sav_2),
                    "Payback_Months": pb_2,
                    "Outage_Cover_Hrs": cover_0,
                    "Fits_Budget": True,
                    "Provenance_Tags": "[Measured] [Sourced] [Derived] [Assumed]",
                    "Verdict_Note": (
                        f"Adds {chosen_kwp} kWp (~{gen_kwh_mo:.0f} kWh/mo at {area_yield:.2f} kWh/kWp/d); "
                        f"₹{chosen_sub:,.0f} PM Surya Ghar subsidy"
                    ),
                }
            )

    # ------------------------------------------------------------------
    # Rung 3: Resize Battery / Inverter (Backup Resilience)
    # ------------------------------------------------------------------
    req_w = never_off_w * 1.15
    req_kwh = critical_kw * max(p90_outage * 1.5, 2.5)

    need_inv_upgrade = (sys_type == "grid_tie_solar") or (existing_rated_w < req_w)
    if not need_inv_upgrade:
        inv3_sku = f"Keep {card['sku']}"
        inv3_cost = 0.0
        inv3_v = float(card["system_voltage_v"]) if pd.notna(card["system_voltage_v"]) else 24.0
    else:
        inv_pool = catalogue_df[
            (catalogue_df["category"].isin(["home_ups", "solar_hybrid"]))
            & (catalogue_df["rated_w"] >= req_w)
        ]
        if sys_type == "solar_hybrid":
            hyb_pool = inv_pool[inv_pool["category"] == "solar_hybrid"]
            if not hyb_pool.empty:
                inv_pool = hyb_pool
        inv3_row = inv_pool.sort_values("price_inr").iloc[0]
        inv3_sku = str(inv3_row["sku"])
        inv3_cost = float(inv3_row["price_inr"])
        inv3_v = float(inv3_row["system_voltage_v"])

    # Determine battery addition or replacement
    if not need_inv_upgrade and existing_kwh >= req_kwh and float(card["E03_count"]) == 0:
        bat3_sku = "Keep existing battery"
        bat3_cost = 0.0
        new_kwh_3 = existing_kwh
    elif not need_inv_upgrade and sys_type == "solar_hybrid" and existing_kwh < req_kwh:
        # Parallel LFP expansion pack on existing 48V/24V hybrid
        add_needed = req_kwh - existing_kwh
        bat3_sku, bat3_cost, added_kwh = _pick_battery_for_voltage(
            catalogue_df, inv3_v, max(add_needed, 2.4), prefer_lfp=True
        )
        new_kwh_3 = existing_kwh + added_kwh
    else:
        bat3_sku, bat3_cost, new_kwh_3 = _pick_battery_for_voltage(
            catalogue_df, inv3_v, req_kwh, prefer_lfp=(inv3_v >= 24.0)
        )

    up3 = inv3_cost + bat3_cost
    cover_3 = round(new_kwh_3 / critical_kw, 1)
    fits_3 = up3 <= budget
    p95_val = float(card["p95_load_w"]) if pd.notna(card["p95_load_w"]) else never_off_w
    if not need_inv_upgrade and existing_kwh >= req_kwh and float(card["E03_count"]) == 0:
        note_3 = f"Current hardware already meets {req_w:.0f}W & {req_kwh:.1f} kWh target"
    elif p95_val > existing_rated_w and not need_inv_upgrade:
        note_3 = (
            f"Covers {cover_3:.1f}h at {never_off_w:.0f}W critical load; isolate non-critical AC "
            f"(measured p95={p95_val:.0f}W > {existing_rated_w:.0f}W)"
        )
    else:
        note_3 = (
            f"Delivers {cover_3:.1f}h backup cover ({new_kwh_3:.2f} kWh) at {never_off_w:.0f}W"
            + ("" if fits_3 else f" (Exceeds ₹{budget:,.0f} budget)")
        )

    rungs.append(
        {
            "Rung": "3. Resize Battery / Inverter",
            "Recommended_SKU": f"{inv3_sku} + {bat3_sku}",
            "Upfront_Cost_INR": int(round(up3)),
            "Subsidy_INR": 0,
            "Net_Cost_INR": int(round(up3)),
            "Monthly_Saving_INR": 0,
            "Payback_Months": "Backup only (no bill ROI)",
            "Outage_Cover_Hrs": cover_3,
            "Fits_Budget": bool(fits_3),
            "Provenance_Tags": "[Measured] [Sourced] [Derived]",
            "Verdict_Note": note_3,
        }
    )

    # ------------------------------------------------------------------
    # Rung 4: Upgrade to Solar Hybrid (PV + Hybrid Inverter + LFP)
    # ------------------------------------------------------------------
    min_hyb_w = max(req_w, existing_rated_w if sys_type == "solar_hybrid" else 1400.0)
    hyb_inv_pool = catalogue_df[
        (catalogue_df["category"] == "solar_hybrid")
        & (catalogue_df["rated_w"] >= min_hyb_w)
    ].sort_values("price_inr")

    best_r4 = None
    for _, h_cand in hyb_inv_pool.iterrows():
        h_sku = str(h_cand["sku"])
        h_cost = 0.0 if str(card["sku"]) == h_sku else float(h_cand["price_inr"])
        h_v = float(h_cand["system_voltage_v"])
        h_max_pv_kw = int(float(h_cand["max_pv_wp"]) // 1000.0)

        b4_sku, b4_cost, b4_kwh = _pick_battery_for_voltage(
            catalogue_df, h_v, max(req_kwh, 2.43), prefer_lfp=True
        )
        k_cap = min(max_roof_kwp, max_bill_kwp, max(1, h_max_pv_kw)) if max_roof_kwp > 0 else 0
        chosen_k4 = k_cap
        if k_cap > 0:
            for k_try in range(k_cap, 0, -1):
                u_try = h_cost + b4_cost + k_try * pv_kw_price
                s_try = calculate_pm_surya_ghar_subsidy(k_try)
                if (u_try - s_try) <= budget:
                    chosen_k4 = k_try
                    break
        up_try = h_cost + b4_cost + chosen_k4 * pv_kw_price
        sub_try = calculate_pm_surya_ghar_subsidy(chosen_k4)
        net_try = up_try - sub_try
        fits_try = net_try <= budget
        cand_tuple = (
            1 if fits_try else 0,
            chosen_k4,
            -net_try,
            h_sku,
            b4_sku,
            b4_kwh,
            chosen_k4,
            up_try,
            sub_try,
            net_try,
            fits_try,
        )
        if best_r4 is None or cand_tuple[:3] > best_r4[:3]:
            best_r4 = cand_tuple

    _, _, _, hyb_sku, bat4_sku, bat4_kwh, kwp_4, best_up4, best_sub4, net_4, fits_4 = best_r4
    total_pv_kw4 = kwp_4 + (existing_pv_wp / 1000.0 if sys_type == "solar_hybrid" else 0.0)
    gen4_mo = kwp_4 * area_yield * 30.0 * 0.85
    sav_4 = round(max(0.0, kwh_to_bill(est_total_kwh) - kwh_to_bill(max(0.0, est_total_kwh - gen4_mo))))
    pb_4 = round(net_4 / sav_4, 1) if sav_4 > 0 else "Backup only (no new PV)"
    cover_4 = round(max(bat4_kwh, existing_kwh if str(card["sku"]) == hyb_sku else bat4_kwh) / critical_kw, 1)
    sku4_txt = (
        f"{hyb_sku} + {bat4_sku} + {kwp_4}x PV-KIT-1KW"
        if kwp_4 > 0
        else f"{hyb_sku} + {bat4_sku} (No new PV)"
    )
    rungs.append(
        {
            "Rung": "4. Upgrade to Solar Hybrid",
            "Recommended_SKU": sku4_txt,
            "Upfront_Cost_INR": int(round(best_up4)),
            "Subsidy_INR": int(round(best_sub4)),
            "Net_Cost_INR": int(round(net_4)),
            "Monthly_Saving_INR": int(sav_4),
            "Payback_Months": pb_4,
            "Outage_Cover_Hrs": cover_4,
            "Fits_Budget": bool(fits_4),
            "Provenance_Tags": "[Measured] [Sourced] [Derived] [Assumed]",
            "Verdict_Note": (
                f"{cover_4:.1f}h LFP backup + {total_pv_kw4:.1f} kWp solar"
                + ("" if fits_4 else f" (Exceeds ₹{budget:,.0f} budget)")
            ),
        }
    )

    ladder_df = pd.DataFrame(rungs)

    # ------------------------------------------------------------------
    # Honest Verdict Selection & Sensitivity Check
    # ------------------------------------------------------------------
    rung1 = rungs[1]
    rung2 = rungs[2]
    rung3 = rungs[3]
    rung4 = rungs[4]

    if rung1["Monthly_Saving_INR"] > 100:
        recommended_rung = rung1["Rung"]
        sensitivity_note = (
            f"Verdict holds at any positive tariff (>₹0/kWh) because changing output_priority "
            f"costs ₹0 hardware (or ₹600 technician visit) and saves ~₹{rung1['Monthly_Saving_INR']:,}/mo."
        )
    elif adequate_backup and (not rung2["Fits_Budget"] or rung2["Net_Cost_INR"] == 0):
        recommended_rung = rungs[0]["Rung"]
        sensitivity_note = (
            f"Verdict holds unless roof space >=100 sq ft unlocks rooftop solar OR "
            f"critical load rises above {int(existing_kwh * 1000 / max(p90_outage * 1.5, 2.0)):,} W."
        )
    elif rung4["Fits_Budget"] and isinstance(rung4["Payback_Months"], float) and rung4["Payback_Months"] <= 60.0 and (
        not adequate_backup or float(card["hot_hours"] if pd.notna(card["hot_hours"]) else 0.0) > 200.0
    ):
        recommended_rung = rung4["Rung"]
        flip_bill = _find_payback_flip_bill(
            net_cost=rung4["Net_Cost_INR"],
            gen_kwh_mo=max(1.0, kwp_4 * area_yield * 30.0 * 0.85),
            max_payback_months=72.0,
        )
        sensitivity_note = (
            f"Verdict holds unless grid tariff drops >20% or monthly bill falls below "
            f"₹{flip_bill:,.0f}/mo (at which point payback exceeds 72 months -> Buy Nothing)."
        )
    elif rung2["Fits_Budget"] and isinstance(rung2["Payback_Months"], float) and rung2["Payback_Months"] <= 60.0:
        recommended_rung = rung2["Rung"]
        flip_bill = _find_payback_flip_bill(
            net_cost=rung2["Net_Cost_INR"],
            gen_kwh_mo=max(
                1.0,
                float(rung2["Monthly_Saving_INR"])
                / TARIFF_AND_SUBSIDY_SOURCES["kerc_bescom_lt1"]["effective_marginal_inr_per_kwh"],
            ),
            max_payback_months=72.0,
        )
        sensitivity_note = (
            f"Verdict holds unless grid tariff drops >20% or monthly bill falls below "
            f"₹{flip_bill:,.0f}/mo (payback >72 months flips to Buy Nothing)."
        )
    elif rung3["Fits_Budget"] and rung3["Net_Cost_INR"] > 0 and not adequate_backup:
        recommended_rung = rung3["Rung"]
        sensitivity_note = (
            f"Verdict holds for resilience regardless of electricity tariff (backup-only sizing for "
            f"{never_off_w:.0f}W across {outage_hrs_yr:.0f}h/yr area outages); flips to Buy Nothing "
            f"if critical load drops below {int(existing_kwh * 1000 / max(p90_outage * 1.5, 2.0)):,} W."
        )
    else:
        recommended_rung = rungs[0]["Rung"]
        sensitivity_note = (
            "Verdict holds under current inputs; paid options either exceed budget or exceed 72-month payback."
        )

    return {
        "device_id": device_id,
        "area": area_name,
        "system_type": sys_type,
        "model": str(card["model"]),
        "recommended_rung": recommended_rung,
        "ladder_df": ladder_df,
        "sanity_check": sanity_check,
        "sensitivity_note": sensitivity_note,
        "estimated_total_kwh": est_total_kwh,
        "measured_load_kwh": meas_load_kwh,
        "area_yield": area_yield,
        "outage_hours_total": outage_hrs_yr,
        "p90_outage_hrs": p90_outage,
        "sources": TARIFF_AND_SUBSIDY_SOURCES,
    }


def _find_payback_flip_bill(
    net_cost: float, gen_kwh_mo: float, max_payback_months: float = 72.0
) -> float:
    """Find minimum monthly bill (INR) where solar monthly saving maintains <= max_payback_months."""
    req_monthly_sav = net_cost / max(max_payback_months, 1.0)
    for bill in range(400, 15000, 100):
        kwh = bill_to_kwh(float(bill))
        sav = kwh_to_bill(kwh) - kwh_to_bill(max(0.0, kwh - gen_kwh_mo))
        if sav >= req_monthly_sav:
            return float(bill)
    return 15000.0


def main() -> None:
    cards_df = pd.read_parquet(CARDS_PATH)
    catalogue_df = pd.read_csv(CATALOGUE_PATH)
    area_df = pd.read_csv(AREA_PATH)

    print("=== Home Ledger Part 4 Advisor CLI Verification ===")
    for dev_id, preset in PRESET_HOUSEHOLDS.items():
        res = evaluate_household(dev_id, cards_df, catalogue_df, preset, area_df=area_df)
        print(f"\n--- {preset['label']} ---")
        print(f"Recommended: {res['recommended_rung']}")
        print(f"Sanity:      {res['sanity_check']}")
        print(res["ladder_df"][[
            "Rung", "Recommended_SKU", "Upfront_Cost_INR", "Subsidy_INR",
            "Net_Cost_INR", "Monthly_Saving_INR", "Payback_Months",
            "Outage_Cover_Hrs", "Fits_Budget", "Provenance_Tags"
        ]].to_string(index=False))
        print(f"Sensitivity: {res['sensitivity_note']}")
        assert "0. Buy Nothing (Current)" in res["ladder_df"]["Rung"].values

    # Edge-case verification: budget=0 and low bill=500 and grid_tie_solar
    res_zero_budget = evaluate_household(
        "SV-0036",
        cards_df,
        catalogue_df,
        {"monthly_bill_inr": 500.0, "budget_inr": 0.0, "roof_sqft": 200.0, "never_off_watts": 400.0},
        area_df=area_df,
    )
    assert res_zero_budget["recommended_rung"] == "0. Buy Nothing (Current)"
    assert not bool(res_zero_budget["ladder_df"].loc[2, "Fits_Budget"])

    res_gt = evaluate_household(
        "SV-0042",
        cards_df,
        catalogue_df,
        {"monthly_bill_inr": 4000.0, "budget_inr": 100000.0, "roof_sqft": 200.0, "never_off_watts": 500.0},
        area_df=area_df,
    )
    assert "0. Buy Nothing (Current)" in res_gt["ladder_df"]["Rung"].values
    assert round(kwh_to_bill(bill_to_kwh(3500.0)), 0) == 3500.0
    print("\nAll Part 4 advisor assertions PASSED.")


if __name__ == "__main__":
    main()
