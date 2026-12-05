"""Home Ledger static 300-DPI PNG chart exporter & offline HTML fallback.

Usage:
    python export_charts.py

Outputs:
    - outputs/slide2_cohort_hunch.png
    - outputs/slide3_area_outages.png
    - outputs/slide4_advisor_ladders.png
    - outputs/advisor_static.html
"""

from __future__ import annotations

import html
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from advisor import (
    PRESET_HOUSEHOLDS,
    TARIFF_AND_SUBSIDY_SOURCES,
    evaluate_household,
)

DATA_DIR = Path("data")
RAW_DIR = DATA_DIR / "raw"
OUT_DIR = Path("outputs")


def export_slide2_cohort_hunch(cards_df: pd.DataFrame, fix_log: dict, out_path: Path) -> None:
    """Export Slide 2 LFP cohort hunch scatter + trend chart (300 dpi)."""
    lfp = cards_df[cards_df["battery_chemistry"] == "lfp"].dropna(
        subset=["imbalance_p90_mv", "soh_slope_per_yr"]
    )
    h3750 = lfp[lfp["model"] == "Suryavolt Helios 3750"]
    other = lfp[lfp["model"] != "Suryavolt Helios 3750"]

    h_stats = fix_log["cohort_hunch_test"]["helios_3750_lfp"]["exposures"]["imbalance_p90_mv"]
    p_stats = fix_log["cohort_hunch_test"]["pooled_lfp"]["exposures"]["imbalance_p90_mv"]

    fig, ax = plt.subplots(figsize=(8.5, 5.2), dpi=300)
    ax.scatter(
        other["imbalance_p90_mv"],
        other["soh_slope_per_yr"],
        s=70,
        alpha=0.8,
        color="#64748b",
        label=f"Other LFP Hybrids (n={len(other)})",
        zorder=3,
    )
    ax.scatter(
        h3750["imbalance_p90_mv"],
        h3750["soh_slope_per_yr"],
        s=95,
        color="#0f766e",
        edgecolors="#042f2e",
        linewidth=0.8,
        label=f"Suryavolt Helios 3750 Cohort (n={len(h3750)})",
        zorder=4,
    )

    # Trend line on Helios 3750 cohort & pooled LFP
    x_h = h3750["imbalance_p90_mv"].to_numpy(dtype=float)
    y_h = h3750["soh_slope_per_yr"].to_numpy(dtype=float)
    m_h, b_h = np.polyfit(x_h, y_h, 1)
    xs = np.linspace(lfp["imbalance_p90_mv"].min() - 3, lfp["imbalance_p90_mv"].max() + 3, 100)
    ax.plot(xs, m_h * xs + b_h, color="#0f766e", linestyle="--", linewidth=1.8, label="Helios 3750 linear trend")

    # Annotate top wear outliers without overlap
    offsets = {"SV-0044": (6, -4), "SV-0017": (6, -4), "SV-0038": (-42, -10)}
    for _, row in lfp.sort_values("soh_slope_per_yr").head(3).iterrows():
        ox, oy = offsets.get(row["device_id"], (6, -4))
        ax.annotate(
            row["device_id"],
            (row["imbalance_p90_mv"], row["soh_slope_per_yr"]),
            xytext=(ox, oy),
            textcoords="offset points",
            fontsize=8,
            color="#1e293b",
        )

    ax.axhline(-5.0, color="#dc2626", linestyle=":", linewidth=1.2, label="Protect cutoff (-5.0%/yr)")
    ax.set_title(
        "Technician Hunch Test: LFP Cell Imbalance (p90 mV) vs. Annual SOH Slope",
        fontsize=12,
        fontweight="bold",
        pad=12,
    )
    ax.set_xlabel("90th-Percentile Cell Voltage Imbalance (mV)", fontsize=10)
    ax.set_ylabel("Annualized Battery SOH Slope (% / year)", fontsize=10)
    ax.grid(True, linestyle="--", alpha=0.35)
    ax.legend(loc="lower left", fontsize=8.5, frameon=True)

    stats_box = (
        f"Helios 3750 (n={h_stats['n_valid']}): Spearman ρ = {h_stats['spearman_rho']:.3f}, p = {h_stats['p_value']:.4f}\n"
        f"Pooled LFP (n={p_stats['n_valid']}): Spearman ρ = {p_stats['spearman_rho']:.3f}, p = {p_stats['p_value']:.4f}\n"
        f"(lead_acid n=25 excluded: BMS SOH/imbalance 100% null)"
    )
    ax.text(
        0.98,
        0.97,
        stats_box,
        transform=ax.transAxes,
        ha="right",
        va="top",
        fontsize=8.5,
        bbox=dict(boxstyle="round,pad=0.4", facecolor="#f8fafc", edgecolor="#cbd5e1"),
    )
    fig.tight_layout()
    fig.savefig(out_path, dpi=300)
    plt.close(fig)


