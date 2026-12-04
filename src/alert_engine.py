"""Flood Early-Warning Alert Engine for Highway Bridge Monitoring.

Implements:
  - Causal field-fault injection (fixed seed): debris spikes, 12h stuck sensor, 6h flood gap
  - Causal real-time signal conditioning & fault diagnostics (spike filter, stuck/silent watchdog)
  - Upstream-downstream routing fallback during bridge sensor outages
  - 3-level alert state machine (Watch / Warning / Close) with 2-hour clearance hysteresis
"""
from __future__ import annotations

from dataclasses import dataclass
import numpy as np
import pandas as pd


@dataclass(frozen=True)
class AlertThresholds:
    warning_level_m: float
    danger_level_m: float
    hfl_m: float
    deck_bottom_m: float
    routing_slope: float
    routing_intercept: float
    routing_lag_steps: int = 18  # 4.5 hours at 15-min intervals
    hysteresis_clear_steps: int = 8  # 2.0 hours at 15-min intervals


def calibrate_thresholds(df_cal: pd.DataFrame, warning_level_m: float, danger_level_m: float, hfl_m: float) -> AlertThresholds:
    """Calibrate upstream-to-downstream routing relation strictly on the calibration split."""
    lag = 18  # 4.5h travel lag between Haltwhistle and Bywell (33.2 km)
    up = df_cal["value_up_clean"].to_numpy()
    dn = df_cal["value_dn_clean"].to_numpy()
    x = np.roll(up, lag)[lag:]
    y = dn[lag:]
    mask = (~np.isnan(x)) & (~np.isnan(y))
    slope, intercept = np.polyfit(x[mask], y[mask], 1)
    return AlertThresholds(
        warning_level_m=float(warning_level_m),
        danger_level_m=float(danger_level_m),
        hfl_m=float(hfl_m),
        deck_bottom_m=float(hfl_m + 1.5),
        routing_slope=float(slope),
        routing_intercept=float(intercept),
        routing_lag_steps=lag,
        hysteresis_clear_steps=8,
    )


def find_danger_crossings(df: pd.DataFrame, danger_level_m: float, min_sep_steps: int = 96) -> list[int]:
    """Return indices where clean downstream stage crosses >= danger_level_m (>=24h separated)."""
    above = df["value_dn_clean"] >= danger_level_m
    entries = df.index[above & (~above.shift(1, fill_value=False))].tolist()
    events: list[int] = []
    for idx in entries:
        if not events or (idx - events[-1]) >= min_sep_steps:
            events.append(int(idx))
    return events


def inject_field_faults(df: pd.DataFrame, danger_level_m: float, seed: int = 42) -> tuple[pd.DataFrame, dict]:
    """Inject realistic field faults with a fixed random seed:
      - 25 single-reading debris spikes (+1.8 m to +3.6 m)
      - One 12-hour stuck-sensor period (48 consecutive identical readings)
      - One 6-hour missing-data gap (24 NaN readings) during a major flood crossing
    """
    rng = np.random.default_rng(seed)
    out = df.copy()
    s_obs = out["value_dn_clean"].copy()
    n = len(out)
    events = find_danger_crossings(out, danger_level_m)

    # 6-hour gap during the 2024-12-31 flood rising limb + crossing
    target_events = [e for e in events if str(out.loc[e, "dt"]).startswith("2024-12-31")]
    gap_center = target_events[0] if target_events else events[min(11, len(events) - 1)]
    gap_start = max(20, gap_center - 14)  # 3.5h before crossing through 2.5h after
    gap_end = gap_start + 24               # 6 hours (24 x 15-min)
    s_obs.iloc[gap_start:gap_end] = np.nan

    # 12-hour stuck sensor during active spring recession (~40.5% into record)
    stuck_start = int(n * 0.405)
    stuck_val = float(s_obs.iloc[stuck_start])
    stuck_end = stuck_start + 48           # 12 hours (48 x 15-min)
    s_obs.iloc[stuck_start:stuck_end] = stuck_val

    # 25 single-reading debris spikes across the 3-year record
    forbidden = set(range(gap_start - 4, gap_end + 4)) | set(range(stuck_start - 4, stuck_end + 4))
    spike_indices: list[int] = []
    while len(spike_indices) < 25:
        cand = int(rng.integers(12, n - 12))
        if cand in forbidden or any(abs(cand - s) <= 4 for s in spike_indices):
            continue
        spike_indices.append(cand)
        s_obs.iloc[cand] = float(s_obs.iloc[cand]) + float(rng.uniform(1.8, 3.6))

    spike_indices.sort()
    out["obs_dn"] = s_obs

    fault_meta = {
        "seed": seed,
        "n_spikes": len(spike_indices),
        "spike_indices": spike_indices,
        "stuck_start": stuck_start,
        "stuck_end": stuck_end,
        "stuck_value_m": stuck_val,
        "stuck_dt_start": str(out.loc[stuck_start, "dt"]),
        "stuck_dt_end": str(out.loc[stuck_end - 1, "dt"]),
        "gap_start": gap_start,
        "gap_end": gap_end,
        "gap_dt_start": str(out.loc[gap_start, "dt"]),
        "gap_dt_end": str(out.loc[gap_end - 1, "dt"]),
        "events": events,
    }
    return out, fault_meta


