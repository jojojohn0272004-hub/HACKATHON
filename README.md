# Home Ledger ("The Silent Fleet")

**InferWorks Hackathon 2026 — Suryavolt Power Systems**  
A traceable, deterministic energy analytics & showroom advisory system turning 12 months of dual-firmware (`fw 2.x` + `fw 1.x`) 5-minute inverter telemetry into board-ready service, sales, and customer buying decisions.

---

## Quick Start (Out-of-the-Box Mode)

Cloning this repository already includes the lightweight precomputed artifacts (`data/cards.parquet`, `data/call_list.csv`, `data/area_summary.csv`, `data/fix_log.json`, `data/catalogue.csv`), exported 300-DPI charts (`outputs/*.png`), offline static advisor (`outputs/advisor_static.html`), and the 5-slide submission deck (`slides_5page.pdf`).

```bash
# 1. Install minimal dependencies
pip install -r requirements.txt

# 2. Verify Part 4 Showroom Advisor on 4 real households (CLI)
python advisor.py

# 3. Launch the 4-tab Streamlit application
streamlit run app.py
```

> **Note on Raw-vs-Clean Telemetry Drilldown:** Because `data/raw/` and the 49 MB `data/demo_traces.parquet` archive are excluded from version control, Tab 2's expandable raw-vs-clean row inspector displays an informational prompt on a fresh clone until you run the full pipeline rebuild below.

---

## Full Pipeline Rebuild (From Raw Telemetry)

To regenerate all artifacts from scratch (`5,658,105` raw rows across `42` `fw 2.x` units and `12` `fw 1.x` CSVs):

1. Place `devices.csv`, `catalogue.csv`, `all_devices.parquet`, and the `telemetry/` folder inside `data/raw/`.
2. Run the end-to-end ETL, Part 2 diagnosis, and Part 3 area analytics pipeline:
   ```bash
   python pipeline.py
   ```
3. Regenerate static charts, offline HTML backup, and the 5-page submission PDF:
   ```bash
   python export_charts.py
   python build_slides_pdf.py
   ```

---

## Project Structure

- `pipeline.py` — Dual-firmware (`2.x` + `1.x`) cleaning, outlier flagging, Household Evidence Cards, Part 2 diagnosis/cohort Spearman hunch test, and Part 3 Kruskal-Wallis area verdict.
- `advisor.py` — Deterministic Part 4 Showroom Advisor calibrated to **KERC Tariff Order dated 27.03.2025 (Schedule LT-1, FY 2026–27)** and **PM Surya Ghar** subsidies.
- `app.py` — 4-tab interactive Streamlit UI (`Field Guide & Data Rescue`, `Proactive Call List`, `Area Market Verdict`, `Showroom Advisor`).
- `export_charts.py` — Exports 300-DPI PNG figures (`outputs/slide2_*.png`, `slide3_*.png`, `slide4_*.png`) and `outputs/advisor_static.html`.
- `build_slides_pdf.py` — Generates `slides_5page.pdf` (strictly 5 pages in mandatory order).
- `data/` — Lightweight precomputed artifacts (`cards.parquet`, `call_list.csv`, `area_summary.csv`, `fix_log.json`, `catalogue.csv`).
- `outputs/` — Exported slide charts and offline HTML fallback.