def export_slide3_area_outages(area_df: pd.DataFrame, fix_log: dict, out_path: Path) -> None:
    """Export Slide 3 Bengaluru area outage ranking chart with n counts & SKU plays (300 dpi)."""
    df_plot = area_df.sort_values("median_outage_hrs", ascending=True).reset_index(drop=True)
    colors = [
        "#b91c1c" if h >= 100 else ("#d97706" if h >= 35 else "#2563eb")
        for h in df_plot["median_outage_hrs"]
    ]

    fig, ax = plt.subplots(figsize=(10.5, 5.8), dpi=300)
    y_pos = np.arange(len(df_plot))
    ax.barh(y_pos, df_plot["median_outage_hrs"], color=colors, height=0.68, edgecolor="#1e293b", linewidth=0.4)

    y_labels = [f"{r['area']} (n={int(r['unit_count'])})" for _, r in df_plot.iterrows()]
    ax.set_yticks(y_pos)
    ax.set_yticklabels(y_labels, fontsize=9.5)

    max_x = float(df_plot["median_outage_hrs"].max())
    for idx, (_, row) in enumerate(df_plot.iterrows()):
        sku_short = str(row["recommended_sku_play"]).split("(")[0].strip()
        if "HELIOS-GT-3K / HELIOS-GT-5K" in sku_short:
            sku_short = "HELIOS-GT-3K/5K + PV-KIT-1KW"
        ax.text(
            float(row["median_outage_hrs"]) + 2.5,
            idx,
            f"{row['median_outage_hrs']:.1f}h  |  {sku_short}",
            va="center",
            fontsize=8,
            color="#0f172a",
        )

    mtest = fix_log["part3_market_test"]
    ax.set_xlim(0, max_x * 1.55)
    ax.set_xlabel("Median Annual Outage Duration (Hours/Year, grid_voltage_v < 140V)", fontsize=10)
    ax.set_title(
        f"Bengaluru Micro-Markets: 57.2x Outage Spread (Kruskal-Wallis H={mtest['kruskal_area_outage_H']:.2f}, p={mtest['kruskal_area_outage_p']:.2e})",
        fontsize=11.5,
        fontweight="bold",
        pad=12,
    )
    ax.grid(axis="x", linestyle="--", alpha=0.35)
    ax.text(
        0.98,
        0.04,
        "All 12 areas have n=3..7 (Thin Sample n<8 flagged); device telemetry only",
        transform=ax.transAxes,
        ha="right",
        va="bottom",
        fontsize=8,
        bbox=dict(boxstyle="round,pad=0.35", facecolor="#fffbeb", edgecolor="#f59e0b"),
    )
    fig.tight_layout()
    fig.savefig(out_path, dpi=300)
    plt.close(fig)


