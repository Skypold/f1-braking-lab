"""
Put every lap on the same distance axis using the car's GPS position (pure numpy).

Why: FastF1's distance is integrated from speed over time. Two laps of the same length can
still drift by 20-40 m against each other inside the lap, which would show up as a fake
"earlier / later braking". Instead, each position sample is projected onto the reference
lap's trajectory, and the distance is read from there: same place on track = same distance.

[MEASURED] X, Y position (FastF1 pos_data, ~4 Hz, 1/10 m units)
[DERIVED]  distance along the reference trajectory (racing lines differ by a few metres
           laterally, which has almost no effect on the distance read along the track)
"""
import numpy as np


def _smooth(a, n=3):
    k = np.ones(n) / n
    return np.convolve(np.pad(a, n // 2, mode="edge"), k, mode="valid")


def reference_path(x, y, lap_length, step=1.0):
    """Reference trajectory resampled every `step` metres, scaled to `lap_length`."""
    x, y = _smooth(np.asarray(x, float)), _smooth(np.asarray(y, float))
    s = np.r_[0, np.cumsum(np.hypot(np.diff(x), np.diff(y)))]
    keep = np.r_[True, np.diff(s) > 1e-6]
    x, y, s = x[keep], y[keep], s[keep]
    s = s * lap_length / s[-1]
    grid = np.arange(0, lap_length, step)
    return np.interp(grid, s, x), np.interp(grid, s, y), grid


def gps_distance(t_car, t_pos, x, y, path, lap_length):
    """Distance of each car-data sample (times t_car) along the reference path."""
    px, py, pd = path
    x, y = np.asarray(x, float), np.asarray(y, float)
    d = np.empty(len(x))
    for i in range(0, len(x), 400):                       # chunks keep memory small
        dx = x[i:i + 400, None] - px[None, :]
        dy = y[i:i + 400, None] - py[None, :]
        d[i:i + 400] = pd[np.argmin(dx * dx + dy * dy, axis=1)]
    # around the start/finish line the projection can jump by one lap length
    frac = (t_pos - t_pos[0]) / max(t_pos[-1] - t_pos[0], 1e-6)
    d[(frac < 0.2) & (d > 0.8 * lap_length)] -= lap_length
    d[(frac > 0.8) & (d < 0.2 * lap_length)] += lap_length
    d = np.maximum.accumulate(d)                          # a car never goes backwards
    d = d + np.arange(len(d)) * 1e-6                      # strictly increasing for interp
    return np.interp(t_car, t_pos, d)


def fuse(t, d_int, d_gps, window_s=3.0):
    """Best of both: FastF1's integrated distance is smooth but drifts; GPS distance does not
    drift but is noisy by a few metres (which would make the time delta jitter).
    Keep the integrated distance and correct it by the slowly varying GPS offset
    (moving average of d_gps - d_int over `window_s` seconds)."""
    off = d_gps - d_int
    out = np.empty_like(off)
    for i in range(len(t)):
        m = np.abs(t - t[i]) <= window_s / 2
        out[i] = off[m].mean()
    d = d_int + out
    d = np.maximum.accumulate(d)
    return d + np.arange(len(d)) * 1e-6
