"""Power budget, battery autonomy (5 cloudy days), solar panel sizing, and annual OPEX
for the Highway Bridge Flood Early-Warning System.
"""
from __future__ import annotations

import json
from pathlib import Path


def compute_power_and_cost() -> dict:
    # Battery: Pro-Range 12.8V 12Ah (12000mAh) LiFePO4 Pack
    batt_v = 12.8
    batt_ah = 12.0
    batt_wh_nominal = batt_v * batt_ah  # 153.6 Wh
    dod = 0.80  # Safe continuous LiFePO4 depth-of-discharge
    batt_wh_usable = batt_wh_nominal * dod  # 122.88 Wh

    # Daily baseline (Level 0 standby + 15-min telemetry + weak-signal LTE retries)
    baseline_loads = [
        {"component": "ESP32-WROOM-32 (active 20s/15m + sleep)", "power_w": 0.056, "hours_per_day": 24.0, "wh_day": 1.34},
        {"component": "6m Waterproof Ultrasonic Probe (switched 5s/15m)", "power_w": 0.180, "hours_per_day": 0.133, "wh_day": 0.02},
        {"component": "HS-S09-LB Rain Sensor (switched 5s/15m)", "power_w": 0.090, "hours_per_day": 0.133, "wh_day": 0.01},
        {"component": "7Semi EC200U 4G Cat-1 Modem (+25% weak-signal margin)", "power_w": 0.066, "hours_per_day": 24.0, "wh_day": 1.59},
        {"component": "10A Solar Charge Controller (quiescent)", "power_w": 0.120, "hours_per_day": 24.0, "wh_day": 2.88},
    ]
    baseline_wh_day = round(sum(x["wh_day"] for x in baseline_loads), 2)  # 5.84 Wh/day

    # Active flood-day alert loads (Level 2 Warning 6h + Level 3 Close 4h + 2 barrier cycles)
    flood_alert_loads = [
        {"component": "P10 Outdoor Red LED Signboard (35% duty, 6h L2/L3)", "power_w": 4.00, "hours_per_day": 6.0, "wh_day": 24.00},
        {"component": "2x Promax 12V Red Strobe + Hooter (4h L3)", "power_w": 1.68, "hours_per_day": 4.0, "wh_day": 6.72},
        {"component": "2x 12V Linear Actuators (close + open cycles)", "power_w": 72.00, "hours_per_day": 0.0167, "wh_day": 1.20},
        {"component": "Relay Coil Hold (4-ch opto-isolated, 6h)", "power_w": 0.40, "hours_per_day": 6.0, "wh_day": 2.40},
    ]
    flood_extra_wh = round(sum(x["wh_day"] for x in flood_alert_loads), 2)  # 34.32 Wh
    worst_flood_day_wh = round(baseline_wh_day + flood_extra_wh, 2)  # 40.16 Wh/day

    # 5-day cloudy monsoon budget scenarios:
    # Scenario A (Realistic severe monsoon week: 4 standby days + 1 major 10h flood closure day)
    scenario_a_5day_wh = round(4 * baseline_wh_day + 1 * worst_flood_day_wh, 2)  # 63.52 Wh
    # Scenario B (Extreme stress test: 5 consecutive days with 3h/day active L2/L3 alerts every single day)
    stress_day_wh = round(baseline_wh_day + 0.5 * flood_extra_wh, 2)  # 23.00 Wh/day
    scenario_b_5day_wh = round(5 * stress_day_wh, 2)  # 115.00 Wh

    # Solar sizing: 20W 12V polycrystalline panel
    panel_w = 20.0
    monsoon_psh = 2.0  # Worst-week monsoon peak sun hours/day
    system_eff = 0.75  # PWM + temperature + wiring/dust derating
    solar_gen_monsoon_wh = round(panel_w * monsoon_psh * system_eff, 2)  # 30.00 Wh/day
    solar_gen_clear_wh = round(panel_w * 4.5 * system_eff, 2)  # 67.50 Wh/day

    # Annual OPEX & Maintenance
    annual_opex = [
        {"item": "M2M IoT SIM 1-year data plan renewal (Airtel/Jio)", "cost_inr": 600},
        {"item": "Quarterly preventive cleaning (ultrasonic probe, solar panel, barrier grease)", "cost_inr": 1200},
        {"item": "Consumables / seals / cable tie / desiccant replacement", "cost_inr": 400},
        {"item": "Amortized LiFePO4 battery replacement reserve (5-yr life)", "cost_inr": 620},
    ]
    total_opex_inr = sum(x["cost_inr"] for x in annual_opex)

    return {
        "battery": {
            "model": "Pro-Range 12.8V 12Ah (4S2P) LiFePO4 with BMS",
            "nominal_wh": batt_wh_nominal,
            "usable_wh_80pct_dod": round(batt_wh_usable, 2),
        },
        "solar_panel": {
            "model": "12V 20W Polycrystalline Solar Panel",
            "monsoon_psh_hours": monsoon_psh,
            "derating_factor": system_eff,
            "monsoon_daily_wh": solar_gen_monsoon_wh,
            "clear_daily_wh": solar_gen_clear_wh,
        },
        "daily_consumption": {
            "baseline_loads": baseline_loads,
            "baseline_wh_day": baseline_wh_day,
            "flood_alert_loads": flood_alert_loads,
            "worst_flood_day_wh": worst_flood_day_wh,
        },
        "five_cloudy_days_autonomy": {
            "scenario_a_4standby_1flood_wh": scenario_a_5day_wh,
            "scenario_a_margin_wh": round(batt_wh_usable - scenario_a_5day_wh, 2),
            "scenario_b_5day_heavy_alert_wh": scenario_b_5day_wh,
            "scenario_b_margin_wh": round(batt_wh_usable - scenario_b_5day_wh, 2),
            "autonomy_days_at_baseline": round(batt_wh_usable / baseline_wh_day, 1),
        },
        "annual_running_cost_inr": total_opex_inr,
        "annual_opex_breakdown": annual_opex,
    }


if __name__ == "__main__":
    out_dir = Path(__file__).resolve().parent.parent / "outputs"
    out_dir.mkdir(parents=True, exist_ok=True)
    summary = compute_power_and_cost()
    (out_dir / "power_budget.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
