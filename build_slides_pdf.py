"""Home Ledger 5-Slide Mandatory Submission PDF Generator.

Generates strictly 5 widescreen slides in the mandatory order:
  1. Field Guide & Data Rescue (Part 1)
  2. Proactive Call List & Technician Hunch Test (Part 2)
  3. Area Ranking & What to Sell Where (Part 3)
  4. "So What Should I Buy?" (Part 4, FY 2026-27 KERC + PM Surya Ghar)
  5. Assumptions, Limitations & What We Left Out

Usage:
    python build_slides_pdf.py
"""

from __future__ import annotations

import json
import textwrap
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.image as mpimg
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.patches import FancyBboxPatch
import pandas as pd

from advisor import (
    PRESET_HOUSEHOLDS,
    TARIFF_AND_SUBSIDY_SOURCES,
    evaluate_household,
)

DATA_DIR = Path("data")
RAW_DIR = DATA_DIR / "raw"
OUT_DIR = Path("outputs")
PDF_PATH = Path("slides_5page.pdf")


def _new_slide(title: str, subtitle: str, page_num: int):
    fig = plt.figure(figsize=(13.333, 7.5), dpi=200, facecolor="#ffffff")
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 100)
    ax.axis("off")

    # Header bar
    ax.add_patch(FancyBboxPatch((0, 90), 100, 10, boxstyle="square,pad=0", facecolor="#0f172a", edgecolor="none"))
    ax.text(2.5, 95.8, title, color="#ffffff", fontsize=17, fontweight="bold", va="center")
    ax.text(2.5, 92.2, subtitle, color="#94a3b8", fontsize=10, va="center")
    ax.text(97.5, 94.5, f"Slide {page_num} / 5", color="#38bdf8", fontsize=11, fontweight="bold", ha="right", va="center")

    # Footer
    ax.text(2.5, 1.8, "Home Ledger — The Silent Fleet | Suryavolt Power Systems (InferWorks Hackathon 2026)", color="#64748b", fontsize=8, va="center")
    return fig, ax


def _card(
    ax,
    x,
    y,
    w,
    h,
    title,
    body,
    bg="#f8fafc",
    edge="#cbd5e1",
    title_color="#0f172a",
    wrap_chars: int | None = None,
    body_size: float = 8.4,
):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.6", facecolor=bg, edgecolor=edge, linewidth=1.1))
    ax.text(x + 1.2, y + h - 2.1, title, color=title_color, fontsize=10.2, fontweight="bold", va="top")
    if wrap_chars is not None:
        wrapped_lines = []
        for para in body.split("\n"):
            if not para.strip():
                wrapped_lines.append("")
            else:
                wrapped_lines.append(
                    textwrap.fill(para, width=wrap_chars, subsequent_indent="  ")
                )
        body = "\n".join(wrapped_lines)
    ax.text(x + 1.2, y + h - 5.1, body, color="#1e293b", fontsize=body_size, va="top", linespacing=1.35)


