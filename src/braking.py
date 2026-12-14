"""
Braking analysis on raw FastF1 car data (pure numpy, no FastF1 import).

Inputs for one lap, as numpy arrays on the raw car-data samples (~4 Hz):
    d  distance along the lap [m]   (normalised to the reference lap length)
    v  speed [km/h]                 [MEASURED]
    b  brake 0/1                    [MEASURED] - an on/off flag, NOT a pressure
    t  time since lap start [s]     [MEASURED]

What we can and cannot say:
    - braking point   = where the brake flag switches 0 -> 1. The true switch is somewhere
                        between two samples, so we take the midpoint and keep +/- half the gap
                        as uncertainty (typically +/- 8-12 m at 250-300 km/h).
    - minimum speed   = lowest sampled speed in the corner. With 4 Hz sampling the real
                        minimum can be slightly lower (a few km/h at most in slow corners).
    - deceleration    = [DERIVED] speed lost per second while the brake flag is on (mean over the
                        brake-on phase, and peak between two samples). FastF1 gives no brake
                        pressure, so "how hard" is only inferred from the speed trace.
"""
import numpy as np

MIN_DROP_KMH = 25      # a braking zone must lose at least this much speed (filters lifts / dabs)
MERGE_GAP_M = 60       # two brake applications closer than this are one zone (e.g. chicanes)
WIN_BEFORE_M = 200     # search window around the reference zone, before the ref braking point
WIN_AFTER_M = 120      # ... and after the ref minimum-speed point
PEAK_MAX_G = 6.5       # above this, a "peak" deceleration is a data glitch, not physics


def find_zones(d, v, b):
    """Braking zones on the reference lap: list of dicts {d_brake, d_apex, v_min}."""
    zones = []
    on = np.where((b[1:] == 1) & (b[:-1] == 0))[0] + 1          # indices where brake goes 0 -> 1
    for i in on:
        # end of this brake application
        off = i
        while off < len(b) - 1 and b[off] == 1:
            off += 1
        # minimum speed: from the braking point to 150 m after the release
        j_end = np.searchsorted(d, d[off] + 150)
        seg = slice(i, max(j_end, i + 1))
        k = i + int(np.argmin(v[seg]))
        drop = v[i - 1] - v[k]
        if drop < MIN_DROP_KMH:
            continue
        z = {"d_brake": float((d[i - 1] + d[i]) / 2), "d_apex": float(d[k]), "v_min": float(v[k])}
        # merge with the previous zone if the car barely released the brake in between
        if zones and z["d_brake"] - zones[-1]["d_apex"] < MERGE_GAP_M:
            if z["v_min"] < zones[-1]["v_min"]:
                zones[-1]["d_apex"], zones[-1]["v_min"] = z["d_apex"], z["v_min"]
            continue
        zones.append(z)
    return zones


def time_at(d, t, x):
    """Lap time at distance x (linear interpolation)."""
    return float(np.interp(x, d, t))


def analyse_zone(d, v, b, t, zone, clock=None):
    """Metrics of one driver in one reference zone, or None if not found (e.g. bad data).
    clock = (distance, time) arrays used for zone times, anchored on the timing line."""
    lo, hi = zone["d_brake"] - WIN_BEFORE_M, zone["d_apex"] + WIN_AFTER_M
    w = np.where((d >= lo) & (d <= hi))[0]
    if len(w) < 4:
        return None
    i0, i1 = w[0], w[-1]
    # first 0 -> 1 brake transition in the window followed by a real speed drop
    i_on = None
    for i in range(max(i0, 1), i1 + 1):
        if b[i] == 1 and b[i - 1] == 0 and v[i - 1] - v[i:i1 + 1].min() >= MIN_DROP_KMH * 0.6:
            i_on = i
            break
    if i_on is None:
        return None
    k = i_on + int(np.argmin(v[i_on:i1 + 1]))                     # minimum speed sample
    d_brake = (d[i_on - 1] + d[i_on]) / 2
    unc = (d[i_on] - d[i_on - 1]) / 2
    v_entry, v_min = v[i_on - 1], v[k]
    dist = max(d[k] - d_brake, 1.0)
    # brake-on phase: from the first "on" sample to the last "on" sample before release
    i_off = i_on
    while i_off + 1 <= i1 and b[i_off + 1] == 1:
        i_off += 1
    a, z = (i_on, i_off) if i_off > i_on else (i_on - 1, min(i_on + 1, len(v) - 1))
    decel_g = (v[a] - v[z]) / 3.6 / max(t[z] - t[a], 1e-3) / 9.81
    # peak over a window of at least 0.5 s: shorter spans are too noisy (speed in whole km/h,
    # irregular sample times). Values above PEAK_MAX_G are feed glitches -> reported as None.
    steps = []
    for j in range(i_on - 1, i_off + 1):
        k2 = j + 1
        while k2 < len(t) - 1 and t[k2] - t[j] < 0.5:
            k2 += 1
        if k2 < len(v) and t[k2] > t[j]:
            steps.append((v[j] - v[k2]) / 3.6 / (t[k2] - t[j]) / 9.81)
    peak_g = max(steps) if steps else decel_g
    if peak_g > PEAK_MAX_G:
        peak_g = None
    return {
        "d_brake": round(float(d_brake), 1),       # [MEASURED, +/- unc]
        "unc_m": round(float(unc), 1),
        "v_entry": round(float(v_entry), 1),       # [MEASURED] last sample before braking
        "v_min": round(float(v_min), 1),           # [MEASURED] lowest sample
        "d_min": round(float(d[k]), 1),
        "brake_dist": round(float(dist), 1),       # [DERIVED]
        "brake_time": round(float(t[i_off] - t[i_on - 1]), 2),  # [MEASURED] brake flag on [s]
        "decel_g": round(float(decel_g), 2),       # [DERIVED] mean decel while braking
        "peak_g": None if peak_g is None else round(float(peak_g), 2),         # [DERIVED] peak decel over ~0.5 s
        "zone_time": round(time_at(*(clock or (d, t)), hi) - time_at(*(clock or (d, t)), lo), 3),  # [DERIVED] time lo -> hi
    }
