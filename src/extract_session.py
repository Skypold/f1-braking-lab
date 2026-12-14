r"""
Extract the fastest lap of EVERY driver in one F1 session with FastF1, and the braking
metrics of each driver in each braking zone. Any pair of drivers can then be compared
(in the dashboard or with compare.py) without downloading anything again.

Usage (Windows PowerShell, from the project folder):
    .\extract_session.bat --list 2026                      # list the events of a season
    .\extract_session.bat 2026 "Abu Dhabi" Q               # one session
    .\extract_session.bat                                  # latest 2026 event, qualifying
    .\extract_session.bat --season 2026                    # every Q and sprint Q of the season
Session codes: FP1 FP2 FP3 SQ (sprint quali) S (sprint) Q (quali) R (race)

Output: data/sessions/<year>_<event>_<session>.json

[MEASURED] speed, brake flag (0/1), throttle, gear, time  -> FastF1 car_data (~4 Hz)
[DERIVED]  distance along the reference trajectory from GPS position (align.py), braking distance, zone times
[DERIVED]  deceleration from the speed trace (no brake pressure in public data)
"""
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import fastf1

from braking import find_zones, analyse_zone
from align import reference_path, gps_distance, fuse

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "sessions"
CACHE = ROOT / "data" / "cache"
STEP_M = 5.0            # resampling step for the traces stored in the JSON


def slug(text):
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def latest_event(year):
    """Name of the most recent event of the season that has already started."""
    sched = fastf1.get_event_schedule(year, include_testing=False)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    past = sched[sched["Session1DateUtc"] < now]
    if past.empty:
        sys.exit(f"No {year} event has started yet.")
    return past.iloc[-1]["EventName"]


def raw_lap(lap):
    """Raw car data of one lap -> numpy arrays d, v, b, t, throttle, gear, plus GPS (t, x, y)."""
    car = lap.get_car_data().add_distance()
    d = car["Distance"].to_numpy(float)
    keep = np.r_[True, np.diff(d) > 0.05]          # distance must strictly increase
    car = car[keep]
    t0 = lap["LapStartTime"].total_seconds()
    pos = lap.get_pos_data()
    gps = (pos["SessionTime"].dt.total_seconds().to_numpy() - t0,
           pos["X"].to_numpy(float) / 10, pos["Y"].to_numpy(float) / 10)   # 1/10 m -> m
    return (car["Distance"].to_numpy(float),
            car["Speed"].to_numpy(float),
            car["Brake"].to_numpy().astype(int),
            car["SessionTime"].dt.total_seconds().to_numpy() - t0,
            car["Throttle"].to_numpy(float),
            car["nGear"].to_numpy(int)), gps


def team_color(session, team):
    try:
        from fastf1 import plotting
        return plotting.get_team_color(team, session=session)
    except Exception:
        return "#888888"


def out_path(year, event_name, sess_code):
    return OUT / f"{year}_{slug(event_name)}_{sess_code.lower()}.json"