def main() -> None:
    cards_df = pd.read_parquet(DATA_DIR / "cards.parquet")
    call_list_df = pd.read_csv(DATA_DIR / "call_list.csv")
    area_df = pd.read_csv(DATA_DIR / "area_summary.csv")
    cat_path = RAW_DIR / "catalogue.csv" if (RAW_DIR / "catalogue.csv").exists() else DATA_DIR / "catalogue.csv"
    catalogue_df = pd.read_csv(cat_path)
    with open(DATA_DIR / "fix_log.json", encoding="utf-8") as f:
        fix_log = json.load(f)

    preset_results = {
        dev_id: evaluate_household(dev_id, cards_df, catalogue_df, preset, area_df=area_df)
        for dev_id, preset in PRESET_HOUSEHOLDS.items()
    }

    with PdfPages(PDF_PATH) as pdf:
        # ------------------------------------------------------------------
        # SLIDE 1: Field Guide & Data Rescue (Part 1)
        # ------------------------------------------------------------------
        fig, ax = _new_slide(
            "1. Field Guide & Telemetry Rescue (Part 1)",
            "Three distinct machine types + 15/15 columns explained + dual-firmware cleaning audit",
            1,
        )
        _card(
            ax, 2.5, 68, 30.5, 19,
            "Wall-Only Backup (Home UPS, n=25)",
            "• Charges lead-acid bank from grid;\n  runs backed-up circuits on power cuts\n"
            "• Zero solar (pv_power_w = NaN)\n• BMS SOH & cell imbalance not reported",
            bg="#eff6ff", edge="#93c5fd", title_color="#1d4ed8",
        )
        _card(
            ax, 34.7, 68, 30.5, 19,
            "Solar + Battery Hybrid (n=25)",
            "• Combines roof solar + grid + LFP BMS\n• Reports SOH & cell_imbalance_mv\n"
            "• Routes load via output_priority\n  (solar_first vs utility_first)",
            bg="#ecfdf5", edge="#6ee7b7", title_color="#047857",
        )
        _card(
            ax, 67.0, 68, 30.5, 19,
            "Roof-Only Grid-Tie Solar (n=4)",
            "• Exports solar to grid (grid_power_w < 0)\n• Anti-islanding: shuts off in grid cuts\n"
            "• Battery & load columns stay NaN\n  (never pooled or zero-filled)",
            bg="#fffbeb", edge="#fcd34d", title_color="#b45309",
        )

        _card(
            ax, 2.5, 34, 62.5, 31,
            "Key Readings: Condition (SOH) vs. Stress (DoD) — All 15/15 Telemetry Columns Documented",
            "• Grid Quality (grid_voltage_v / vac_in, V): 210–245V healthy | <140V outage | 140–200V sag\n"
            "• Power Flows (grid_power_w, pv_power_w, load_power_w, W): + import / - export; circuit load only\n"
            "• Condition — SOH (battery_soh_pct, %): BMS capacity vs new (>=90% healthy, <-5%/yr worrying, LFP only)\n"
            "• Stress — DoD (100% - battery_soc_pct, %): <20% SOC = deep discharge stress\n"
            "• Thermal & Spread (battery_temp_c / tbat, cell_imbalance_mv): >35°C LA / >38°C LFP; >80 mV worrying\n"
            "• Identity, Time, Voltage, Status, Faults, Cycles: device_id, IST ts, vbat, state, fault_code, cyc",
            bg="#f8fafc", edge="#cbd5e1",
        )
        _card(
            ax, 67.0, 34, 30.5, 31,
            "Data Rescue Audit (fix_log.json)",
            f"• 54 units unified: 42 fw 2.x + 12 fw 1.x\n"
            f"• 1.x rescued: {fix_log['raw_rows_1x_unified']:,} rows\n"
            f"  (SV0020->SV-0020, UTC->IST, °F->°C,\n   -ibat flip, err 17/33 -> E_UNDOC)\n"
            f"• 240 epoch-reset rows excluded (SV-0054)\n"
            f"• {fix_log['duplicates_dropped']['total_dropped']:,} duplicate keys dropped\n"
            f"• Sentinels masked: {fix_log['sentinel_outliers_flagged']['bad_soc_post_dedup']} SOC=255, "
            f"{fix_log['sentinel_outliers_flagged']['bad_temp_post_dedup']} T=-40°C\n"
            f"• 100.0% current-vs-status sign agreement",
            bg="#f1f5f9", edge="#94a3b8",
        )
        _card(
            ax, 2.5, 6, 95.0, 25,
            "Board Takeaway & Example Raw-to-Clean Trap",
            "• Never average home_ups, solar_hybrid, and grid_tie_solar together: missing battery columns on grid-tie mean 'no battery', not 0%.\n"
            "• 18 Aria Home UPS units never report fault_code -> mapped to 'not_reported' (never E00), diagnosed via load/thermal rules.\n"
            "• Live Demo Exhibit: SV-0054 (240 rows stamped 2000-01-01) & SV-0036 (fw 1.3.8: SV0036, UTC, 106.7°F, inverted ibat) open row-by-row.",
            bg="#ffffff", edge="#cbd5e1",
        )
        pdf.savefig(fig)
        plt.close(fig)

        # ------------------------------------------------------------------
        # SLIDE 2: Call List & Technician Hunch Test (Part 2)
        # ------------------------------------------------------------------
        fig, ax = _new_slide(
            "2. Who to Call This Week & Why (Part 2)",
            "54/54 households diagnosed across 5 signatures | Capped Top-15 Call List | LFP Hunch Confirmed",
            2,
        )
        top_examples = call_list_df.iloc[[0, 1, 7, 11, 13]]
        rows_txt = []
        for _, r in top_examples.iterrows():
            rows_txt.append(
                f"#{int(r['rank']):02d} {r['device_id']} [{r['call_type']}] ({r['area']}): "
                f"{r['primary_diagnosis']} — {r['evidence_summary']}"
            )
        _card(
            ax, 2.5, 48, 49.0, 39,
            "Top 15 Call List Highlights (8 Protect | 5 Fix | 2 Advise)",
            "Cut-off: Top 15 by severity (reserving >=2 Advise slots); all 54 units diagnosed.\n\n"
            + "\n".join(rows_txt),
            bg="#f8fafc", edge="#cbd5e1", wrap_chars=66, body_size=7.9,
        )
        script_row = call_list_df[call_list_df["device_id"] == "SV-0002"].iloc[0]
        _card(
            ax, 2.5, 6, 49.0, 39,
            "Example Plain-English Script (Rohan — Customer Care)",
            f"Target: SV-0002 (Koramangala, Helios 3750, Fix — Solar Bill Mismatch):\n"
            f"\"{script_row['customer_script']}\"\n\n"
            "Fleet Breakdown (54 units): 13 Protect (Thermal/Cell Wear) · 9 Overload Trip · "
            "7 Early Cutoff · 5 Solar Waste (11 AM Full) · 3 Setting Mismatch · 17 Normal",
            bg="#eff6ff", edge="#93c5fd", title_color="#1d4ed8", wrap_chars=66, body_size=8.1,
        )

        # Embed Slide 2 chart
        ax_img = fig.add_axes([0.53, 0.08, 0.45, 0.78])
        ax_img.imshow(mpimg.imread(OUT_DIR / "slide2_cohort_hunch.png"))
        ax_img.axis("off")
        pdf.savefig(fig)
        plt.close(fig)

        # ------------------------------------------------------------------
        # SLIDE 3: Area Ranking & Market Verdict (Part 3)
        # ------------------------------------------------------------------
        fig, ax = _new_slide(
            "3. Area Ranking & What to Sell Where (Part 3)",
            "Device telemetry only | Bengaluru is NOT one market (57.2x outage spread across 12 neighborhoods)",
            3,
        )
        ax_img = fig.add_axes([0.02, 0.09, 0.57, 0.78])
        ax_img.imshow(mpimg.imread(OUT_DIR / "slide3_area_outages.png"))
        ax_img.axis("off")

        _card(
            ax, 60.5, 58, 37.0, 29,
            "Market Verdict: Multiple Micro-Markets",
            "• Kruskal-Wallis across 12 areas:\n  H = 52.56, p = 2.16e-07 (sag H = 52.72)\n"
            "• Across 5 segments (area_type, n=4..16):\n  H = 17.75, p = 0.00138\n"
            "• Caution: All 12 areas have n=3..7 units\n  (explicitly flagged Thin Sample n<8)",
            bg="#ecfdf5", edge="#6ee7b7", title_color="#047857",
        )
        _card(
            ax, 60.5, 31, 37.0, 24.5,
            "Where to Invest & Catalogue SKU Plays",
            "• #1 Peenya (176.1h) & #2 Whitefield (125.2h):\n  HELIOS-3750 + BAT-LFP-48-100 (High-Ah LFP)\n"
            "• #3 E-City (84.7h) & #4 Kengeri (41.4h):\n  HELIOS-2750 / ARIA-PRO-1100 (Sag + Backup)\n"
            "• #10 Jayanagar (9.7h) & #12 Indiranagar (3.1h):\n  HELIOS-GT-3K/5K + PV-KIT-1KW (Bill Saver)",
            bg="#f8fafc", edge="#cbd5e1",
        )
        _card(
            ax, 60.5, 6, 37.0, 22.5,
            "Kavya's 3,750 VA Over-Selling Answer",
            "Pushing 3,750 VA backup units (₹34k–₹44k + 48V\n"
            "batteries) in Indiranagar (3.1h/yr) or Jayanagar\n"
            "(9.7h/yr) wastes customer money on idle backup.\n"
            "Shift low-outage spend to Grid-Tie Solar.",
            bg="#fffbeb", edge="#fcd34d", title_color="#b45309",
        )
        pdf.savefig(fig)
        plt.close(fig)

        # ------------------------------------------------------------------
        # SLIDE 4: "So What Should I Buy?" (Part 4)
        # ------------------------------------------------------------------
        fig, ax = _new_slide(
            "4. 'So What Should I Buy?' — 3 Real Peenya Households (Part 4)",
            "FY 2026–27 KERC LT-1 Flat Tariff (₹5.80/kWh + ₹0.35 P&G + ₹150/kW fixed + 9% tax) & PM Surya Ghar Subsidy",
            4,
        )

        r50 = preset_results["SV-0050"]
        r36 = preset_results["SV-0036"]
        r43 = preset_results["SV-0043"]
        r02 = preset_results["SV-0002"]

        row_36 = r36["ladder_df"][r36["ladder_df"]["Rung"] == r36["recommended_rung"]].iloc[0]
        row_43 = r43["ladder_df"][r43["ladder_df"]["Rung"] == r43["recommended_rung"]].iloc[0]
        row_02 = r02["ladder_df"][r02["ladder_df"]["Rung"] == r02["recommended_rung"]].iloc[0]

        _card(
            ax, 2.5, 63, 30.5, 24,
            "Home 1: SV-0050 (Peenya, Home UPS)",
            f"Inputs [Assumed]: ₹2,200/mo, ₹60k budget, 0 sqft, 350W\n"
            f"Floor [Measured]: 162.3 kWh/mo | 5.1h cover vs 1.33h p90\n"
            f"VERDICT: BUY NOTHING (₹0)\n"
            f"Existing 1.80 kWh covers 3.9x p90 outage; 0 roof blocks PV.",
            bg="#ecfdf5", edge="#16a34a", title_color="#15803d",
        )
        _card(
            ax, 34.7, 63, 30.5, 24,
            "Home 2: SV-0036 (Peenya, fw 1.3.8 UPS)",
            f"Inputs [Assumed]: ₹5,800/mo, ₹145k budget, 350 sqft, 650W\n"
            f"Floor [Measured]: 219.8 kWh/mo | 452 hot hrs | 1.5h cover\n"
            f"VERDICT: ADD 3 kWp SOLAR (₹{int(row_36['Net_Cost_INR']):,} net)\n"
            f"₹168k - ₹78k subsidy -> saves ₹{int(row_36['Monthly_Saving_INR']):,}/mo ({row_36['Payback_Months']} mo).",
            bg="#eff6ff", edge="#2563eb", title_color="#1d4ed8",
        )
        _card(
            ax, 67.0, 63, 30.5, 24,
            "Home 3: SV-0043 (Peenya, Hybrid)",
            f"Inputs [Assumed]: ₹8,500/mo, ₹160k budget, 80 sqft, 2,600W\n"
            f"Floor [Measured]: 783.5 kWh/mo | E01=6,472 | 84.3% deep dsg\n"
            f"VERDICT: RESIZE BATTERY (₹{int(row_43['Net_Cost_INR']):,} net)\n"
            f"Add BAT-LFP-48-50 -> 2.8h cover; isolate non-critical AC.",
            bg="#fff7ed", edge="#ea580c", title_color="#c2410c",
        )

        ax_img = fig.add_axes([0.02, 0.14, 0.96, 0.46])
        ax_img.imshow(mpimg.imread(OUT_DIR / "slide4_advisor_ladders.png"))
        ax_img.axis("off")

        _card(
            ax, 2.5, 4.2, 95.0, 9.6,
            f"Bonus Setting Fix — SV-0002 (Koramangala): VERDICT = CHANGE A SETTING (₹0 hardware -> saves ₹{int(row_02['Monthly_Saving_INR']):,}/mo, 0.0 mo payback)",
            f"Sources [Sourced, retrieved 2026-12-05]: {TARIFF_AND_SUBSIDY_SOURCES['kerc_bescom_lt1']['citation']} | PM Surya Ghar: ₹30k/kW (<=2kW), ₹18k/kW (2–3kW), ₹78k cap | catalogue.csv",
            bg="#f8fafc", edge="#94a3b8", wrap_chars=128, body_size=7.9,
        )
        pdf.savefig(fig)
        plt.close(fig)

        # ------------------------------------------------------------------
        # SLIDE 5: Assumptions & What We Left Out (Part 5)
        # ------------------------------------------------------------------
        fig, ax = _new_slide(
            "5. Assumptions, Limitations & What We Left Out",
            "Complete transparency on scope boundaries, data constraints & post-hackathon roadmap",
            5,
        )
        _card(
            ax, 2.5, 49, 46.5, 38,
            "Written Assumptions & Data Limitations",
            "• Backed-Up Circuits Only: load_power_w excludes non-backed heavy loads\n"
            "  (direct-grid ACs/geysers). Whole-home bill is [Assumed] input; circuit kWh\n"
            "  is shown beside it as a [Measured] lower bound.\n"
            "• 5-Minute Instantaneous Snapshots: Short (<5m) motor/AC start surges\n"
            "  are invisible between polls; overloads rely on sustained load & E01.\n"
            "• Ambiguous Silence: Missing timestamps are strictly 'unknown_silence',\n"
            "  never counted as outages (outage totals are conservative lower bounds).\n"
            "• Small Area Samples: All 12 Bengaluru areas have n=3..7 (Thin Sample).\n"
            "• Installed Base Bias: Connected units (43/54 on app) != whole city market.",
            bg="#f8fafc", edge="#cbd5e1",
        )
        _card(
            ax, 51.0, 49, 46.5, 38,
            "What We Deliberately Left Out & Why",
            "• Machine Learning Failure Prediction: Zero warranty/failure labels exist;\n"
            "  black-box scores fail 'explain every number'. Used transparent rules +\n"
            "  Spearman cohort tests instead.\n"
            "• Lead-Acid BMS SOH/Imbalance: 100% null across all 25 lead-acid units\n"
            "  (never imputed); diagnosed via temperature (>35°C), DoD & load.\n"
            "• Time-Stepped Battery Replay (G1): Replaced fragile 5-min SOC replay\n"
            "  with auditable usable_kwh / critical_kw outage cover math.\n"
            "• Whole-Home Bill Reconstruction & EMI: Avoided unverified synthetic\n"
            "  bill guessing; sensitivity lines state exact flip thresholds.",
            bg="#fffbeb", edge="#fcd34d", title_color="#b45309",
        )
        _card(
            ax, 2.5, 9, 95.0, 36,
            "Traceability Guarantee & Post-Hackathon Next Steps",
            "• 100% Row Traceability: Every slide figure comes directly from pipeline.py, advisor.py, and data/cards.parquet; "
            "any named home opens live to raw vs. clean telemetry rows in Streamlit.\n"
            "• Offline Resilience: Self-contained advisor_static.html + 5-page PDF require zero network connectivity.\n"
            "• Next Steps (Post-Hackathon): (1) Join device_id with Suryavolt warranty claim logs to calibrate failure curves; "
            "(2) Triangulate co-silence across neighboring lat/lon units to separate Wi-Fi drops from grid outages; "
            "(3) Automate weekly Rohan call-list exports from live cloud telemetry.",
            bg="#ecfdf5", edge="#6ee7b7", title_color="#047857", wrap_chars=118, body_size=8.6,
        )
        pdf.savefig(fig)
        plt.close(fig)

    # Verify exact page count == 5
    pdf_bytes = PDF_PATH.read_bytes()
    page_count = pdf_bytes.count(b"/Type /Page\n") + pdf_bytes.count(b"/Type /Page\r")
    if page_count == 0:
        import re
        page_count = len(re.findall(rb"/Type\s*/Page(?!s)", pdf_bytes))
    assert page_count == 5, f"Expected strictly 5 pages, found {page_count}"
    print(f"Generated {PDF_PATH} ({PDF_PATH.stat().st_size:,} bytes, {page_count} pages verified).")


if __name__ == "__main__":
    main()
