"""Home Ledger batch ETL, Household Evidence Card builder, and Part 2/3 engines.

Usage:
    python pipeline.py

Reads read-only raw inputs from data/raw/ and writes:
    - data/cards.parquet
    - data/call_list.csv
    - data/area_summary.csv
    - data/demo_traces.parquet
    - data/fix_log.json
"""

from __future__ import annotations

import gc
import json
import re
import time
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

RAW_DIR = Path("data/raw")
OUT_DATA_DIR = Path("data")

VALID_TS_START = pd.Timestamp("2025-05-01 00:00:00")
VALID_TS_END = pd.Timestamp("2026-04-30 23:59:59")

STATE_MAP_1X = {
    "CHG": "charging",
    "DSG": "discharging",
    "IDLE": "idle",
}

DOD_FALLBACK = {
    "lfp": 0.85,
    "lead_acid": 0.50,
}


def _normalize_1x_id(series: pd.Series) -> pd.Series:
    """Insert hyphen between alpha prefix and digits (e.g., SV0020 -> SV-0020)."""
    s = series.astype(str).str.strip()
    return s.str.replace(r"^([A-Za-z]+)(\d+)$", r"\1-\2", regex=True)


def _map_1x_err(series: pd.Series) -> pd.Series:
    """Map numeric 1.x err codes (0..6 -> E00..E06, >6 -> E_UNDOC_<code>, NaN -> not_reported)."""
    out = pd.Series("not_reported", index=series.index, dtype="object")
    notna_mask = series.notna()
    if notna_mask.any():
        vals = series.loc[notna_mask].astype(int)
        mapped = np.where(
            (vals >= 0) & (vals <= 6),
            "E" + vals.astype(str).str.zfill(2),
            "E_UNDOC_" + vals.astype(str),
        )
        out.loc[notna_mask] = mapped
    return out


def _lookup_existing_usable_kwh(devices_df: pd.DataFrame, catalogue_df: pd.DataFrame) -> pd.Series:
    """Lookup battery usable_kwh from catalogue.csv battery SKUs with Ah*V*DoD fallback."""
    bats = catalogue_df[catalogue_df["category"] == "battery"].copy()
    bats["battery_chemistry"] = np.where(
        bats["sku"].str.contains("LFP", case=False, na=False), "lfp", "lead_acid"
    )
    # Extract Ah from SKU pattern (BAT-TUB-150 -> 150, BAT-LFP-48-100 -> 100)
    bats["battery_capacity_ah"] = (
        bats["sku"].str.extract(r"(\d+)$", expand=False).astype(float)
    )
    bat_map = bats.set_index(
        ["system_voltage_v", "battery_chemistry", "battery_capacity_ah"]
    )["usable_kwh"].to_dict()

    usable = []
    for _, row in devices_df.iterrows():
        if row["system_type"] == "grid_tie_solar" or row["battery_chemistry"] == "none":
            usable.append(np.nan)
            continue
        key = (
            float(row["system_voltage_v"]),
            str(row["battery_chemistry"]),
            float(row["battery_capacity_ah"]),
        )
        if key in bat_map and pd.notna(bat_map[key]):
            usable.append(float(bat_map[key]))
        else:
            dod = DOD_FALLBACK.get(str(row["battery_chemistry"]), 0.50)
            usable.append(
                round(
                    float(row["battery_capacity_ah"])
                    * float(row["system_voltage_v"])
                    * dod
                    / 1000.0,
                    2,
                )
            )
    return pd.Series(usable, index=devices_df.index, dtype="float64")


def _extract_raw_for_targets(raw_dir: Path, target_ids: list[str], devices_df: pd.DataFrame) -> pd.DataFrame:
    """Read raw pre-cleaning rows strictly for the target demo/call-list devices."""
    fw1_set = set(
        devices_df[devices_df["gateway_fw"].astype(str).str.startswith("1.")]["device_id"].tolist()
    )
    t_2x = [d for d in target_ids if d not in fw1_set]
    t_1x = [d for d in target_ids if d in fw1_set]

    frames = []
    if t_2x:
        r2 = pd.read_parquet(
            raw_dir / "all_devices.parquet",
            filters=[("device_id", "in", t_2x)],
        )
        r2["fw_gen"] = "2.x"
        r2["raw_unit"] = r2["device_id"].astype(str)
        r2["raw_timestamp"] = r2["timestamp"].astype(str)
        r2["raw_temp"] = r2["battery_temp_c"].astype(float)
        r2["raw_temp_unit"] = "C"
        r2["raw_current"] = r2["battery_current_a"].astype(float)
        r2["raw_soc"] = r2["battery_soc_pct"].astype(float)
        r2["raw_state"] = r2["battery_status"].astype("object")
        r2["raw_err"] = r2["fault_code"].astype("object")
        r2["timestamp"] = pd.to_datetime(r2["timestamp"])
        r2["fault_code"] = r2["fault_code"].fillna("not_reported").astype(str)
        for col in ["grid_power_w", "pv_power_w", "load_power_w", "cell_imbalance_mv", "cycle_count"]:
            r2[col] = r2[col].astype("float64")
        frames.append(r2)

    telemetry_dir = raw_dir / "telemetry"
    for dev_id in t_1x:
        csv_path = telemetry_dir / f"{dev_id}.csv"
        if not csv_path.exists():
            csv_path = telemetry_dir / f"{dev_id.replace('-', '')}.csv"
        raw_1x = pd.read_csv(csv_path)
        r1 = pd.DataFrame(
            {
                "device_id": _normalize_1x_id(raw_1x["unit"]),
                "timestamp": (
                    pd.to_datetime(raw_1x["ts"], unit="s", utc=True)
                    .dt.tz_convert("Asia/Kolkata")
                    .dt.tz_localize(None)
                ),
                "grid_voltage_v": raw_1x["vac_in"].astype(float),
                "grid_power_w": raw_1x["p_grid"].astype(float),
                "pv_power_w": raw_1x["p_pv"].astype(float),
                "load_power_w": raw_1x["p_out"].astype(float),
                "battery_voltage_v": raw_1x["vbat"].astype(float),
                "battery_current_a": -raw_1x["ibat"].astype(float),
                "battery_soc_pct": raw_1x["soc"].astype(float),
                "battery_soh_pct": raw_1x["soh"].astype(float),
                "battery_temp_c": (raw_1x["tbat"].astype(float) - 32.0) * 5.0 / 9.0,
                "cell_imbalance_mv": raw_1x["dv_cell"].astype(float),
                "battery_status": (
                    raw_1x["state"].astype(str).map(STATE_MAP_1X).fillna(raw_1x["state"].astype(str))
                ),
                "fault_code": _map_1x_err(raw_1x["err"]),
                "cycle_count": raw_1x["cyc"].astype(float),
                "fw_gen": "1.x",
                "raw_unit": raw_1x["unit"].astype(str),
                "raw_timestamp": raw_1x["ts"].astype(str),
                "raw_temp": raw_1x["tbat"].astype(float),
                "raw_temp_unit": "F",
                "raw_current": raw_1x["ibat"].astype(float),
                "raw_soc": raw_1x["soc"].astype(float),
                "raw_state": raw_1x["state"].astype(str),
                "raw_err": raw_1x["err"].astype(str),
            }
        )
        frames.append(r1)

    raw_sub = pd.concat(frames, ignore_index=True)
    raw_sub["flag_bad_ts"] = (raw_sub["timestamp"] < VALID_TS_START) | (
        raw_sub["timestamp"] > VALID_TS_END
    )
    raw_sub["flag_bad_soc"] = (raw_sub["battery_soc_pct"] < 0.0) | (
        raw_sub["battery_soc_pct"] > 100.0
    )
    raw_sub["flag_bad_temp"] = (raw_sub["battery_temp_c"] < -5.0) | (
        raw_sub["battery_temp_c"] > 75.0
    )
    raw_sub["flag_bad_vgrid"] = (raw_sub["grid_voltage_v"] < 0.0) | (
        raw_sub["grid_voltage_v"] > 320.0
    )
    return raw_sub