def extract(year, event, sess_code):
    """Extract one session and write its JSON. Returns the path."""
    session = fastf1.get_session(year, event, sess_code)
    session.load(laps=True, telemetry=True, weather=False, messages=False)
    print(f"Loaded: {session.event['EventName']} {year} - {session.name}")

    # 1) fastest lap of every driver --------------------------------------------------
    laps, gpsdata = {}, {}
    for drv in session.drivers:
        try:
            lap = session.laps.pick_drivers(drv).pick_fastest()
        except Exception:
            lap = None
        if lap is None or getattr(lap, "empty", False) or str(lap["LapTime"]) == "NaT":
            continue
        try:
            data, gps = raw_lap(lap)
            laps[lap["Driver"]] = (lap, data)
            gpsdata[lap["Driver"]] = gps
        except Exception as exc:
            print(f"  skip {lap['Driver']}: {exc}")
    if not laps:
        raise RuntimeError("no usable lap in this session")

    # 2) reference = overall fastest lap; all laps are scaled to its length --------------
    ref_code = min(laps, key=lambda c: laps[c][0]["LapTime"])
    ref_len = laps[ref_code][1][0][-1]
    # every lap on the same distance axis, from GPS position (see align.py);
    # fallback if GPS is missing: integrated distance scaled to the reference length
    path = reference_path(gpsdata[ref_code][1], gpsdata[ref_code][2], ref_len)
    for code, (lap, (d, v, b, t, *rest)) in laps.items():
        try:
            tp, x, y = gpsdata[code]
            dg = fuse(t, d, gps_distance(t, tp, x, y, path, ref_len))
            if np.any(np.diff(dg) <= 0):
                raise ValueError("non-increasing GPS distance")
            laps[code] = (lap, (dg, v, b, t, *rest))
        except Exception as exc:
            print(f"  {code}: GPS alignment failed ({exc}), using scaled distance")
            laps[code] = (lap, (d * ref_len / d[-1], v, b, t, *rest))

    d, v, b, *_ = laps[ref_code][1]
    zones = find_zones(d, v, b)

    # name each zone after the nearest official corner (circuit info), if available
    try:
        corners = session.get_circuit_info().corners
        cd = corners["Distance"].to_numpy(float)
        for z in zones:
            c = corners.iloc[int(np.argmin(np.abs(cd - z["d_apex"])))]
            z["corner"] = f"T{int(c['Number'])}{c['Letter'] or ''}"
    except Exception as exc:
        print(f"  circuit info unavailable ({type(exc).__name__}: {exc}) -> zones named Z1, Z2...")
        corners = None
        for n, z in enumerate(zones, 1):
            z["corner"] = f"Z{n}"

    # 3) per-driver traces and metrics ----------------------------------------------------
    grid = np.arange(0, ref_len, STEP_M)
    drivers = {}
    for code, (lap, (d, v, b, t, thr, gear)) in sorted(laps.items(), key=lambda kv: kv[1][0]["LapTime"]):
        idx = np.clip(np.searchsorted(d, grid, side="right") - 1, 0, len(d) - 1)   # step for on/off data
        # lap clock anchored on the timing line: distance 0 at t = 0, lap length at t = lap time
        # (car-data samples stop a few tenths before/after the line, so without this the
        # time delta would be wrong at both ends of the lap)
        m = (d > 0) & (d < ref_len) & (t > 0) & (t < lap["LapTime"].total_seconds())
        clock = (np.r_[0.0, d[m], ref_len], np.r_[0.0, t[m], lap["LapTime"].total_seconds()])
        drivers[code] = {
            "team": lap["Team"],
            "color": team_color(session, lap["Team"]),
            "lap_time": round(lap["LapTime"].total_seconds(), 3),
            "compound": str(lap["Compound"]),
            "tyre_life": None if pd.isna(lap["TyreLife"]) else int(lap["TyreLife"]),
            "speed": np.round(np.interp(grid, d, v), 1).tolist(),
            "brake": b[idx].tolist(),
            "throttle": np.round(np.interp(grid, d, thr)).astype(int).tolist(),
            "gear": gear[idx].tolist(),
            "time": np.round(np.interp(grid, *clock), 3).tolist(),
            "zones": [analyse_zone(d, v, b, t, z, clock) for z in zones],
        }
        print(f"  {code}  {drivers[code]['lap_time']:.3f}s  {lap['Team']}")

    out = {
        "year": year,
        "round": int(session.event["RoundNumber"]),
        "event": session.event["EventName"],
        "session": session.name,
        "session_code": sess_code,
        "reference": ref_code,
        "lap_length_m": round(float(ref_len), 1),
        "step_m": STEP_M,
        "distance": np.round(grid, 1).tolist(),
        "zones": zones,
        "corners": [] if corners is None else [
            {"n": f"{int(r['Number'])}{r['Letter'] or ''}", "d": round(float(r["Distance"]), 1)}
            for _, r in corners.iterrows()],
        "drivers": drivers,
        "source": f"FastF1 {fastf1.__version__}, extracted {datetime.now():%Y-%m-%d}",
    }
    OUT.mkdir(parents=True, exist_ok=True)
    path = out_path(year, out["event"], sess_code)
    path.write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
    print(f"\n{len(drivers)} drivers, {len(zones)} braking zones -> {path}")
    return path


def season(year, force=False):
    """Every qualifying (Q) and sprint qualifying (SQ) of the season already run.
    Files that already exist are skipped (add --force to redo them)."""
    sched = fastf1.get_event_schedule(year, include_testing=False)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    done, skipped, failed = [], [], []
    for _, e in sched.iterrows():
        for k in range(1, 6):
            name, date = e.get(f"Session{k}"), e.get(f"Session{k}DateUtc")
            code = {"Qualifying": "Q", "Sprint Qualifying": "SQ", "Sprint Shootout": "SQ"}.get(name)
            if not code or pd.isna(date) or date > now:
                continue
            path = out_path(year, e["EventName"], code)
            if path.exists() and not force:
                skipped.append(path.name)
                continue
            print(f"\n=== Round {e['RoundNumber']} {e['EventName']} - {name} ===")
            try:
                extract(year, e["EventName"], code)
                done.append(path.name)
            except Exception as exc:                       # keep going if one session fails
                print(f"  FAILED: {type(exc).__name__}: {exc}")
                failed.append(f"{e['EventName']} {code}")
    print(f"\nSeason {year}: {len(done)} extracted, {len(skipped)} already there, {len(failed)} failed")
    for f in failed:
        print("  failed:", f)


def main(args):
    CACHE.mkdir(parents=True, exist_ok=True)
    fastf1.Cache.enable_cache(CACHE)

    if args[:1] == ["--list"]:
        year = int(args[1]) if len(args) > 1 else 2026
        sched = fastf1.get_event_schedule(year, include_testing=False)
        for _, e in sched.iterrows():
            print(f"{e['RoundNumber']:>2}  {e['EventDate']:%Y-%m-%d}  {e['EventName']}  ({e['EventFormat']})")
        return

    if args[:1] == ["--season"]:
        season(int(args[1]) if len(args) > 1 else 2026, force="--force" in args)
        return

    year = int(args[0]) if len(args) > 0 else 2026
    event = args[1] if len(args) > 1 else latest_event(year)
    sess_code = args[2] if len(args) > 2 else "Q"

    extract(year, event, sess_code)


if __name__ == "__main__":
    main(sys.argv[1:])
