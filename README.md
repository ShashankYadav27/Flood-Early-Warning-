# Highway Bridge Flood Early-Warning System (Sensor–IoT Case Study 1)

Off-grid flood early-warning design, Indian-seller Bill of Materials (under ₹25,000), 5-cloudy-day solar/LiFePO4 power budget, and 3-year Python simulation validated on real 15-minute river telemetry.

## Public Stations & Data Sources
- **River:** River Tyne (Northumberland, UK) — **33.2 km** gauge separation
- **Upstream Gauge (Mains + Good Signal):** `Haltwhistle` (South Tyne), UK Environment Agency Hydrology API  
  Measure ID: `70595640-1c65-4cfc-be3d-89c730c782ae-level-i-900-m-qualified` (`54.9678°N, 2.4601°W`)
- **Downstream Bridge Gauge (Off-Grid, Weak Signal):** `Bywell`, UK Environment Agency Hydrology API  
  Measure ID: `e786e60f-a0f1-4955-aa57-f22ba39c7427-level-i-900-m-qualified` (`54.9498°N, 1.9404°W`)
- **Rainfall:** Open-Meteo Historical Weather API (`hourly precipitation`, UTC) at Bywell (`54.9498°N, 1.9404°W`)
- **Period:** `2023-01-02` to `2025-12-30` (`105,024` synchronized 15-minute intervals; **14 danger-level flood crossings**)

## Quick Start (Runs in 3 Commands)

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python -m src.run_simulation
```

*(Optional)* Re-download the live UK EA + Open-Meteo data from scratch:
```powershell
.\.venv\Scripts\python -m src.fetch_data
```

*(Optional)* Regenerate the PDF Design Pack and 14-slide PPTX presentation:
```powershell
.\.venv\Scripts\python -m src.build_deliverables
```

## Repository Structure
- `data/river_tyne_haltwhistle_bywell_2023_2025.csv` — Aligned 15-min upstream, downstream, and hourly rainfall dataset
- `data/stations_metadata.json` — Station coordinates and UK EA measure identifiers
- `src/fetch_data.py` — Live downloader for UK EA Hydrology API & Open-Meteo API
- `src/alert_engine.py` — Fixed-seed (`seed=42`) fault injector, spike/stuck/silent filter, upstream routing, and 3-level 2-hour hysteresis state machine
- `src/power_budget.py` — Daily energy budget, 5-cloudy-day autonomy math, and annual OPEX
- `src/run_simulation.py` — Runs 2023 calibration + 2024–2025 out-of-sample simulation and exports plots & CSV tables to `outputs/`
- `src/build_deliverables.py` — Generates `deliverables/Design_Pack_Bridge_Flood_Early_Warning.pdf` and `deliverables/Bridge_Flood_Early_Warning_Presentation.pptx`
- `deliverables/` — Submission-ready PDF Design Pack & 14-slide PowerPoint deck
- `outputs/` — Generated plots (`fig1`–`fig5`), `lead_times.csv`, `false_alarms.csv`, `power_budget.json`, and `metrics.json`

## Key Results Summary
- **Bridge Levels (Bywell):** Warning (2% exc.) = `2.306 m` | Danger (0.5% exc.) = `3.237 m` | HFL = `4.853 m` | Deck Bottom = `6.353 m`
- **Lead Time:** **14 / 14** danger crossings caught at **≥ 60 minutes** (`min = 60 min`, `median = 90 min`, `max = 165 min` during 6h sensor outage)
- **False Level 3 Alerts:** **1.33 / year** across 2023–2025 (`1.50 / year` on 2024–2025 out-of-sample test; target `≤ 2 / year`)
- **Total System BOM:** **₹22,889** (under ₹25,000 cap, verified Indian seller links as of `2026-12-04`)
- **Power Autonomy:** `12.8V 12Ah LiFePO4` (`122.88 Wh` usable) + `20W` Solar Panel survives **5+ consecutive cloudy days** (`5.84 Wh/day` standby)
