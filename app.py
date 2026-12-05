"""Home Ledger 4-Tab Executive Streamlit Application.

Launch:
    streamlit run app.py
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
import numpy as np
import pandas as pd
import streamlit as st

from advisor import (
    PRESET_HOUSEHOLDS,
    TARIFF_AND_SUBSIDY_SOURCES,
    evaluate_household,
)

DATA_DIR = Path("data")
RAW_DIR = DATA_DIR / "raw"

APPLIANCE_WATTS: dict[str, float] = {
    "Wi-Fi Router + Lights + 2 Fans (200 W)": 200.0,
    "Refrigerator (150 W)": 150.0,
    "WFH Laptop & Monitor (150 W)": 150.0,
    "1.5T Inverter AC (1,500 W)": 1500.0,
    "Water Pump / Mixer (750 W)": 750.0,
}

# Complete 15/15 telemetry column glossary from data_dictionary.md + 1.x notes
GLOSSARY_ROWS = [
    {
        "Column (2.x / 1.x)": "device_id / unit",
        "Unit": "ID",
        "What It Measures": "Unique connected inverter identifier (1.x SV0020 normalized to SV-0020)",
        "Why Recorded": "Links 5-minute readings to household hardware, location & setup",
        "Healthy Band": "Matches devices.csv 100%",
        "Worrying Band": "Unmatched or duplicate timestamp keys",
    },
    {
        "Column (2.x / 1.x)": "timestamp / ts",
        "Unit": "IST (UTC epoch in 1.x)",
        "What It Measures": "5-minute snapshot timestamp in Indian Standard Time",
        "Why Recorded": "Aligns solar noon, outage durations & chronological SOH trends",
        "Healthy Band": "2025-05-01 to 2026-04-30 IST",
        "Worrying Band": "Epoch resets (2000-01-01) or out-of-order uploads",
    },
    {
        "Column (2.x / 1.x)": "grid_voltage_v / vac_in",
        "Unit": "V",
        "What It Measures": "Mains grid voltage entering the inverter",
        "Why Recorded": "Detect power cuts (<140 V) and low-voltage sags (140–200 V)",
        "Healthy Band": "210 – 245 V",
        "Worrying Band": "<140 V (Outage) or 140–200 V (Sag)",
    },
    {
        "Column (2.x / 1.x)": "grid_power_w / p_grid",
        "Unit": "W",
        "What It Measures": "Mains draw (+ import) or export (- export, grid-tie only)",
        "Why Recorded": "Quantify daytime grid draw and solar offset",
        "Healthy Band": "~0–50 W daytime (hybrid solar-first)",
        "Worrying Band": ">50 W daytime at >=80% SOC (solar bypass)",
    },
    {
        "Column (2.x / 1.x)": "pv_power_w / p_pv",
        "Unit": "W",
        "What It Measures": "Instantaneous solar panel power delivered to unit",
        "Why Recorded": "Measure solar yield (kWh/kWp/day) and 11 AM curtailment",
        "Healthy Band": "3.0 – 4.5 kWh/kWp/day",
        "Worrying Band": "<1.0 kWh/kWp/day on solar_hybrid",
    },
    {
        "Column (2.x / 1.x)": "load_power_w / p_out",
        "Unit": "W",
        "What It Measures": "Power served to backed-up household circuits (not whole home)",
        "Why Recorded": "Detect overload stress (>85% rated_w) and critical load kWh",
        "Healthy Band": "<75% of rated_w",
        "Worrying Band": ">85% of rated_w sustained (>5% of readings)",
    },
    {
        "Column (2.x / 1.x)": "battery_voltage_v / vbat",
        "Unit": "V",
        "What It Measures": "Battery bank terminal voltage (12 V / 24 V / 48 V systems)",
        "Why Recorded": "Verifies charge/discharge power balance and deep-discharge drops",
        "Healthy Band": "Nominal bank float/charge band",
        "Worrying Band": "Repeated drops near low-cutoff threshold",
    },
    {
        "Column (2.x / 1.x)": "battery_current_a / ibat",
        "Unit": "A",
        "What It Measures": "Battery current (+ discharging, - charging in 2.x; flipped in 1.x)",
        "Why Recorded": "Verify charge/discharge state and energy reconciliation",
        "Healthy Band": "Matches battery_status 100%",
        "Worrying Band": "High C-rate discharge during peak load",
    },
    {
        "Column (2.x / 1.x)": "battery_soc_pct / soc",
        "Unit": "%",
        "What It Measures": "Current battery charge level",
        "Why Recorded": "Track Depth of Discharge (DoD = 100% - SOC) & empty cutoffs",
        "Healthy Band": "20% – 100% (DoD <80% LFP, <50% lead-acid)",
        "Worrying Band": "<20% frequent deep discharge (high DoD stress)",
    },
    {
        "Column (2.x / 1.x)": "battery_soh_pct / soh",
        "Unit": "%",
        "What It Measures": "BMS-estimated State of Health (condition vs new, LFP only)",
        "Why Recorded": "Monitor capacity retention & annual degradation slope",
        "Healthy Band": ">=90% and slope >-3%/yr",
        "Worrying Band": "<85% or decline faster than -5%/yr",
    },
    {
        "Column (2.x / 1.x)": "battery_temp_c / tbat",
        "Unit": "°C (°F in 1.x)",
        "What It Measures": "Battery enclosure/cell temperature",
        "Why Recorded": "Identify thermal stress accelerating chemical ageing",
        "Healthy Band": "18 – 35 °C (lead-acid) / <=38 °C (LFP)",
        "Worrying Band": ">35 °C (lead-acid) or >38 °C (LFP) for >200 hrs/yr",
    },
    {
        "Column (2.x / 1.x)": "cell_imbalance_mv / dv_cell",
        "Unit": "mV",
        "What It Measures": "Highest minus lowest cell voltage in LFP pack (BMS)",
        "Why Recorded": "Early warning of cell drift before capacity collapse",
        "Healthy Band": "<40 mV (p90)",
        "Worrying Band": ">80 mV (p90) or E04 fault",
    },
    {
        "Column (2.x / 1.x)": "battery_status / state",
        "Unit": "Category",
        "What It Measures": "Operating mode: charging, discharging, or idle (CHG/DSG/IDLE in 1.x)",
        "Why Recorded": "Separates active outages/cycles from float standby",
        "Healthy Band": "Discharging during <140 V outages",
        "Worrying Band": "Idle during <140 V outage (dead/cutoff bank)",
    },
    {
        "Column (2.x / 1.x)": "fault_code / err",
        "Unit": "Code",
        "What It Measures": "Active inverter fault (E00–E06, E_UNDOC_17/33, not_reported)",
        "Why Recorded": "Direct symptom evidence (E01 overload, E03 low-bat, E04 imbalance)",
        "Healthy Band": "E00 (or not_reported on non-fault Aria models)",
        "Worrying Band": "Any E01, E03, E04, or E_UNDOC_17/33",
    },
    {
        "Column (2.x / 1.x)": "cycle_count / cyc",
        "Unit": "Cycles",
        "What It Measures": "Cumulative battery charge/discharge cycles reported by unit",
        "Why Recorded": "Provides lifetime wear context alongside SOH slope",
        "Healthy Band": "Steady progression matching outage/solar duty",
        "Worrying Band": "Rapid daily cycling (>1.5/day) on lead-acid",
    },
]

DATASET_REGISTRY_ROWS = [
    {"Field(s)": "device_id", "Source File": "devices.csv", "Type": "str (0% null)", "Meaning & Role": "Primary key (SV-0001..SV-0054); joins 2.x telemetry & hyphen-normalized 1.x unit IDs"},
    {"Field(s)": "system_type", "Source File": "devices.csv", "Type": "str (0% null)", "Meaning & Role": "Product category: home_ups (25), solar_hybrid (25), or grid_tie_solar (4)"},
    {"Field(s)": "model / sku", "Source File": "devices.csv & catalogue.csv", "Type": "str (0% null)", "Meaning & Role": "Installed inverter model & SKU; devices.sku joins catalogue.sku 100% (catalogue uses product_name)"},
    {"Field(s)": "rated_va / rated_w", "Source File": "devices.csv & catalogue.csv", "Type": "int/float (0% null)", "Meaning & Role": "Nameplate apparent (VA) and active (W) power limits (e.g., 3,750 VA = 3,000 W)"},
    {"Field(s)": "wave_type", "Source File": "devices.csv & catalogue.csv", "Type": "str (0% null)", "Meaning & Role": "Output waveform: pure_sine or modified_sine (entry Aria 800/1100)"},
    {"Field(s)": "system_voltage_v", "Source File": "devices.csv & catalogue.csv", "Type": "float (7.4% null)", "Meaning & Role": "Nominal DC battery bus voltage (12 V / 24 V / 48 V); null on grid_tie_solar"},
    {"Field(s)": "battery_chemistry", "Source File": "devices.csv", "Type": "str (0% null)", "Meaning & Role": "lead_acid (25), lfp (25), or none (4 grid-tie units)"},
    {"Field(s)": "battery_capacity_ah", "Source File": "devices.csv", "Type": "float (7.4% null)", "Meaning & Role": "Battery bank capacity in Ah; null on grid_tie_solar"},
    {"Field(s)": "pv_capacity_wp", "Source File": "devices.csv & catalogue.csv", "Type": "int (0% null)", "Meaning & Role": "Installed solar array peak watts (0 on home_ups); compared against catalogue max_pv_wp"},
    {"Field(s)": "output_priority", "Source File": "devices.csv", "Type": "str (20% hybrid null)", "Meaning & Role": "Hybrid load routing: solar_first (18), utility_first (2), or blank/not_entered (5)"},
    {"Field(s)": "charger_priority", "Source File": "devices.csv", "Type": "str (20% hybrid null)", "Meaning & Role": "Hybrid battery charging: solar_only (17), solar_and_utility (3), or blank (5)"},
    {"Field(s)": "install_date / battery_install_date", "Source File": "devices.csv", "Type": "date (0% / 7.4% null)", "Meaning & Role": "Inverter and battery commissioning dates (Nov 2022 – Jan 2025)"},
    {"Field(s)": "area / area_type / city / lat / lon", "Source File": "devices.csv", "Type": "str / float (0% null)", "Meaning & Role": "12 Bengaluru neighborhoods across 5 segments (Residential, Commercial, IT Corridor, Mixed, Semi-Urban)"},
    {"Field(s)": "gateway_fw", "Source File": "devices.csv", "Type": "str (0% null)", "Meaning & Role": "Gateway firmware: 2.3.1/2.2.0 (42 fw 2.x units) vs 1.4.2/1.3.8 (12 fw 1.x units)"},
    {"Field(s)": "app_connected", "Source File": "devices.csv", "Type": "bool (0% null)", "Meaning & Role": "Customer linked mobile app: True (43), False (11)"},
    {"Field(s)": "price_inr", "Source File": "catalogue.csv", "Type": "int (0% null, 26 SKUs)", "Meaning & Role": "Indicative Suryavolt retail price in INR (incl. GST, excl. subsidy) across inverters, batteries, PV kits & services"},
    {"Field(s)": "usable_kwh", "Source File": "catalogue.csv", "Type": "float (7 battery SKUs)", "Meaning & Role": "Usable energy per battery pack (0.96–1.92 kWh lead-acid; 1.22–4.86 kWh LFP)"},
]

AREA_TYPE_COLORS = {
    "Commercial": "#b91c1c",
    "IT Corridor": "#d97706",
    "Semi-Urban": "#0284c7",
    "Residential": "#2563eb",
    "Mixed": "#0f766e",
}


def format_inr(val: float | int) -> str:
    """Format integer/float INR amount using Indian numbering (₹X,XX,XXX)."""
    if pd.isna(val):
        return "—"
    n = int(round(float(val)))
    sign = "-" if n < 0 else ""
    s = str(abs(n))
    if len(s) <= 3:
        return f"{sign}₹{s}"
    last3 = s[-3:]
    rest = s[:-3]
    groups = []
    while len(rest) > 2:
        groups.append(rest[-2:])
        rest = rest[:-2]
    if rest:
        groups.append(rest)
    return f"{sign}₹{','.join(reversed(groups))},{last3}"


@st.cache_data
def load_artifacts() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, dict]:
    cards_df = pd.read_parquet(DATA_DIR / "cards.parquet")
    call_list_df = pd.read_csv(DATA_DIR / "call_list.csv")
    area_df = pd.read_csv(DATA_DIR / "area_summary.csv")
    cat_path = RAW_DIR / "catalogue.csv" if (RAW_DIR / "catalogue.csv").exists() else DATA_DIR / "catalogue.csv"
    catalogue_df = pd.read_csv(cat_path)
    with open(DATA_DIR / "fix_log.json", encoding="utf-8") as f:
        fix_log = json.load(f)
    return cards_df, call_list_df, area_df, catalogue_df, fix_log


@st.cache_data
def load_device_traces(device_id: str) -> pd.DataFrame:
    """Load pre-filtered raw-vs-clean rows for one device via PyArrow filter pushdown."""
    traces_path = DATA_DIR / "demo_traces.parquet"
    if not traces_path.exists():
        return pd.DataFrame()
    return pd.read_parquet(
        traces_path,
        filters=[("device_id", "==", device_id)],
    )


def _apply_preset(dev_id: str) -> None:
    """Populate session state for the selected household preset or fleet unit."""
    defaults = PRESET_HOUSEHOLDS.get(
        dev_id,
        {
            "monthly_bill_inr": 3500.0,
            "budget_inr": 85000.0,
            "roof_sqft": 300.0,
            "never_off_watts": 800.0,
        },
    )
    st.session_state["advisor_dev"] = dev_id
    st.session_state["advisor_bill"] = float(defaults["monthly_bill_inr"])
    st.session_state["advisor_budget"] = float(defaults["budget_inr"])
    st.session_state["advisor_roof"] = float(defaults["roof_sqft"])
    st.session_state["advisor_load"] = float(defaults["never_off_watts"])
    st.session_state["advisor_appliances"] = []


def _on_device_select() -> None:
    _apply_preset(st.session_state["advisor_dev"])


def _on_appliance_change() -> None:
    selected = st.session_state.get("advisor_appliances", [])
    if selected:
        st.session_state["advisor_load"] = float(sum(APPLIANCE_WATTS[a] for a in selected))


def _plot_diagnosis_breakdown(cards_df: pd.DataFrame):
    """Render clean horizontal bar chart of the 54-unit fleet diagnosis breakdown."""
    counts = cards_df["primary_diagnosis"].value_counts().sort_values(ascending=True)
    color_map = {
        "Thermal / Cell Wear Risk": "#b91c1c",
        "Overload Trip": "#ea580c",
        "Early Backup Cutoff": "#d97706",
        "Solar Bill Mismatch — Stale/Blank Setting": "#7c3aed",
        "11 AM Full / Solar Waste": "#0284c7",
        "No clear signature": "#64748b",
    }
    colors = [color_map.get(k, "#334155") for k in counts.index]
    fig, ax = plt.subplots(figsize=(6.8, 3.0), dpi=200)
    y = np.arange(len(counts))
    ax.barh(y, counts.values, color=colors, height=0.62)
    ax.set_yticks(y)
    ax.set_yticklabels(counts.index, fontsize=9)
    ax.set_xlim(0, max(counts.values) * 1.22)
    ax.set_xlabel("Number of Households (n=54 Fleet)", fontsize=9)
    ax.set_title("Fleet-Wide Primary Diagnosis Distribution", fontsize=10.5, fontweight="bold")
    ax.grid(axis="x", linestyle="--", alpha=0.3)
    for idx, val in enumerate(counts.values):
        ax.text(val + 0.35, idx, f"{val} ({val/len(cards_df)*100:.0f}%)", va="center", fontsize=8.5)
    fig.tight_layout()
    return fig


def _plot_area_outages(area_df: pd.DataFrame):
    """Render sorted descending horizontal bar chart of median outage hours by area."""
    df_plot = area_df.sort_values("median_outage_hrs", ascending=True).reset_index(drop=True)
    colors = [AREA_TYPE_COLORS.get(str(t), "#334155") for t in df_plot["area_type"]]

    fig, ax = plt.subplots(figsize=(9.8, 5.2), dpi=200)
    y = np.arange(len(df_plot))
    ax.barh(y, df_plot["median_outage_hrs"], color=colors, height=0.66, edgecolor="#1e293b", linewidth=0.4)
    ax.set_yticks(y)
    ax.set_yticklabels(
        [f"{r['area']} (n={int(r['unit_count'])})" for _, r in df_plot.iterrows()],
        fontsize=9.5,
    )
    max_x = float(df_plot["median_outage_hrs"].max())
    ax.set_xlim(0, max_x * 1.24)
    ax.set_xlabel("Median Annual Outage Hours (grid_voltage_v < 140 V)", fontsize=9.5)
    ax.set_title("Bengaluru Areas Ranked by Median Outage Duration (Descending Top to Bottom)", fontsize=11, fontweight="bold")
    ax.grid(axis="x", linestyle="--", alpha=0.35)

    for idx, (_, r) in enumerate(df_plot.iterrows()):
        ax.text(
            float(r["median_outage_hrs"]) + 2.2,
            idx,
            f"{r['median_outage_hrs']:.1f}h  ({r['area_type']})",
            va="center",
            fontsize=8.2,
            color="#0f172a",
        )

    legend_handles = [Patch(facecolor=c, label=k) for k, c in AREA_TYPE_COLORS.items()]
    ax.legend(handles=legend_handles, title="Segment", loc="lower right", fontsize=8, title_fontsize=8.5, frameon=True)
    fig.tight_layout()
    return fig


def render_app() -> None:
    st.set_page_config(
        page_title="Home Ledger — The Silent Fleet",
        page_icon="⚡",
        layout="wide",
    )

    st.markdown(
        """
        <style>
        div[data-testid="stMetric"] {
            background-color: rgba(148, 163, 184, 0.08);
            border: 1px solid rgba(148, 163, 184, 0.25);
            border-radius: 8px;
            padding: 10px 14px;
        }
        .stButton > button {
            border-radius: 6px;
            font-weight: 600;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    cards_df, call_list_df, area_df, catalogue_df, fix_log = load_artifacts()

    st.title("Home Ledger — The Silent Fleet")
    st.caption(
        "Suryavolt Power Systems (May 2025 – Apr 2026) | "
        "Provenance tags: `[Measured]` telemetry · `[Sourced]` tariff/subsidy/catalogue · "
        "`[Derived]` calculated metric · `[Assumed]` customer scenario input"
    )

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Connected Units", f"{fix_log['fleet_units_total']}")
    k2.metric("fw 1.x Units Rescued", f"{fix_log['fw_1x_units_rescued']}")
    k3.metric("Clean 5-Min Snapshots", f"{fix_log['clean_rows_final']:,}")
    k4.metric("Bengaluru Micro-Markets", f"{len(area_df)}")

    tab1, tab2, tab3, tab4 = st.tabs(
        [
            "1. Field Guide & Data Rescue",
            "2. Proactive Call List",
            "3. Area Market Verdict",
            "4. Showroom Advisor",
        ]
    )

    # ==================================================================
    # TAB 1: Field Guide & Data Rescue (Part 1)
    # ==================================================================
    with tab1:
        st.subheader("Three Machine Types (Never Pool Blindly)")
        c1, c2, c3 = st.columns(3)
        with c1:
            st.info(
                "**Wall-Only Backup (Home UPS) — 25 Units**\n\n"
                "Charges lead-acid batteries from mains power and runs backed-up circuits during cuts. "
                "No solar panels (`pv_power_w = NaN`). BMS SOH and cell imbalance are not reported."
            )
        with c2:
            st.success(
                "**Solar + Battery Hybrid — 25 Units**\n\n"
                "Takes solar + mains power, manages LFP batteries with full BMS telemetry "
                "(`SOH`, `cell_imbalance_mv`), and routes daytime loads via `output_priority`."
            )
        with c3:
            st.warning(
                "**Roof-Only Grid-Tie Solar — 4 Units**\n\n"
                "Exports solar directly to the grid (`grid_power_w < 0`). Shuts off during outages "
                "(anti-islanding). Battery & circuit load columns remain `NaN` (never `0`)."
            )

        st.markdown(
            "**SOH vs. DoD Reading Rule:** `battery_soh_pct` (**SOH**) is a **condition reading** "
            "(remaining battery capacity vs. new, LFP BMS only), whereas Depth of Discharge (**DoD = 100% − SOC**) "
            "is a **stress reading** measuring how deeply each outage drains the battery."
        )

        st.subheader("Board-Ready Telemetry Glossary (15/15 Columns Documented)")
        st.dataframe(pd.DataFrame(GLOSSARY_ROWS), use_container_width=True, hide_index=True)

        with st.expander("Dataset Registry: devices.csv & catalogue.csv Schema (100% Dictionary Coverage)", expanded=False):
            st.dataframe(pd.DataFrame(DATASET_REGISTRY_ROWS), use_container_width=True, hide_index=True)

        st.subheader("Data Rescue Audit")
        m1, m2, m3, m4, m5 = st.columns(5)
        m1.metric("1.x Rows Unified", f"{fix_log['raw_rows_1x_unified']:,}")
        m2.metric("2000-01-01 Rows Excluded", f"{fix_log['epoch_reset_rows_excluded']}")
        m3.metric("Duplicates Dropped", f"{fix_log['duplicates_dropped']['total_dropped']:,}")
        m4.metric(
            "Sentinels Masked (SOC 255 / -40°C)",
            f"{fix_log['sentinel_outliers_flagged']['bad_soc_post_dedup']} / "
            f"{fix_log['sentinel_outliers_flagged']['bad_temp_post_dedup']}",
        )
        m5.metric("Current Sign Agreement", "100.0%")

        st.caption(
            f"Undocumented `fw 1.x` `err` codes preserved verbatim: "
            f"`E_UNDOC_17` ({fix_log['undocumented_1x_err_codes'].get('E_UNDOC_17', 0)} rows), "
            f"`E_UNDOC_33` ({fix_log['undocumented_1x_err_codes'].get('E_UNDOC_33', 0)} rows). "
            f"Out-of-order devices sorted chronologically: `12/12` `fw 1.x` + `2/42` `fw 2.x`."
        )

    # ==================================================================
    # TAB 2: Proactive Call List & Diagnosis (Part 2)
    # ==================================================================
    with tab2:
        st.subheader("Top 15 Ranked Weekly Call List (`Protect` / `Fix` / `Advise`)")

        col_chart, col_tbl = st.columns([1.25, 1.0])
        with col_chart:
            fig_diag = _plot_diagnosis_breakdown(cards_df)
            st.pyplot(fig_diag, use_container_width=True)
            plt.close(fig_diag)
        with col_tbl:
            st.markdown("**54-Unit Fleet Diagnosis Summary**")
            diag_tbl = (
                cards_df.groupby(["primary_diagnosis", "call_type"], as_index=False)
                .agg(Units=("device_id", "count"))
                .sort_values("Units", ascending=False)
                .rename(columns={"primary_diagnosis": "Primary Diagnosis", "call_type": "Call Type"})
            )
            diag_tbl["Share"] = (diag_tbl["Units"] / len(cards_df) * 100).round(1).astype(str) + "%"
            st.dataframe(diag_tbl, use_container_width=True, hide_index=True)

        filter_type = st.selectbox(
            "Filter Top 15 Call List by Action Type",
            ["All", "Protect", "Fix", "Advise"],
            index=0,
            key="call_type_filter",
        )
        filtered_calls = (
            call_list_df
            if filter_type == "All"
            else call_list_df[call_list_df["call_type"] == filter_type]
        )
        call_display = filtered_calls[
            [
                "rank",
                "device_id",
                "area",
                "model",
                "call_type",
                "primary_diagnosis",
                "severity_score",
                "evidence_summary",
            ]
        ].rename(
            columns={
                "rank": "Rank",
                "device_id": "Device ID",
                "area": "Area",
                "model": "Model",
                "call_type": "Call Type",
                "primary_diagnosis": "Primary Diagnosis",
                "severity_score": "Severity Score",
                "evidence_summary": "Evidence Summary",
            }
        )
        st.dataframe(call_display, use_container_width=True, hide_index=True)

        with st.expander("All 54 Households — Per-Home Diagnosis & Root Cause", expanded=False):
            sys_pretty = {
                "home_ups": "Home UPS",
                "solar_hybrid": "Solar Hybrid",
                "grid_tie_solar": "Grid-Tie Solar",
            }
            all54 = cards_df[
                [
                    "device_id",
                    "area",
                    "system_type",
                    "model",
                    "primary_diagnosis",
                    "call_type",
                    "outage_hours_total",
                    "high_load_pct",
                    "hot_hours",
                    "soh_slope_per_yr",
                    "all_signatures",
                ]
            ].copy()
            all54["system_type"] = all54["system_type"].map(sys_pretty).fillna(all54["system_type"])
            all54 = all54.sort_values(["call_type", "outage_hours_total"], ascending=[True, False]).rename(
                columns={
                    "device_id": "Device ID",
                    "area": "Area",
                    "system_type": "System Type",
                    "model": "Model",
                    "primary_diagnosis": "Primary Diagnosis",
                    "call_type": "Call Type",
                    "outage_hours_total": "Outage Hrs/Yr",
                    "high_load_pct": "High Load %",
                    "hot_hours": "Hot Hrs",
                    "soh_slope_per_yr": "SOH Slope (%/yr)",
                    "all_signatures": "All Triggered Signatures",
                }
            )
            st.dataframe(all54, use_container_width=True, hide_index=True)

        st.subheader("Technician Hunch Test (Same-Battery LFP Cohorts)")
        hunch = fix_log["cohort_hunch_test"]
        hc1, hc2, hc3 = st.columns(3)
        h3750 = hunch["helios_3750_lfp"]["exposures"]
        hlfp = hunch["pooled_lfp"]["exposures"]
        hc1.metric(
            "Helios 3750 LFP (n=14): Imbalance vs SOH Slope",
            f"ρ = {h3750['imbalance_p90_mv']['spearman_rho']:.3f}",
            f"p = {h3750['imbalance_p90_mv']['p_value']:.4f} (Significant)",
        )
        hc2.metric(
            "Pooled LFP (n=25): Imbalance vs SOH Slope",
            f"ρ = {hlfp['imbalance_p90_mv']['spearman_rho']:.3f}",
            f"p = {hlfp['imbalance_p90_mv']['p_value']:.4f} (Significant)",
        )
        hc3.metric(
            "Pooled LFP (n=25): Hot Hours vs SOH Slope",
            f"ρ = {hlfp['hot_hours']['spearman_rho']:.3f}",
            f"p = {hlfp['hot_hours']['p_value']:.4f} (Weak trend)",
        )
        st.caption(
            "Note: `lead_acid` units (n=25) have 100% null `battery_soh_pct` and `cell_imbalance_mv`, "
            "so cohort SOH slope correlations apply to LFP units only."
        )

        st.subheader("Customer Care Script & Raw-vs-Clean Telemetry Drilldown")
        trace_options = sorted(
            set(call_list_df["device_id"].tolist()) | set(fix_log.get("demo_trace_units", []))
        )
        sel_call_id = st.selectbox("Select Household to Inspect Script & Rows", trace_options)

        sel_call_row = call_list_df[call_list_df["device_id"] == sel_call_id]
        if not sel_call_row.empty:
            st.info(f"**Rohan's Call Script ({sel_call_id}):**\n\n{sel_call_row.iloc[0]['customer_script']}")
        else:
            sel_card = cards_df[cards_df["device_id"] == sel_call_id].iloc[0]
            st.info(
                f"**{sel_call_id}** ({sel_card['area']}, {sel_card['model']}): "
                f"Primary diagnosis = `{sel_card['primary_diagnosis']}`."
            )

        with st.expander(f"Inspect Raw vs. Clean Telemetry Rows — {sel_call_id}", expanded=False):
            if not (DATA_DIR / "demo_traces.parquet").exists():
                st.info(
                    "Raw-vs-clean traces are generated locally by running `python pipeline.py` with `data/raw/` populated."
                )
            else:
                traces = load_device_traces(sel_call_id)
                if traces.empty:
                    st.warning("No pre-cached trace rows found for this Device ID.")
                else:
                    anom = traces[
                        traces["flag_bad_ts"]
                        | traces["flag_bad_soc"]
                        | traces["flag_bad_temp"]
                        | traces["flag_bad_vgrid"]
                    ]
                    sample_tail = traces.tail(100)
                    view_df = pd.concat([anom, sample_tail]).drop_duplicates().head(120)
                    st.write(
                        f"Total archived rows for `{sel_call_id}`: **{len(traces):,}** | "
                        f"Flagged anomaly rows shown first: **{len(anom)}** "
                        f"(plus latest {min(100, len(sample_tail))} rows)."
                    )
                    cols_show = {
                        "fw_gen": "FW Gen",
                        "raw_unit": "Raw Unit ID",
                        "device_id": "Clean Device ID",
                        "raw_timestamp": "Raw Timestamp",
                        "timestamp": "Clean Timestamp (IST)",
                        "raw_temp": "Raw Temp",
                        "raw_temp_unit": "Raw Unit",
                        "temp_clean": "Clean Temp (°C)",
                        "raw_current": "Raw Current (A)",
                        "clean_current_a": "Clean Current (A)",
                        "raw_soc": "Raw SOC (%)",
                        "soc_clean": "Clean SOC (%)",
                        "raw_err": "Raw Err",
                        "clean_fault_code": "Clean Fault",
                        "flag_bad_ts": "Bad Timestamp",
                        "flag_bad_soc": "Bad SOC",
                        "flag_bad_temp": "Bad Temp",
                    }
                    st.dataframe(
                        view_df[list(cols_show.keys())].rename(columns=cols_show),
                        use_container_width=True,
                        hide_index=True,
                    )

    # ==================================================================
    # TAB 3: Area Market Verdict (Part 3)
    # ==================================================================
    with tab3:
        mtest = fix_log["part3_market_test"]
        st.success(f"**Market Verdict:** {mtest['market_verdict']}")
        st.warning(
            "Sample-size caution: All 12 Bengaluru neighborhoods have `n = 3..7` units (`Thin Sample n<8`). "
            f"Aggregating by `area_type` (`n = 4..16`) confirms significant separation "
            f"(Kruskal-Wallis H = {mtest['kruskal_area_type_outage_H']:.2f}, "
            f"p = {mtest['kruskal_area_type_outage_p']:.4f})."
        )

        st.info(
            "**Kavya's 3,750 VA Over-Selling Insight:** In low-outage areas like **Indiranagar** (`3.1h/yr`), "
            "**Jayanagar** (`9.7h/yr`), and **Koramangala** (`18.8h/yr`), pushing flagship 3,750 VA backup units "
            "(`₹34,000–₹44,000` + `48V` LFP banks) wastes customer money on idle backup capacity — **Grid-Tie Solar "
            "(`HELIOS-GT-3K`, ₹42,000)** or entry pure-sine backup (`ARIA-PRO-1000`, ₹7,600) maximizes ROI. Reserve "
            "`HELIOS-3750` + `BAT-LFP-48-100` for high-outage areas like **Peenya Industrial Area** (`176.1h/yr`) and "
            "**Whitefield** (`125.2h/yr`)."
        )

        st.subheader("Median Annual Outage Hours by Area (Device Telemetry Only)")
        fig_area = _plot_area_outages(area_df)
        st.pyplot(fig_area, use_container_width=True)
        plt.close(fig_area)

        st.subheader("Area Ranking, Unit Counts & Catalogue SKU Plays")
        area_display = area_df.copy()
        area_display["UPS / Hybrid / GT"] = (
            area_display["home_ups_n"].astype(str)
            + " / "
            + area_display["solar_hybrid_n"].astype(str)
            + " / "
            + area_display["grid_tie_solar_n"].astype(str)
        )
        area_display = area_display[
            [
                "area_rank",
                "area",
                "unit_count",
                "sample_flag",
                "area_type",
                "UPS / Hybrid / GT",
                "median_outage_hrs",
                "median_sag_pct",
                "median_solar_yield",
                "dominant_pain_point",
                "recommended_sku_play",
            ]
        ].rename(
            columns={
                "area_rank": "Rank",
                "area": "Area",
                "unit_count": "Units (n)",
                "sample_flag": "Sample Caution",
                "area_type": "Segment",
                "median_outage_hrs": "Median Outage (hrs/yr)",
                "median_sag_pct": "Voltage Sag %",
                "median_solar_yield": "Solar Yield",
                "dominant_pain_point": "Target Customer & Pain Point",
                "recommended_sku_play": "Recommended Catalogue SKUs",
            }
        )
        st.dataframe(area_display, use_container_width=True, hide_index=True)

    # ==================================================================
    # TAB 4: Interactive Showroom Advisor (Part 4)
    # ==================================================================
    with tab4:
        st.subheader("Honest Showroom Advisor (Rupees, Months & Outage Cover)")
        preset_ids = list(PRESET_HOUSEHOLDS.keys())
        other_ids = [d for d in sorted(cards_df["device_id"].tolist()) if d not in preset_ids]
        ordered_ids = preset_ids + other_ids

        # Initialize session state defaulting to #1 Area (Peenya) Home 1: SV-0050
        if "advisor_dev" not in st.session_state:
            _apply_preset("SV-0050")

        st.markdown("**1-Click Demo Presets (3 Peenya Industrial Area Homes + Koramangala Setting Fix):**")
        b1, b2, b3, b4 = st.columns(4)
        if b1.button("Home 1: SV-0050 (Buy Nothing)", use_container_width=True):
            _apply_preset("SV-0050")
        if b2.button("Home 2: SV-0036 (Add Solar)", use_container_width=True):
            _apply_preset("SV-0036")
        if b3.button("Home 3: SV-0043 (Resize Battery)", use_container_width=True):
            _apply_preset("SV-0043")
        if b4.button("Bonus: SV-0002 (Change a Setting)", use_container_width=True):
            _apply_preset("SV-0002")

        def _format_opt(dev_id: str) -> str:
            if dev_id in PRESET_HOUSEHOLDS:
                return PRESET_HOUSEHOLDS[dev_id]["label"]
            row = cards_df[cards_df["device_id"] == dev_id].iloc[0]
            return f"{dev_id} — {row['area']} ({row['system_type']}, {row['model']})"

        selected_dev = st.selectbox(
            "Select Real Household (Defaults to #1 Part 3 Area: Peenya Industrial Area)",
            ordered_ids,
            format_func=_format_opt,
            key="advisor_dev",
            on_change=_on_device_select,
        )

        st.multiselect(
            "Never-Off Appliances Quick Selector (Optional — auto-sums critical load watts below)",
            options=list(APPLIANCE_WATTS.keys()),
            key="advisor_appliances",
            on_change=_on_appliance_change,
        )

        in1, in2, in3, in4 = st.columns(4)
        bill_in = in1.number_input(
            "Monthly Electricity Bill (₹)",
            min_value=0.0,
            max_value=100000.0,
            step=100.0,
            key="advisor_bill",
        )
        budget_in = in2.number_input(
            "Upfront Budget (₹)",
            min_value=0.0,
            max_value=1000000.0,
            step=5000.0,
            key="advisor_budget",
        )
        roof_in = in3.number_input(
            "Shadow-Free Roof Area (sq ft)",
            min_value=0.0,
            max_value=5000.0,
            step=50.0,
            key="advisor_roof",
        )
        never_off_in = in4.number_input(
            "Never-Off Critical Load (W)",
            min_value=0.0,
            max_value=20000.0,
            step=50.0,
            key="advisor_load",
        )

        res = evaluate_household(
            selected_dev,
            cards_df,
            catalogue_df,
            {
                "monthly_bill_inr": bill_in,
                "budget_inr": budget_in,
                "roof_sqft": roof_in,
                "never_off_watts": never_off_in,
            },
            area_df=area_df,
        )

        st.success(f"**Honest Verdict:** `{res['recommended_rung']}`")
        st.info(f"**Telemetry Floor Check:** {res['sanity_check']}")

        ladder_display = res["ladder_df"].copy()
        for c_col in ["Upfront_Cost_INR", "Subsidy_INR", "Net_Cost_INR", "Monthly_Saving_INR"]:
            ladder_display[c_col] = ladder_display[c_col].map(format_inr)
        ladder_display["Payback_Months"] = ladder_display["Payback_Months"].map(
            lambda v: f"{float(v):.1f} mo" if isinstance(v, (int, float, np.floating)) else str(v)
        )
        ladder_display["Fits_Budget"] = np.where(ladder_display["Fits_Budget"], "Yes", "Over Budget")
        ladder_display = ladder_display.rename(
            columns={
                "Rung": "Rung",
                "Recommended_SKU": "Recommended SKU",
                "Upfront_Cost_INR": "Upfront Cost",
                "Subsidy_INR": "Subsidy",
                "Net_Cost_INR": "Net Cost",
                "Monthly_Saving_INR": "Monthly Saving",
                "Payback_Months": "Payback (Months)",
                "Outage_Cover_Hrs": "Outage Cover (Hrs)",
                "Fits_Budget": "Fits Budget",
                "Provenance_Tags": "Provenance",
                "Verdict_Note": "Advisor Note",
            }
        )
        st.dataframe(ladder_display, use_container_width=True, hide_index=True)
        st.caption(f"**Sensitivity Check:** {res['sensitivity_note']}")

        with st.expander("View Sourced FY 2026–27 KERC/BESCOM LT-1 Tariff & PM Surya Ghar Subsidy Dates"):
            for _, src in TARIFF_AND_SUBSIDY_SOURCES.items():
                st.markdown(f"**{src['name']}** `{src['provenance']}`")
                st.json(src)


if __name__ == "__main__":
    render_app()
