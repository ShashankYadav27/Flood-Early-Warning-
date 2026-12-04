"""Download and align 15-minute river levels from the UK Environment Agency Hydrology API
and hourly precipitation from the Open-Meteo Historical Weather API.

Stations (River Tyne, Northumberland, UK — 33.2 km apart):
  - Upstream:   Haltwhistle (South Tyne), ID 70595640-1c65-4cfc-be3d-89c730c782ae-level-i-900-m-qualified
  - Downstream: Bywell (Bridge site),     ID e786e60f-a0f1-4955-aa57-f22ba39c7427-level-i-900-m-qualified
"""
from __future__ import annotations

import io
import json
from pathlib import Path
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent.parent
DATA_PATH = ROOT / "data" / "river_tyne_haltwhistle_bywell_2023_2025.csv"
META_PATH = ROOT / "data" / "stations_metadata.json"

STATIONS = {
    "river": "River Tyne (Northumberland, UK)",
    "distance_km": 33.2,
    "start_date": "2023-01-01",
    "end_date": "2025-12-31",
    "upstream": {
        "name": "Haltwhistle",
        "measure_id": "70595640-1c65-4cfc-be3d-89c730c782ae-level-i-900-m-qualified",
        "lat": 54.9678,
        "lon": -2.4601,
    },
    "downstream": {
        "name": "Bywell (Bridge Site)",
        "measure_id": "e786e60f-a0f1-4955-aa57-f22ba39c7427-level-i-900-m-qualified",
        "lat": 54.9498,
        "lon": -1.9404,
    },
}


def build_dataset_from_frames(df_up: pd.DataFrame, df_dn: pd.DataFrame, rain_json: dict) -> pd.DataFrame:
    """Merge upstream, downstream (15-min), and hourly rainfall onto a uniform 15-min grid."""
    up = df_up[["dateTime", "value"]].rename(columns={"dateTime": "dt", "value": "value_up"})
    dn = df_dn[["dateTime", "value"]].rename(columns={"dateTime": "dt", "value": "value_dn"})
    up["dt"] = pd.to_datetime(up["dt"])
    dn["dt"] = pd.to_datetime(dn["dt"])

    merged = pd.merge(up, dn, on="dt", how="inner").sort_values("dt").drop_duplicates("dt")
    full_idx = pd.date_range(merged["dt"].min(), merged["dt"].max(), freq="15min")
    merged = merged.set_index("dt").reindex(full_idx).rename_axis("dt").reset_index()

    merged["value_up_clean"] = merged["value_up"].interpolate(limit=8)
    merged["value_dn_clean"] = merged["value_dn"].interpolate(limit=8)

    rain_df = pd.DataFrame({
        "dt": pd.to_datetime(rain_json["hourly"]["time"]),
        "rain_mm": rain_json["hourly"]["precipitation"],
    }).sort_values("dt")

    out = pd.merge_asof(merged.sort_values("dt"), rain_df, on="dt", direction="backward")
    return out[["dt", "value_up_clean", "value_dn_clean", "rain_mm"]]


def fetch_live_and_save() -> Path:
    """Fetch live data from UK EA Hydrology API + Open-Meteo and save to data/."""
    DATA_PATH.parent.mkdir(parents=True, exist_ok=True)
    up_url = f"https://environment.data.gov.uk/hydrology/id/measures/{STATIONS['upstream']['measure_id']}/readings.csv"
    dn_url = f"https://environment.data.gov.uk/hydrology/id/measures/{STATIONS['downstream']['measure_id']}/readings.csv"
    params = {"min-date": STATIONS["start_date"], "max-date": STATIONS["end_date"], "_limit": 200000}

    print("Fetching upstream gauge (Haltwhistle)...")
    r_up = requests.get(up_url, params=params, timeout=60)
    r_up.raise_for_status()
    print("Fetching downstream gauge (Bywell)...")
    r_dn = requests.get(dn_url, params=params, timeout=60)
    r_dn.raise_for_status()

    print("Fetching hourly rainfall from Open-Meteo...")
    r_om = requests.get(
        "https://archive-api.open-meteo.com/v1/archive",
        params={
            "latitude": STATIONS["downstream"]["lat"],
            "longitude": STATIONS["downstream"]["lon"],
            "start_date": STATIONS["start_date"],
            "end_date": STATIONS["end_date"],
            "hourly": "precipitation",
            "timezone": "UTC",
        },
        timeout=60,
    )
    r_om.raise_for_status()

    df = build_dataset_from_frames(
        pd.read_csv(io.StringIO(r_up.text)),
        pd.read_csv(io.StringIO(r_dn.text)),
        r_om.json(),
    )
    df.to_csv(DATA_PATH, index=False)
    META_PATH.write_text(json.dumps(STATIONS, indent=2), encoding="utf-8")
    print(f"Saved {len(df)} rows to {DATA_PATH}")
    return DATA_PATH


if __name__ == "__main__":
    fetch_live_and_save()