def load_and_clean(raw_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Load fw 2.x parquet and fw 1.x CSVs, normalize schemas, flag outliers, log fixes."""
    devices_df = pd.read_csv(raw_dir / "devices.csv")
    df_2x = pd.read_parquet(raw_dir / "all_devices.parquet")

    fw1_devices = devices_df[devices_df["gateway_fw"].astype(str).str.startswith("1.")][
        "device_id"
    ].tolist()

    float32_cols = [
        "grid_voltage_v",
        "grid_power_w",
        "pv_power_w",
        "load_power_w",
        "battery_voltage_v",
        "battery_current_a",
        "battery_soc_pct",
        "battery_soh_pct",
        "battery_temp_c",
        "cell_imbalance_mv",
        "cycle_count",
    ]

    df_2x = df_2x.copy()
    df_2x["fw_gen"] = "2.x"
    df_2x["timestamp"] = pd.to_datetime(df_2x["timestamp"])
    df_2x["fault_code"] = df_2x["fault_code"].fillna("not_reported").astype(str)
    df_2x["battery_status"] = df_2x["battery_status"].astype("object")
    for col in float32_cols:
        df_2x[col] = df_2x[col].astype("float32")

    # Load and normalize all 12 fw 1.x CSVs
    fw1_clean_frames = []
    telemetry_dir = raw_dir / "telemetry"
    for dev_id in fw1_devices:
        csv_path = telemetry_dir / f"{dev_id}.csv"
        if not csv_path.exists():
            csv_path = telemetry_dir / f"{dev_id.replace('-', '')}.csv"
        raw_1x = pd.read_csv(csv_path)
        c1 = pd.DataFrame(
            {
                "device_id": _normalize_1x_id(raw_1x["unit"]),
                "timestamp": (
                    pd.to_datetime(raw_1x["ts"], unit="s", utc=True)
                    .dt.tz_convert("Asia/Kolkata")
                    .dt.tz_localize(None)
                ),
                "grid_voltage_v": raw_1x["vac_in"].astype("float32"),
                "grid_power_w": raw_1x["p_grid"].astype("float32"),
                "pv_power_w": raw_1x["p_pv"].astype("float32"),
                "load_power_w": raw_1x["p_out"].astype("float32"),
                "battery_voltage_v": raw_1x["vbat"].astype("float32"),
                "battery_current_a": (-raw_1x["ibat"].astype("float32")).astype("float32"),
                "battery_soc_pct": raw_1x["soc"].astype("float32"),
                "battery_soh_pct": raw_1x["soh"].astype("float32"),
                "battery_temp_c": ((raw_1x["tbat"].astype("float32") - 32.0) * 5.0 / 9.0).astype(
                    "float32"
                ),
                "cell_imbalance_mv": raw_1x["dv_cell"].astype("float32"),
                "battery_status": (
                    raw_1x["state"].astype(str).map(STATE_MAP_1X).fillna(raw_1x["state"].astype(str))
                ),
                "fault_code": _map_1x_err(raw_1x["err"]),
                "cycle_count": raw_1x["cyc"].astype("float32"),
                "fw_gen": "1.x",
            }
        )
        fw1_clean_frames.append(c1)

    df_1x = pd.concat(fw1_clean_frames, ignore_index=True)
    del fw1_clean_frames

    canon_cols = [
        "device_id",
        "timestamp",
        "grid_voltage_v",
        "grid_power_w",
        "pv_power_w",
        "load_power_w",
        "battery_voltage_v",
        "battery_current_a",
        "battery_soc_pct",
        "battery_soh_pct",
        "battery_temp_c",
        "cell_imbalance_mv",
        "battery_status",
        "fault_code",
        "cycle_count",
        "fw_gen",
    ]
    unified = pd.concat([df_2x[canon_cols], df_1x[canon_cols]], ignore_index=True)
    raw_rows_2x = int(len(df_2x))
    raw_rows_1x = int(len(df_1x))
    del df_2x, df_1x
    gc.collect()

    # Compact categorical columns to keep memory footprint low
    for ccol in ["device_id", "battery_status", "fault_code", "fw_gen"]:
        unified[ccol] = unified[ccol].astype("category")

    # Verify sign agreement (>95%) across 1.x and 2.x
    sign_stats = {}
    for gen in ["2.x", "1.x"]:
        sub = unified[unified["fw_gen"] == gen]
        dsg_mask = sub["battery_status"] == "discharging"
        chg_mask = sub["battery_status"] == "charging"
        dsg_agree = float((sub.loc[dsg_mask, "battery_current_a"] > 0).mean() * 100.0)
        chg_agree = float((sub.loc[chg_mask, "battery_current_a"] < 0).mean() * 100.0)
        assert dsg_agree > 95.0, f"{gen} discharging sign agreement {dsg_agree:.2f}% <= 95%"
        assert chg_agree > 95.0, f"{gen} charging sign agreement {chg_agree:.2f}% <= 95%"
        sign_stats[gen] = {
            "discharging_pos_current_pct": round(dsg_agree, 4),
            "charging_neg_current_pct": round(chg_agree, 4),
        }

    # Count out-of-window epoch-reset timestamps & pre-clean sentinel outliers
    bad_ts_mask = (unified["timestamp"] < VALID_TS_START) | (unified["timestamp"] > VALID_TS_END)
    epoch_reset_rows_excluded = int(bad_ts_mask.sum())
    epoch_reset_devices = {
        str(k): int(v)
        for k, v in unified.loc[bad_ts_mask, "device_id"].astype(str).value_counts().items()
    }

    soc_255_1x = int(((unified["fw_gen"] == "1.x") & (unified["battery_soc_pct"] > 100)).sum())
    soc_255_2x = int(((unified["fw_gen"] == "2.x") & (unified["battery_soc_pct"] > 100)).sum())
    temp_neg40_1x = int(((unified["fw_gen"] == "1.x") & (unified["battery_temp_c"] < -5)).sum())
    temp_neg40_2x = int(((unified["fw_gen"] == "2.x") & (unified["battery_temp_c"] < -5)).sum())

    # Count out-of-order devices before sorting
    out_of_order_devices_1x = 0
    out_of_order_devices_2x = 0
    for _, grp in unified.groupby("device_id", sort=False, observed=True):
        if not grp["timestamp"].is_monotonic_increasing:
            if grp["fw_gen"].iloc[0] == "1.x":
                out_of_order_devices_1x += 1
            else:
                out_of_order_devices_2x += 1

    # Flag outliers (never overwrite raw values)
    unified["flag_bad_ts"] = bad_ts_mask
    unified["flag_bad_soc"] = (unified["battery_soc_pct"] < 0.0) | (
        unified["battery_soc_pct"] > 100.0
    )
    unified["flag_bad_temp"] = (unified["battery_temp_c"] < -5.0) | (
        unified["battery_temp_c"] > 75.0
    )
    unified["flag_bad_vgrid"] = (unified["grid_voltage_v"] < 0.0) | (
        unified["grid_voltage_v"] > 320.0
    )

    # Capture anomalous raw rows snapshot
    anom_mask = (
        unified["flag_bad_ts"]
        | unified["flag_bad_soc"]
        | unified["flag_bad_temp"]
        | unified["flag_bad_vgrid"]
    )
    raw_anomalies_df = unified.loc[anom_mask].copy()

    # Filter out-of-window timestamps
    raw_rows_total = int(len(unified))
    clean_df = unified.loc[~bad_ts_mask].copy()
    del unified
    gc.collect()

    # Count exact vs conflicting duplicates before deduplication
    m2 = clean_df["fw_gen"] == "2.x"
    exact_dups_2x = int(clean_df.loc[m2].duplicated().sum())
    key_dups_2x = int(clean_df.loc[m2].duplicated(subset=["device_id", "timestamp"]).sum())
    conflicting_dups_2x = key_dups_2x - exact_dups_2x

    m1 = clean_df["fw_gen"] == "1.x"
    exact_dups_1x = int(clean_df.loc[m1].duplicated().sum())
    key_dups_1x = int(clean_df.loc[m1].duplicated(subset=["device_id", "timestamp"]).sum())
    conflicting_dups_1x = key_dups_1x - exact_dups_1x

    # Sort chronologically and deduplicate on (device_id, timestamp)
    clean_df = clean_df.sort_values(["device_id", "timestamp"], kind="mergesort")
    clean_df = clean_df.drop_duplicates(subset=["device_id", "timestamp"], keep="first").reset_index(
        drop=True
    )

    # Mask sentinel outliers to NaN in clean_* columns
    clean_df["soc_clean"] = clean_df["battery_soc_pct"].where(~clean_df["flag_bad_soc"], np.nan)
    clean_df["temp_clean"] = clean_df["battery_temp_c"].where(~clean_df["flag_bad_temp"], np.nan)
    clean_df["vgrid_clean"] = clean_df["grid_voltage_v"].where(~clean_df["flag_bad_vgrid"], np.nan)

    undoc_counts = {
        str(k): int(v)
        for k, v in clean_df.loc[
            clean_df["fault_code"].astype(str).str.startswith("E_UNDOC_"), "fault_code"
        ]
        .astype(str)
        .value_counts()
        .items()
    }

    fix_log = {
        "fleet_units_total": int(devices_df["device_id"].nunique()),
        "fw_2x_units": int(len(devices_df) - len(fw1_devices)),
        "fw_1x_units_rescued": int(len(fw1_devices)),
        "fw_1x_unit_ids": sorted(fw1_devices),
        "raw_rows_total": raw_rows_total,
        "raw_rows_2x": raw_rows_2x,
        "raw_rows_1x_unified": raw_rows_1x,
        "clean_rows_final": int(len(clean_df)),
        "epoch_reset_rows_excluded": epoch_reset_rows_excluded,
        "epoch_reset_devices": epoch_reset_devices,
        "out_of_order_devices": {
            "fw_2x": out_of_order_devices_2x,
            "fw_1x": out_of_order_devices_1x,
        },
        "duplicates_dropped": {
            "fw_2x_total": key_dups_2x,
            "fw_2x_exact": exact_dups_2x,
            "fw_2x_conflicting": conflicting_dups_2x,
            "fw_1x_total": key_dups_1x,
            "fw_1x_exact": exact_dups_1x,
            "fw_1x_conflicting": conflicting_dups_1x,
            "total_dropped": key_dups_2x + key_dups_1x,
        },
        "sentinel_outliers_flagged": {
            "bad_soc_gt100_or_lt0_raw_total": soc_255_1x + soc_255_2x,
            "bad_soc_1x_raw": soc_255_1x,
            "bad_soc_2x_raw": soc_255_2x,
            "bad_soc_post_dedup": int(clean_df["flag_bad_soc"].sum()),
            "bad_temp_lt_neg5_or_gt75_raw_total": temp_neg40_1x + temp_neg40_2x,
            "bad_temp_1x_raw_f_neg40": temp_neg40_1x,
            "bad_temp_2x_raw_c_neg40": temp_neg40_2x,
            "bad_temp_post_dedup": int(clean_df["flag_bad_temp"].sum()),
            "bad_vgrid_post_dedup": int(clean_df["flag_bad_vgrid"].sum()),
        },
        "undocumented_1x_err_codes": undoc_counts,
        "sign_agreement_verified": sign_stats,
    }

    assert clean_df["device_id"].nunique() == len(devices_df), "Device count mismatch after clean"
    return clean_df, raw_anomalies_df, fix_log


def build_evidence_cards(
    clean_df: pd.DataFrame, devices_df: pd.DataFrame, catalogue_df: pd.DataFrame
) -> pd.DataFrame:
    """Aggregate 5-min telemetry into 1 flat Household Evidence Card per device_id."""
    dev = devices_df.copy()
    dev["existing_usable_kwh"] = _lookup_existing_usable_kwh(dev, catalogue_df)

    # Join catalogue inverter fields via sku
    cat_inv = catalogue_df[["sku", "price_inr", "max_pv_wp"]].drop_duplicates("sku")
    dev = dev.merge(cat_inv, on="sku", how="left")

    # Fill missing hybrid priorities as 'not_entered'; keep non-hybrid as NaN
    is_hyb = dev["system_type"] == "solar_hybrid"
    dev.loc[is_hyb, "output_priority"] = dev.loc[is_hyb, "output_priority"].fillna("not_entered")
    dev.loc[is_hyb, "charger_priority"] = dev.loc[is_hyb, "charger_priority"].fillna("not_entered")

    # Compute row-level indicators directly on clean_df (avoid duplicating 5.66M rows)
    df = clean_df
    dev_idx = dev.set_index("device_id")
    sys_type_row = df["device_id"].astype(str).map(dev_idx["system_type"])
    chem_row = df["device_id"].astype(str).map(dev_idx["battery_chemistry"])
    rated_w_row = df["device_id"].astype(str).map(dev_idx["rated_w"]).astype("float32")
    pv_wp_row = df["device_id"].astype(str).map(dev_idx["pv_capacity_wp"]).astype("float32")

    df["date"] = df["timestamp"].dt.floor("D")
    df["hour"] = df["timestamp"].dt.hour.astype("int8")

    # Vectorized flags
    df["is_outage"] = df["vgrid_clean"] < 140.0
    prev_outage = df["is_outage"].groupby(df["device_id"], sort=False, observed=True).shift(fill_value=False)
    df["outage_ep_start"] = df["is_outage"] & ~prev_outage
    df["outage_ep_id"] = df["outage_ep_start"].groupby(df["device_id"], sort=False, observed=True).cumsum()

    df["is_sag"] = (df["vgrid_clean"] >= 140.0) & (df["vgrid_clean"] < 200.0)
    df["is_high_load"] = (sys_type_row != "grid_tie_solar") & (
        df["load_power_w"] > 0.85 * rated_w_row
    )
    df["is_hot"] = np.where(
        chem_row == "lfp",
        df["temp_clean"] > 38.0,
        np.where(chem_row == "lead_acid", df["temp_clean"] > 35.0, False),
    )
    df["is_deep_dsg"] = (sys_type_row != "grid_tie_solar") & (df["soc_clean"] < 20.0)

    is_day_10_15 = df["hour"].between(10, 14)  # 10:00 <= IST < 15:00
    bypass_mask = (
        (sys_type_row == "solar_hybrid")
        & is_day_10_15
        & (df["soc_clean"] >= 80.0)
        & (df["grid_power_w"] > 50.0)
        & (df["pv_power_w"] < 100.0)
    )
    df["bypass_grid_w"] = np.where(bypass_mask, df["grid_power_w"], 0.0).astype("float32")
    df["is_curtail"] = (
        (sys_type_row == "solar_hybrid")
        & is_day_10_15
        & (df["soc_clean"] >= 98.0)
        & (df["grid_power_w"] >= 0.0)
        & (df["grid_power_w"] <= 50.0)
        & (df["pv_power_w"] < 0.25 * pv_wp_row)
    )
    sunny_imp_mask = (
        (sys_type_row == "solar_hybrid")
        & is_day_10_15
        & (df["pv_power_w"] > 500.0)
        & (df["soc_clean"] > 50.0)
    )
    df["sunny_grid_w"] = np.where(sunny_imp_mask, df["grid_power_w"].clip(lower=0.0), 0.0).astype("float32")

    df["any_outlier_flag"] = df["flag_bad_soc"] | df["flag_bad_temp"] | df["flag_bad_vgrid"]

    # Fault dummies
    fc_str = df["fault_code"].astype(str)
    for code in ["E01", "E02", "E03", "E04", "E05", "E06"]:
        df[f"f_{code}"] = fc_str == code
    df["f_E_UNDOC"] = fc_str.str.startswith("E_UNDOC_")
    df["f_not_reported"] = fc_str == "not_reported"

    # Outage episode durations per device
    out_rows = df.loc[df["is_outage"], ["device_id", "outage_ep_id"]]
    ep_durations = (
        out_rows.groupby(["device_id", "outage_ep_id"], observed=True).size().mul(5.0 / 60.0).rename("dur_hrs")
    )
    ep_stats = (
        ep_durations.groupby("device_id", observed=True)
        .agg(
            median_outage_hrs="median",
            p90_outage_hrs=lambda s: float(np.quantile(s, 0.90)),
        )
        .reset_index()
    )

    # Core per-device aggregation
    grp = df.groupby("device_id", sort=False, observed=True)
    cards = grp.agg(
        fw_gen=("fw_gen", "first"),
        valid_days=("date", "nunique"),
        observed_rows=("timestamp", "count"),
        flagged_outlier_rows=("any_outlier_flag", "sum"),
        outage_episodes=("outage_ep_start", "sum"),
        outage_rows=("is_outage", "sum"),
        sag_rows=("is_sag", "sum"),
        vgrid_valid_rows=("vgrid_clean", "count"),
        E01_count=("f_E01", "sum"),
        E02_count=("f_E02", "sum"),
        E03_count=("f_E03", "sum"),
        E04_count=("f_E04", "sum"),
        E05_count=("f_E05", "sum"),
        E06_count=("f_E06", "sum"),
        E_UNDOC_count=("f_E_UNDOC", "sum"),
        fault_not_reported_rows=("f_not_reported", "sum"),
        avg_load_w=("load_power_w", "mean"),
        p95_load_w=("load_power_w", lambda s: float(s.quantile(0.95)) if s.notna().any() else np.nan),
        high_load_rows=("is_high_load", "sum"),
        load_valid_rows=("load_power_w", "count"),
        load_sum_w=("load_power_w", "sum"),
        pv_sum_w=("pv_power_w", "sum"),
        curtail_rows=("is_curtail", "sum"),
        hot_rows=("is_hot", "sum"),
        deep_dsg_rows=("is_deep_dsg", "sum"),
        soc_valid_rows=("soc_clean", "count"),
        imbalance_p90_mv=(
            "cell_imbalance_mv",
            lambda s: float(s.quantile(0.90)) if s.notna().any() else np.nan,
        ),
        sunny_grid_sum_w=("sunny_grid_w", "sum"),
        bypass_grid_sum_w=("bypass_grid_w", "sum"),
    ).reset_index()
    cards["device_id"] = cards["device_id"].astype(str)
    cards["fw_gen"] = cards["fw_gen"].astype(str)
    ep_stats["device_id"] = ep_stats["device_id"].astype(str)

    cards = dev.merge(cards, on="device_id", how="left").merge(ep_stats, on="device_id", how="left")

    cards["expected_rows"] = cards["valid_days"] * 288
    cards["pct_missing_rows"] = (
        np.maximum(0.0, 1.0 - cards["observed_rows"] / cards["expected_rows"]) * 100.0
    ).round(3)
    cards["outage_hours_total"] = (cards["outage_rows"] * 5.0 / 60.0).round(2)
    cards["median_outage_hrs"] = cards["median_outage_hrs"].fillna(0.0).round(3)
    cards["p90_outage_hrs"] = cards["p90_outage_hrs"].fillna(0.0).round(3)
    cards["low_volt_sag_pct"] = (
        np.where(
            cards["vgrid_valid_rows"] > 0,
            cards["sag_rows"] / cards["vgrid_valid_rows"] * 100.0,
            np.nan,
        )
    ).round(3)
    cards["faults_reported"] = cards["fault_not_reported_rows"] < cards["observed_rows"]

    # Product-type & chemistry isolation guards
    is_gt = cards["system_type"] == "grid_tie_solar"
    is_hyb_c = cards["system_type"] == "solar_hybrid"
    is_lfp = cards["battery_chemistry"] == "lfp"

    cards["high_load_pct"] = np.where(
        ~is_gt & (cards["load_valid_rows"] > 0),
        cards["high_load_rows"] / cards["load_valid_rows"] * 100.0,
        np.nan,
    ).round(3)
    active_months = np.maximum(cards["valid_days"] / 30.4375, 1.0)
    cards["monthly_load_kwh"] = np.where(
        ~is_gt,
        (cards["load_sum_w"] * (5.0 / 60.0) / 1000.0) / active_months,
        np.nan,
    ).round(2)

    cards["solar_yield_kwh_per_kwp_day"] = np.where(
        cards["pv_capacity_wp"] > 0,
        (cards["pv_sum_w"] * (5.0 / 60.0) / 1000.0)
        / (cards["pv_capacity_wp"] / 1000.0)
        / cards["valid_days"],
        np.nan,
    ).round(3)
    cards["battery_full_pv_curtail_hrs"] = np.where(
        is_hyb_c, cards["curtail_rows"] * 5.0 / 60.0, np.nan
    ).round(2)

    cards["hot_hours"] = np.where(~is_gt, cards["hot_rows"] * 5.0 / 60.0, np.nan).round(2)
    cards["deep_discharge_pct"] = np.where(
        ~is_gt & (cards["soc_valid_rows"] > 0),
        cards["deep_dsg_rows"] / cards["soc_valid_rows"] * 100.0,
        np.nan,
    ).round(3)

    # SOH start, end, and annualized slope (LFP only)
    lfp_soh = df.loc[
        (chem_row == "lfp") & df["battery_soh_pct"].between(0.0, 100.0),
        ["device_id", "date", "battery_soh_pct"],
    ]
    daily_soh = lfp_soh.groupby(["device_id", "date"], as_index=False, observed=True)["battery_soh_pct"].median()
    daily_soh["device_id"] = daily_soh["device_id"].astype(str)
    soh_records = []
    for dev_id, sgrp in daily_soh.groupby("device_id"):
        sgrp = sgrp.sort_values("date")
        soh_start = float(sgrp.head(14)["battery_soh_pct"].median())
        soh_end = float(sgrp.tail(14)["battery_soh_pct"].median())
        x = (sgrp["date"] - sgrp["date"].min()).dt.days.to_numpy(dtype=float)
        y = sgrp["battery_soh_pct"].to_numpy(dtype=float)
        slope_yr = float(np.polyfit(x, y, 1)[0] * 365.0) if len(x) >= 14 else np.nan
        soh_records.append(
            {
                "device_id": dev_id,
                "soh_start": round(soh_start, 2),
                "soh_end": round(soh_end, 2),
                "soh_slope_per_yr": round(slope_yr, 3),
            }
        )
    soh_df = pd.DataFrame(soh_records)
    cards = cards.merge(soh_df, on="device_id", how="left")
    # Enforce NaN for non-LFP
    cards.loc[~is_lfp, ["soh_start", "soh_end", "soh_slope_per_yr", "imbalance_p90_mv"]] = np.nan

    # Hybrid settings check
    cards["sunny_grid_import_kwh"] = np.where(
        is_hyb_c, cards["sunny_grid_sum_w"] * (5.0 / 60.0) / 1000.0, np.nan
    ).round(2)
    cards["daytime_bypass_grid_kwh"] = np.where(
        is_hyb_c, cards["bypass_grid_sum_w"] * (5.0 / 60.0) / 1000.0, np.nan
    ).round(2)
    cards["setting_mismatch"] = (
        is_hyb_c
        & (
            (cards["daytime_bypass_grid_kwh"].fillna(0.0) > 100.0)
            | (cards["output_priority"] == "utility_first")
        )
    )

    # Drop intermediate helper columns
    drop_helpers = [
        "outage_rows",
        "sag_rows",
        "vgrid_valid_rows",
        "fault_not_reported_rows",
        "high_load_rows",
        "load_valid_rows",
        "load_sum_w",
        "pv_sum_w",
        "curtail_rows",
        "hot_rows",
        "deep_dsg_rows",
        "soc_valid_rows",
        "sunny_grid_sum_w",
        "bypass_grid_sum_w",
    ]
    cards = cards.drop(columns=drop_helpers)
    return cards


def _build_customer_script(row: pd.Series) -> str:
    """Generate a tailored plain-English phone script for Rohan from measured card metrics."""
    dev_id = row["device_id"]
    area = row["area"]
    model = row["model"]
    diag = row["primary_diagnosis"]
    ctype = row["call_type"]

    if ctype == "Protect":
        details = []
        if pd.notna(row["hot_hours"]) and row["hot_hours"] > 0:
            details.append(f"{row['hot_hours']:.0f} hours above safe battery temperature")
        if pd.notna(row["imbalance_p90_mv"]) and row["imbalance_p90_mv"] > 50:
            details.append(f"cell imbalance hitting {row['imbalance_p90_mv']:.0f} mV (p90)")
        if pd.notna(row["soh_slope_per_yr"]) and row["soh_slope_per_yr"] < -3.0:
            details.append(f"battery SOH trending {row['soh_slope_per_yr']:.1f}%/yr")
        ev = ", ".join(details) if details else "elevated thermal/cell wear indicators"
        return (
            f"Hi, calling from Suryavolt Care about your {model} ({dev_id}) in {area}. "
            f"Our remote check flagged early battery stress ({ev}). Before you see shorter backup, "
            f"let's check ventilation around the battery cabinet and schedule a preventive Battery Health Plan check."
        )
    if diag == "Solar Bill Mismatch — Stale/Blank Setting":
        prio = row["output_priority"]
        bypass_kwh = row["daytime_bypass_grid_kwh"] if pd.notna(row["daytime_bypass_grid_kwh"]) else 0.0
        return (
            f"Hi, calling from Suryavolt Care about your {model} ({dev_id}) in {area}. "
            f"Your panels yielded only {row['solar_yield_kwh_per_kwp_day']:.2f} kWh/kWp/day while the inverter drew "
            f"{bypass_kwh:.0f} kWh from the grid during sunny daytime hours (declared output_priority='{prio}'). "
            f"Switching to solar-first priority is a free setting fix that immediately cuts your daytime grid bill."
        )
    if diag == "Overload Trip":
        return (
            f"Hi, calling from Suryavolt Care about your {model} ({dev_id}) in {area}. "
            f"We noticed {int(row['E01_count'])} overload readings and sustained load peaking at {row['p95_load_w']:.0f} W "
            f"against your {int(row['rated_w'])} W limit ({row['high_load_pct']:.1f}% high-load time). "
            f"Let's review which heavy appliances are on the backed-up circuit so the inverter stops tripping."
        )
    if diag == "Early Backup Cutoff":
        return (
            f"Hi, calling from Suryavolt Care about your {model} ({dev_id}) in {area}. "
            f"Across {int(row['outage_episodes'])} power cuts ({row['outage_hours_total']:.1f} hrs total), "
            f"your battery hit deep discharge {row['deep_discharge_pct']:.1f}% of the time "
            f"({int(row['E03_count'])} low-battery cutoffs, {int(row['E_UNDOC_count'])} low-SOC warnings). "
            f"Let's check critical-load wiring or right-sizing your battery bank."
        )
    if diag == "11 AM Full / Solar Waste":
        return (
            f"Hi, calling from Suryavolt Care about your {model} ({dev_id}) in {area}. "
            f"Your battery sat >=98% full for {row['battery_full_pv_curtail_hrs']:.0f} sunny daytime hours while solar "
            f"output tapered off. Shifting daytime loads like washing/pumping to 11 AM–3 PM will capture free solar power."
        )
    return (
        f"Hi, calling from Suryavolt Care about {dev_id} in {area}. "
        f"We'd like to do a quick preventive check on your {model}."
    )


def run_part2_diagnosis(cards_df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Diagnose every unit against 5 signatures, run cohort Spearman tests, rank Top 15 call list."""
    df = cards_df.copy()

    sig_overload = (df["E01_count"] > 0) | (df["high_load_pct"].fillna(0.0) > 5.0)
    sig_cutoff = (
        (df["E03_count"] > 0)
        | (df["E_UNDOC_count"] > 0)
        | ((df["outage_episodes"] > 5) & (df["deep_discharge_pct"].fillna(0.0) > 15.0))
    )
    sig_setting = (df["system_type"] == "solar_hybrid") & (
        df["daytime_bypass_grid_kwh"].fillna(0.0) > 100.0
    )
    sig_curtail = (df["system_type"] == "solar_hybrid") & (
        df["battery_full_pv_curtail_hrs"].fillna(0.0) > 150.0
    )
    sig_wear = (
        (df["hot_hours"].fillna(0.0) > 200.0)
        | (df["imbalance_p90_mv"].fillna(0.0) > 80.0)
        | (df["soh_slope_per_yr"].fillna(0.0) < -5.0)
        | (df["E04_count"] > 100)
    )

    all_sigs = []
    prim_diag = []
    call_type = []
    sev_scores = []
    ev_summaries = []

    for i in range(len(df)):
        row = df.iloc[i]
        sigs = []
        # Compute component scores to rank and select primary diagnosis transparently
        comp_scores: list[tuple[str, str, float]] = []

        if sig_wear.iloc[i]:
            sigs.append("Thermal / Cell Wear Risk")
            w_score = (
                max(0.0, (row["hot_hours"] if pd.notna(row["hot_hours"]) else 0.0) / 50.0) * 2.5
                + max(0.0, ((row["imbalance_p90_mv"] if pd.notna(row["imbalance_p90_mv"]) else 0.0) - 50.0) / 8.0)
                + max(0.0, -(row["soh_slope_per_yr"] if pd.notna(row["soh_slope_per_yr"]) else 0.0) * 5.0)
                + min(row["E04_count"] / 150.0, 25.0)
            )
            comp_scores.append(("Thermal / Cell Wear Risk", "Protect", 18.0 + w_score))

        if sig_setting.iloc[i]:
            sigs.append("Solar Bill Mismatch — Stale/Blank Setting")
            s_score = (row["daytime_bypass_grid_kwh"] if pd.notna(row["daytime_bypass_grid_kwh"]) else 0.0) / 35.0
            comp_scores.append(("Solar Bill Mismatch — Stale/Blank Setting", "Fix", 16.0 + s_score))

        if sig_overload.iloc[i]:
            sigs.append("Overload Trip")
            o_score = min(row["E01_count"] / 200.0, 25.0) + (
                row["high_load_pct"] if pd.notna(row["high_load_pct"]) else 0.0
            ) * 1.5
            comp_scores.append(("Overload Trip", "Fix", 8.0 + o_score))

        if sig_cutoff.iloc[i]:
            sigs.append("Early Backup Cutoff")
            has_fault = (row["E03_count"] > 0) or (row["E_UNDOC_count"] > 0)
            c_type = "Fix" if has_fault else "Advise"
            c_score = (
                min(row["E03_count"] / 20.0, 15.0)
                + min(row["E_UNDOC_count"] / 10.0, 10.0)
                + (row["deep_discharge_pct"] if pd.notna(row["deep_discharge_pct"]) else 0.0) * 0.4
            )
            comp_scores.append(("Early Backup Cutoff", c_type, 6.0 + c_score))

        if sig_curtail.iloc[i]:
            sigs.append("11 AM Full / Solar Waste")
            curt_score = (
                row["battery_full_pv_curtail_hrs"] if pd.notna(row["battery_full_pv_curtail_hrs"]) else 0.0
            ) / 50.0
            comp_scores.append(("11 AM Full / Solar Waste", "Advise", 4.0 + curt_score))

        if not sigs:
            all_sigs.append("No clear signature")
            prim_diag.append("No clear signature")
            call_type.append("None")
            sev_scores.append(0.0)
            ev_summaries.append("All metrics within normal operating bands")
        else:
            all_sigs.append("; ".join(sigs))
            # Highest component score determines primary diagnosis & call_type
            comp_scores.sort(key=lambda x: x[2], reverse=True)
            prim_diag.append(comp_scores[0][0])
            call_type.append(comp_scores[0][1])
            total_sev = round(sum(x[2] for x in comp_scores), 2)
            sev_scores.append(total_sev)

            ev_parts = []
            if row["E01_count"] > 0:
                ev_parts.append(f"E01={int(row['E01_count'])}")
            if row["E03_count"] > 0:
                ev_parts.append(f"E03={int(row['E03_count'])}")
            if row["E04_count"] > 0:
                ev_parts.append(f"E04={int(row['E04_count'])}")
            if row["E_UNDOC_count"] > 0:
                ev_parts.append(f"E_UNDOC={int(row['E_UNDOC_count'])}")
            if pd.notna(row["high_load_pct"]) and row["high_load_pct"] > 5.0:
                ev_parts.append(f"high_load={row['high_load_pct']:.1f}%")
            if pd.notna(row["daytime_bypass_grid_kwh"]) and row["daytime_bypass_grid_kwh"] > 100.0:
                ev_parts.append(
                    f"daytime_bypass={row['daytime_bypass_grid_kwh']:.0f}kWh (yield={row['solar_yield_kwh_per_kwp_day']:.2f}, prio={row['output_priority']})"
                )
            if pd.notna(row["battery_full_pv_curtail_hrs"]) and row["battery_full_pv_curtail_hrs"] > 150.0:
                ev_parts.append(f"pv_curtail={row['battery_full_pv_curtail_hrs']:.0f}h")
            if pd.notna(row["hot_hours"]) and row["hot_hours"] > 200.0:
                ev_parts.append(f"hot={row['hot_hours']:.0f}h")
            if pd.notna(row["imbalance_p90_mv"]) and row["imbalance_p90_mv"] > 80.0:
                ev_parts.append(f"imbal_p90={row['imbalance_p90_mv']:.0f}mV")
            if pd.notna(row["soh_slope_per_yr"]) and row["soh_slope_per_yr"] < -5.0:
                ev_parts.append(f"soh_slope={row['soh_slope_per_yr']:.1f}%/yr")
            if pd.notna(row["deep_discharge_pct"]) and row["deep_discharge_pct"] > 15.0:
                ev_parts.append(f"deep_dsg={row['deep_discharge_pct']:.1f}%")
            ev_summaries.append(", ".join(ev_parts))

    df["all_signatures"] = all_sigs
    df["primary_diagnosis"] = prim_diag
    df["call_type"] = call_type
    df["severity_score"] = sev_scores
    df["evidence_summary"] = ev_summaries

    # Technician hunch test (Spearman rank correlation) on LFP cohorts
    cohort_stats = {}
    cohorts_to_test = {
        "helios_3750_lfp": df[
            (df["model"] == "Suryavolt Helios 3750") & (df["battery_chemistry"] == "lfp")
        ],
        "pooled_lfp": df[df["battery_chemistry"] == "lfp"],
    }
    for cname, csub in cohorts_to_test.items():
        c_res = {"n": int(len(csub)), "exposures": {}}
        for exp in ["hot_hours", "imbalance_p90_mv", "deep_discharge_pct"]:
            valid = csub[[exp, "soh_slope_per_yr"]].dropna()
            if len(valid) >= 3 and valid[exp].nunique() > 1 and valid["soh_slope_per_yr"].nunique() > 1:
                rho, pval = stats.spearmanr(valid[exp], valid["soh_slope_per_yr"])
                c_res["exposures"][exp] = {
                    "n_valid": int(len(valid)),
                    "spearman_rho": round(float(rho), 4),
                    "p_value": round(float(pval), 6),
                }
            else:
                c_res["exposures"][exp] = {"n_valid": int(len(valid)), "note": "Insufficient variance/n"}
        cohort_stats[cname] = c_res

    # Build Top 15 call list (reserving >=2 slots for highest-priority Advise households)
    flagged = df[df["primary_diagnosis"] != "No clear signature"].sort_values(
        ["severity_score", "outage_hours_total"], ascending=[False, False]
    )
    advise_reserved = flagged[flagged["call_type"] == "Advise"].head(2)
    other_top = flagged[~flagged["device_id"].isin(advise_reserved["device_id"])].head(
        15 - len(advise_reserved)
    )
    top15 = (
        pd.concat([other_top, advise_reserved], ignore_index=True)
        .sort_values(["severity_score", "outage_hours_total"], ascending=[False, False])
        .reset_index(drop=True)
    )
    top15.insert(0, "rank", np.arange(1, len(top15) + 1))
    top15["customer_script"] = top15.apply(_build_customer_script, axis=1)

    call_cols = [
        "rank",
        "device_id",
        "area",
        "system_type",
        "model",
        "battery_chemistry",
        "call_type",
        "primary_diagnosis",
        "all_signatures",
        "severity_score",
        "evidence_summary",
        "customer_script",
    ]
    call_list_df = top15[call_cols].copy()
    return df, call_list_df, cohort_stats


def _assign_sku_play(row: pd.Series, catalogue_df: pd.DataFrame) -> tuple[str, str]:
    """Rule-based catalogue SKU recommendation grounded strictly in device telemetry."""
    outage_hrs = row["median_outage_hrs"]
    sag_pct = row["median_sag_pct"]
    solar_yield = row["median_solar_yield"]
    high_load = row["median_high_load_pct"]
    mismatch_n = row["setting_mismatch_n"]

    if outage_hrs >= 100.0:
        if high_load >= 2.0 or row["solar_hybrid_n"] >= row["home_ups_n"]:
            return (
                "High Outage + Heavy Load -> Solar Hybrid + High-Ah LFP",
                "HELIOS-3750 (Suryavolt Helios 3750) + BAT-LFP-48-100 (LithiumCore 48V 100Ah)",
            )
        return (
            "Severe Outages -> High-Ah Pure-Sine UPS + LFP",
            "ARIA-PRO-2250 (Suryavolt Aria Pro 2250) + BAT-LFP-24-100 (LithiumCore 24V 100Ah)",
        )
    if outage_hrs >= 35.0:
        if sag_pct >= 0.10:
            return (
                "Moderate Outages + Voltage Sags -> Pure-Sine Hybrid / Wide-AVR UPS",
                "HELIOS-2750 (Suryavolt Helios 2750) + BAT-LFP-24-100 / ARIA-PRO-1100",
            )
        return (
            "Moderate Outages -> Mid-Size Solar Hybrid + LFP",
            "HELIOS-2750 (Suryavolt Helios 2750) + BAT-LFP-24-100 + PV-KIT-1KW",
        )
    if mismatch_n > 0:
        return (
            "Low Outages + Hybrid Setting Mismatch -> Grid-Tie Solar + Config Audit",
            "HELIOS-GT-3K (Suryavolt Helios GT 3K) + PV-KIT-1KW; SVC-CONFIG for hybrids",
        )
    if pd.notna(solar_yield) and solar_yield >= 3.5:
        return (
            "Low Outages + Strong Solar Yield -> Grid-Tie Solar Bill Saver",
            "HELIOS-GT-3K / HELIOS-GT-5K + PV-KIT-1KW",
        )
    return (
        "Low Outages -> Pure-Sine Entry Backup / Solar Add-On",
        "ARIA-PRO-1000 (Suryavolt Aria Pro 1000) + BAT-TUB-150 / HELIOS-GT-3K",
    )


def run_part3_areas(
    cards_df: pd.DataFrame, catalogue_df: pd.DataFrame
) -> tuple[pd.DataFrame, dict]:
    """Aggregate device telemetry by area, run Kruskal-Wallis market test, and map SKU plays."""
    grp = cards_df.groupby("area", as_index=False)
    area_df = grp.agg(
        unit_count=("device_id", "count"),
        area_type=("area_type", "first"),
        home_ups_n=("system_type", lambda s: int((s == "home_ups").sum())),
        solar_hybrid_n=("system_type", lambda s: int((s == "solar_hybrid").sum())),
        grid_tie_solar_n=("system_type", lambda s: int((s == "grid_tie_solar").sum())),
        median_outage_hrs=("outage_hours_total", "median"),
        p90_outage_hrs=("outage_hours_total", lambda s: float(np.quantile(s, 0.90))),
        median_sag_pct=("low_volt_sag_pct", "median"),
        median_high_load_pct=("high_load_pct", "median"),
        median_solar_yield=("solar_yield_kwh_per_kwp_day", "median"),
        setting_mismatch_n=("setting_mismatch", lambda s: int(s.sum())),
    )

    area_df["sample_flag"] = np.where(
        area_df["unit_count"] >= 8, "Adequate (n>=8)", "Thin Sample (n<8)"
    )

    # Kruskal-Wallis H-test across areas (all 12 areas have n >= 3)
    area_groups_outage = [
        g["outage_hours_total"].dropna().to_numpy()
        for _, g in cards_df.groupby("area")
        if g["outage_hours_total"].notna().sum() >= 3
    ]
    area_groups_sag = [
        g["low_volt_sag_pct"].dropna().to_numpy()
        for _, g in cards_df.groupby("area")
        if g["low_volt_sag_pct"].notna().sum() >= 3
    ]
    h_out, p_out = stats.kruskal(*area_groups_outage)
    h_sag, p_sag = stats.kruskal(*area_groups_sag)

    # Also test across area_type (n = 4..16)
    atype_groups_outage = [
        g["outage_hours_total"].dropna().to_numpy()
        for _, g in cards_df.groupby("area_type")
        if g["outage_hours_total"].notna().sum() >= 3
    ]
    h_at, p_at = stats.kruskal(*atype_groups_outage)

    iqr_ratio = float(
        area_df["median_outage_hrs"].max() / max(area_df["median_outage_hrs"].min(), 0.1)
    )
    if (p_out < 0.05) and (iqr_ratio > 3.0):
        market_verdict = (
            f"Multiple distinct micro-markets (Kruskal-Wallis H={h_out:.2f}, p={p_out:.2e}; "
            f"outage spread {area_df['median_outage_hrs'].min():.1f}–{area_df['median_outage_hrs'].max():.1f} hrs/yr, "
            f"{iqr_ratio:.1f}x ratio; note all individual areas have n=3..7)"
        )
    else:
        market_verdict = (
            f"Single uniform market / insufficient separation (Kruskal-Wallis H={h_out:.2f}, p={p_out:.4f})"
        )

    plays = area_df.apply(lambda r: _assign_sku_play(r, catalogue_df), axis=1)
    area_df["dominant_pain_point"] = [p[0] for p in plays]
    area_df["recommended_sku_play"] = [p[1] for p in plays]

    # Composite opportunity/pain ranking (normalized outage hrs + sag %)
    out_norm = area_df["median_outage_hrs"] / max(area_df["median_outage_hrs"].max(), 1.0)
    sag_norm = area_df["median_sag_pct"] / max(area_df["median_sag_pct"].max(), 0.01)
    area_df["priority_score"] = (0.70 * out_norm + 0.30 * sag_norm).round(3)
    area_df = area_df.sort_values(
        ["priority_score", "median_outage_hrs"], ascending=[False, False]
    ).reset_index(drop=True)
    area_df.insert(0, "area_rank", np.arange(1, len(area_df) + 1))

    for col in [
        "median_outage_hrs",
        "p90_outage_hrs",
        "median_sag_pct",
        "median_high_load_pct",
        "median_solar_yield",
    ]:
        area_df[col] = area_df[col].round(2)

    area_df["market_verdict"] = market_verdict

    market_stats = {
        "kruskal_area_outage_H": round(float(h_out), 4),
        "kruskal_area_outage_p": float(p_out),
        "kruskal_area_sag_H": round(float(h_sag), 4),
        "kruskal_area_sag_p": float(p_sag),
        "kruskal_area_type_outage_H": round(float(h_at), 4),
        "kruskal_area_type_outage_p": float(p_at),
        "market_verdict": market_verdict,
        "top_area": str(area_df.iloc[0]["area"]),
    }
    return area_df, market_stats


def save_demo_traces(
    raw_dir: Path,
    clean_df: pd.DataFrame,
    devices_df: pd.DataFrame,
    target_ids: list[str],
    out_path: Path,
) -> int:
    """Persist side-by-side raw and cleaned rows for target demo/call-list devices."""
    r_sub = _extract_raw_for_targets(raw_dir, target_ids, devices_df)
    c_sub = clean_df[clean_df["device_id"].astype(str).isin(target_ids)][
        [
            "device_id",
            "timestamp",
            "soc_clean",
            "temp_clean",
            "vgrid_clean",
            "battery_current_a",
            "battery_status",
            "fault_code",
        ]
    ].copy()
    c_sub["device_id"] = c_sub["device_id"].astype(str)
    c_sub["battery_status"] = c_sub["battery_status"].astype(str)
    c_sub["fault_code"] = c_sub["fault_code"].astype(str)
    c_sub = c_sub.rename(
        columns={
            "battery_current_a": "clean_current_a",
            "battery_status": "clean_status",
            "fault_code": "clean_fault_code",
        }
    )
    traces = r_sub.merge(c_sub, on=["device_id", "timestamp"], how="left")
    traces["raw_err"] = traces["raw_err"].astype(str)
    traces["raw_state"] = traces["raw_state"].astype(str)
    traces = traces.sort_values(["device_id", "timestamp"], kind="mergesort").reset_index(drop=True)
    traces.to_parquet(out_path, index=False)
    return len(traces)


def main() -> None:
    t0 = time.perf_counter()
    OUT_DATA_DIR.mkdir(parents=True, exist_ok=True)

    devices_df = pd.read_csv(RAW_DIR / "devices.csv")
    catalogue_df = pd.read_csv(RAW_DIR / "catalogue.csv")

    print("[1/5] Loading and cleaning raw telemetry (fw 2.x + fw 1.x)...")
    clean_df, _, fix_log = load_and_clean(RAW_DIR)

    print("[2/5] Building Household Evidence Cards...")
    cards_df = build_evidence_cards(clean_df, devices_df, catalogue_df)

    print("[3/5] Running Part 2 diagnosis, cohort hunch test & call list...")
    cards_df, call_list_df, cohort_stats = run_part2_diagnosis(cards_df)

    print("[4/5] Running Part 3 area analysis & market verdict...")
    area_df, market_stats = run_part3_areas(cards_df, catalogue_df)

    top_area = market_stats["top_area"]
    top_area_ids = cards_df.loc[cards_df["area"] == top_area, "device_id"].tolist()
    target_ids = sorted(
        set(call_list_df["device_id"].tolist())
        | set(top_area_ids)
        | {"SV-0028", "SV-0054"}
    )

    print(f"[5/5] Saving artifacts & demo traces ({len(target_ids)} target units)...")
    trace_rows = save_demo_traces(
        RAW_DIR, clean_df, devices_df, target_ids, OUT_DATA_DIR / "demo_traces.parquet"
    )

    fix_log["cohort_hunch_test"] = cohort_stats
    fix_log["part3_market_test"] = market_stats
    fix_log["demo_trace_units"] = target_ids
    fix_log["demo_trace_rows"] = int(trace_rows)

    cards_df.to_parquet(OUT_DATA_DIR / "cards.parquet", index=False)
    call_list_df.to_csv(OUT_DATA_DIR / "call_list.csv", index=False)
    area_df.to_csv(OUT_DATA_DIR / "area_summary.csv", index=False)
    with open(OUT_DATA_DIR / "fix_log.json", "w", encoding="utf-8") as f:
        json.dump(fix_log, f, indent=2)

    # Inline Verification Gates
    assert len(cards_df) == 54, f"Expected 54 cards, got {len(cards_df)}"
    assert (cards_df["fw_gen"] == "2.x").sum() == 42
    assert (cards_df["fw_gen"] == "1.x").sum() == 12
    assert (
        cards_df.loc[cards_df["system_type"] == "grid_tie_solar", ["soh_end", "hot_hours", "monthly_load_kwh"]]
        .isna()
        .all()
        .all()
    ), "grid_tie_solar battery/load fields must stay NaN"
    assert (
        cards_df.loc[cards_df["battery_chemistry"] == "lead_acid", ["soh_end", "imbalance_p90_mv"]]
        .isna()
        .all()
        .all()
    ), "lead_acid BMS SOH/imbalance fields must stay NaN"
    assert len(call_list_df) == 15, f"Expected 15 call_list rows, got {len(call_list_df)}"
    assert (call_list_df["call_type"] == "Protect").sum() >= 2
    assert (call_list_df["call_type"] == "Fix").sum() >= 2
    assert (call_list_df["call_type"] == "Advise").sum() >= 2
    assert call_list_df["customer_script"].str.len().min() > 20, "Empty customer_script detected"
    assert area_df["unit_count"].sum() == 54, "Area unit_count sum must equal 54"

    elapsed = time.perf_counter() - t0
    print(f"Pipeline completed in {elapsed:.2f}s. All inline assertions PASSED.")


if __name__ == "__main__":
    main()