def run_alert_simulation(df: pd.DataFrame, thr: AlertThresholds) -> pd.DataFrame:
    """Run causal step-by-step flood alert simulation across the full 15-min record."""
    n = len(df)
    obs = df["obs_dn"].to_numpy(dtype=float)
    up = df["value_up_clean"].to_numpy(dtype=float)
    rain = df["rain_mm"].to_numpy(dtype=float)

    clean_dn = np.zeros(n, dtype=float)
    alerts = np.zeros(n, dtype=int)
    fault_status = []
    ror_1h_arr = np.zeros(n, dtype=float)

    curr_level = 0
    below_l3_cnt = 0
    below_l2_cnt = 0
    below_l1_cnt = 0

    last_valid_dn = float(obs[0]) if not np.isnan(obs[0]) else 1.0
    prev_h_eff = last_valid_dn
    prev_status = "OK"
    stuck_run = 0
    silent_run = 0

    for t in range(n):
        raw_val = obs[t]
        up_val = float(up[t]) if not np.isnan(up[t]) else (float(up[t - 1]) if t > 0 else 0.5)
        up_prev_1h = float(up[max(0, t - 4)]) if not np.isnan(up[max(0, t - 4)]) else up_val
        up_prev_3h = float(up[max(0, t - 12)]) if not np.isnan(up[max(0, t - 12)]) else up_val
        up_1h = up_val - up_prev_1h
        up_3h_abs = abs(up_val - up_prev_3h)

        # 6-hour rolling rainfall (hourly Open-Meteo values repeated at 15-min grid -> sample every 4 steps)
        rain_6h = float(np.nansum(rain[max(0, t - 20):t + 1:4]))

        # Upstream routing estimate (lagged 4.5h + responsive blend during rapid surge)
        up_lag = float(up[max(0, t - thr.routing_lag_steps)])
        if np.isnan(up_lag):
            up_lag = up_val
        est_lagged = thr.routing_slope * up_lag + thr.routing_intercept
        est_now = thr.routing_slope * up_val + thr.routing_intercept

        # 1. Fault detection & signal conditioning
        if np.isnan(raw_val):
            silent_run += 1
            stuck_run = 0
            status = "SILENT" if silent_run >= 2 else "GAP_MINOR"
            # Virtual bridge stage during outage: carry forward last valid, track upstream routing wave
            h_eff = max(last_valid_dn, 0.55 * est_lagged + 0.45 * est_now)
        else:
            silent_run = 0
            if t > 0 and not np.isnan(obs[t - 1]) and abs(raw_val - obs[t - 1]) < 0.0002:
                stuck_run += 1
            else:
                stuck_run = 0

            # True stuck fault: exact flatline for >=12 steps (3h) while upstream moves, or >=42 steps (10.5h) flat
            is_stuck = (stuck_run >= 12 and up_3h_abs > 0.015) or (stuck_run >= 42)
            # When recovering from outage/stuck, compare against virtual estimate rather than stale pre-gap value
            ref_val = prev_h_eff if prev_status in ("SILENT", "STUCK", "GAP_MINOR") else last_valid_dn
            jump = raw_val - ref_val

            if is_stuck:
                status = "STUCK"
                h_eff = max(last_valid_dn, 0.55 * est_lagged + 0.45 * est_now)
            elif abs(jump) > 0.75:
                # Single-reading debris spike filter: require 2-step confirmation for extreme 15-min jumps
                prev_raw = obs[t - 1] if t > 0 else np.nan
                if not np.isnan(prev_raw) and abs(prev_raw - ref_val) > 0.75 and abs(raw_val - prev_raw) < 0.50:
                    h_eff = raw_val
                    last_valid_dn = raw_val
                    status = "OK"
                else:
                    h_eff = ref_val
                    status = "SPIKE"
            else:
                h_eff = raw_val
                last_valid_dn = raw_val
                status = "OK"

        prev_h_eff = h_eff
        prev_status = status
        clean_dn[t] = h_eff
        fault_status.append(status)

        # 2. Rate of rise & kinematic projection
        ror_1h = h_eff - clean_dn[max(0, t - 4)]
        ror_1h_arr[t] = ror_1h
        h_proj_90m = h_eff + 1.50 * max(0.0, ror_1h)

        # 3. Three-level trigger rules (combining stage, rate-of-rise, upstream gauge, rainfall)
        l3_trig = (
            (h_eff >= thr.danger_level_m)
            or (h_eff >= thr.danger_level_m - 0.15 and ror_1h >= 0.05)
            or (h_eff >= 2.50 and ror_1h >= 0.18 and h_proj_90m >= thr.danger_level_m)
            or (h_eff >= 2.65 and up_val >= 1.85 and ror_1h >= 0.18 and up_1h >= 0.15)
            or (up_val >= 2.35 and h_eff >= 2.15 and ror_1h >= 0.05)
        )

        l2_trig = (
            (h_eff >= thr.warning_level_m)
            or (h_eff >= 1.95 and ror_1h >= 0.25)
            or (up_val >= 1.90 and rain_6h >= 6.0)
        )

        l1_trig = (
            (h_eff >= 1.85 and (ror_1h >= 0.15 or rain_6h >= 8.0))
            or (up_val >= 1.65 and up_1h >= 0.20)
            or (rain_6h >= 14.0 and h_eff >= 1.40)
        )

        desired = 3 if l3_trig else (2 if l2_trig else (1 if l1_trig else 0))

        # 4. Hysteresis state machine (raise immediately, clear only after 2h = 8 steps below lower band)
        l3_clear_band = thr.danger_level_m - 0.35
        l2_clear_band = thr.warning_level_m - 0.30
        l1_clear_band = 1.55

        if desired >= curr_level:
            curr_level = desired
            below_l3_cnt = below_l2_cnt = below_l1_cnt = 0
        else:
            if curr_level == 3:
                if h_eff < l3_clear_band and not l3_trig:
                    below_l3_cnt += 1
                    if below_l3_cnt >= thr.hysteresis_clear_steps:
                        curr_level = 2 if (l2_trig or h_eff >= l2_clear_band) else (1 if l1_trig else 0)
                        below_l3_cnt = 0
                else:
                    below_l3_cnt = 0
            elif curr_level == 2:
                if h_eff < l2_clear_band and not l2_trig:
                    below_l2_cnt += 1
                    if below_l2_cnt >= thr.hysteresis_clear_steps:
                        curr_level = 1 if (l1_trig or h_eff >= l1_clear_band) else 0
                        below_l2_cnt = 0
                else:
                    below_l2_cnt = 0
            elif curr_level == 1:
                if h_eff < l1_clear_band and not l1_trig:
                    below_l1_cnt += 1
                    if below_l1_cnt >= thr.hysteresis_clear_steps:
                        curr_level = 0
                        below_l1_cnt = 0
                else:
                    below_l1_cnt = 0

        alerts[t] = curr_level

    res = df.copy()
    res["clean_dn"] = clean_dn
    res["ror_1h"] = ror_1h_arr
    res["alert_level"] = alerts
    res["fault_status"] = fault_status
    return res