def export_slide4_advisor_ladders(preset_results: list[dict], out_path: Path) -> None:
    """Export Slide 4 visual comparison for the 3 Peenya Industrial Area demo households (300 dpi)."""
    peenya_res = [r for r in preset_results if r["device_id"] in ("SV-0050", "SV-0036", "SV-0043")]
    labels = []
    net_costs = []
    monthly_savs = []
    base_covers = []
    rec_covers = []

    short_map = {
        "0. Buy Nothing (Current)": "Buy Nothing",
        "1. Change a Setting": "Change Setting",
        "2. Add Rooftop Solar": "Add Solar\n(3 kWp)",
        "3. Resize Battery / Inverter": "Resize Battery\n(+LFP)",
        "4. Upgrade to Solar Hybrid": "Solar Hybrid",
    }
    for r in peenya_res:
        ldf = r["ladder_df"]
        rec_row = ldf[ldf["Rung"] == r["recommended_rung"]].iloc[0]
        base_row = ldf.iloc[0]
        short_rung = short_map.get(str(r["recommended_rung"]), str(r["recommended_rung"]).split(". ", 1)[-1])
        labels.append(f"{r['device_id']}\n{short_rung}")
        net_costs.append(float(rec_row["Net_Cost_INR"]) / 1000.0)
        monthly_savs.append(float(rec_row["Monthly_Saving_INR"]))
        base_covers.append(float(base_row["Outage_Cover_Hrs"]))
        rec_covers.append(float(rec_row["Outage_Cover_Hrs"]))

    fig, axes = plt.subplots(1, 3, figsize=(12.2, 4.6), dpi=300)
    x = np.arange(len(labels))

    # Panel 1: Net Upfront Cost (₹k)
    b1 = axes[0].bar(x, net_costs, color=["#16a34a", "#2563eb", "#ea580c"], width=0.55)
    axes[0].set_title("Recommended Net Cost (₹k)", fontsize=10, fontweight="bold")
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(labels, fontsize=8.5)
    axes[0].set_ylabel("INR (Thousands)")
    axes[0].set_ylim(0, max(net_costs + [10]) * 1.25)
    axes[0].grid(axis="y", linestyle="--", alpha=0.35)
    for rect, val in zip(b1, net_costs):
        axes[0].text(rect.get_x() + rect.get_width() / 2, val + 2, f"₹{val:.0f}k", ha="center", fontsize=8.5)

    # Panel 2: Monthly Bill Saving (₹/mo)
    b2 = axes[1].bar(x, monthly_savs, color=["#16a34a", "#2563eb", "#ea580c"], width=0.55)
    axes[1].set_title("Monthly Bill Saving (₹/mo)", fontsize=10, fontweight="bold")
    axes[1].set_xticks(x)
    axes[1].set_xticklabels(labels, fontsize=8.5)
    axes[1].set_ylabel("INR / Month")
    axes[1].set_ylim(0, max(monthly_savs + [500]) * 1.25)
    axes[1].grid(axis="y", linestyle="--", alpha=0.35)
    for rect, val in zip(b2, monthly_savs):
        lbl = f"₹{val:,.0f}" if val > 0 else "₹0\n(Backup)"
        axes[1].text(rect.get_x() + rect.get_width() / 2, val + 60, lbl, ha="center", fontsize=8)

    # Panel 3: Outage Cover Hours (Baseline vs Recommended)
    w = 0.34
    b3a = axes[2].bar(x - w / 2, base_covers, width=w, color="#94a3b8", label="Buy Nothing (Baseline)")
    b3b = axes[2].bar(x + w / 2, rec_covers, width=w, color="#0f766e", label="Recommended")
    axes[2].axhline(1.33, color="#dc2626", linestyle="--", linewidth=1.1, label="Peenya p90 Outage (1.33h)")
    axes[2].set_title("Critical Load Outage Cover (Hrs)", fontsize=10, fontweight="bold")
    axes[2].set_xticks(x)
    axes[2].set_xticklabels(labels, fontsize=8.5)
    axes[2].set_ylabel("Hours Covered")
    axes[2].set_ylim(0, max(rec_covers + base_covers + [2]) * 1.25)
    axes[2].grid(axis="y", linestyle="--", alpha=0.35)
    axes[2].legend(fontsize=7.5, loc="upper right")
    for rect, val in zip(b3b, rec_covers):
        axes[2].text(rect.get_x() + rect.get_width() / 2, val + 0.12, f"{val:.1f}h", ha="center", fontsize=8)

    fig.suptitle(
        "Part 4 Showroom Advisor — 3 Contrasting Households in #1 Area (Peenya Industrial Area)",
        fontsize=11.5,
        fontweight="bold",
        y=1.01,
    )
    fig.tight_layout()
    fig.savefig(out_path, dpi=300, bbox_inches="tight")
    plt.close(fig)


def export_static_html(preset_results: list[dict], out_path: Path) -> None:
    """Export standalone offline HTML backup containing all 4 preset ladders and sources."""
    sections = []
    for res in preset_results:
        preset_meta = PRESET_HOUSEHOLDS[res["device_id"]]
        tbl_html = res["ladder_df"].to_html(index=False, border=0, classes="ladder-table")
        sections.append(
            f"""
            <div class="card">
              <h2>{html.escape(preset_meta['label'])}</h2>
              <p><strong>Inputs [Assumed]:</strong> Bill ₹{preset_meta['monthly_bill_inr']:,.0f}/mo |
                 Budget ₹{preset_meta['budget_inr']:,.0f} |
                 Roof {preset_meta['roof_sqft']:,.0f} sq ft |
                 Never-off {preset_meta['never_off_watts']:,.0f} W</p>
              <p class="verdict"><strong>Recommended Verdict:</strong> {html.escape(res['recommended_rung'])}</p>
              <p><strong>Sanity Check:</strong> {html.escape(res['sanity_check'])}</p>
              {tbl_html}
              <p class="sens"><strong>Sensitivity:</strong> {html.escape(res['sensitivity_note'])}</p>
            </div>
            """
        )

    sources_json = html.escape(json.dumps(TARIFF_AND_SUBSIDY_SOURCES, indent=2))
    doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>Home Ledger — Part 4 Showroom Advisor (Offline Backup)</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; margin: 28px; color: #0f172a; background: #f8fafc; }}
  h1 {{ margin-bottom: 4px; }}
  .sub {{ color: #475569; margin-bottom: 24px; }}
  .card {{ background: #ffffff; border: 1px solid #cbd5e1; border-radius: 8px; padding: 18px 20px; margin-bottom: 22px; }}
  .verdict {{ background: #ecfdf5; border-left: 4px solid #16a34a; padding: 8px 12px; }}
  .sens {{ color: #334155; font-size: 0.92rem; }}
  .ladder-table {{ width: 100%; border-collapse: collapse; font-size: 0.88rem; margin: 12px 0; }}
  .ladder-table th {{ background: #0f172a; color: #ffffff; text-align: left; padding: 8px; }}
  .ladder-table td {{ border-bottom: 1px solid #e2e8f0; padding: 7px 8px; }}
  pre {{ background: #0f172a; color: #e2e8f0; padding: 14px; border-radius: 6px; overflow-x: auto; font-size: 0.84rem; }}
</style>
</head>
<body>
  <h1>Home Ledger — Part 4 Showroom Advisor (Offline Static Backup)</h1>
  <p class="sub">Generated for InferWorks Hackathon 2026 | Provenance: [Measured], [Sourced], [Derived], [Assumed]</p>
  {''.join(sections)}
  <div class="card">
    <h2>Sourced Tariffs, Subsidies &amp; Catalogue References</h2>
    <pre>{sources_json}</pre>
  </div>
</body>
</html>
"""
    out_path.write_text(doc, encoding="utf-8")


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    cards_df = pd.read_parquet(DATA_DIR / "cards.parquet")
    area_df = pd.read_csv(DATA_DIR / "area_summary.csv")
    cat_path = RAW_DIR / "catalogue.csv" if (RAW_DIR / "catalogue.csv").exists() else DATA_DIR / "catalogue.csv"
    catalogue_df = pd.read_csv(cat_path)
    with open(DATA_DIR / "fix_log.json", encoding="utf-8") as f:
        fix_log = json.load(f)

    preset_results = [
        evaluate_household(dev_id, cards_df, catalogue_df, preset, area_df=area_df)
        for dev_id, preset in PRESET_HOUSEHOLDS.items()
    ]

    export_slide2_cohort_hunch(cards_df, fix_log, OUT_DIR / "slide2_cohort_hunch.png")
    export_slide3_area_outages(area_df, fix_log, OUT_DIR / "slide3_area_outages.png")
    export_slide4_advisor_ladders(preset_results, OUT_DIR / "slide4_advisor_ladders.png")
    export_static_html(preset_results, OUT_DIR / "advisor_static.html")

    print("Exported charts & offline HTML backup to outputs/:")
    for p in sorted(OUT_DIR.iterdir()):
        print(f"  - {p.as_posix()} ({p.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
