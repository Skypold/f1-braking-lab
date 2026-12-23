# Braking Lab: how do two F1 drivers brake into the same corner?

[![live demo](https://img.shields.io/badge/live-demo-e10600?style=flat-square)](https://skypold.github.io/f1-braking-lab/dashboard/) ![MIT](https://img.shields.io/badge/licence-MIT-blue?style=flat-square) ![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white) [![FastF1](https://img.shields.io/badge/data-FastF1-ff8000?style=flat-square)](https://github.com/theOehrly/Fast-F1) ![No build](https://img.shields.io/badge/HTML-single%20file%2C%20no%20build-555?style=flat-square)

**[▶ Open the interactive dashboard](https://skypold.github.io/f1-braking-lab/dashboard/)** · one self-contained HTML file, nothing to install.

Compare **any two drivers of any 2026 qualifying session**, corner by corner: braking point, entry speed, minimum speed, braking time, deceleration and time through the braking zone. Built on the open-source [FastF1](https://github.com/theOehrly/Fast-F1) library, with a single-file HTML dashboard (no framework, no server).

> Learning project. Every number is tagged **[MEASURED]** (official timing feed through FastF1), **[DERIVED]** (computed from measured channels) or **[ESTIMATE]**. No value here is team data.

![Season result](figures/01_speed_vs_late_braking.png)

## Season result (2026, 23 Qualifying + 6 Sprint Qualifying)

Each driver in each braking zone is compared with the field median of that zone (4,203 driver × zone samples).

- **Minimum speed goes with a quicker braking zone far more than braking point does**: Spearman ρ = -0.62 for minimum speed, -0.24 for braking point.
- **Teammates brake within a few metres of each other.** The largest median gap is 5 m (Bearman vs Ocon), below the ±10 m precision of a single braking point. Only Norris vs Piastri shows a consistent direction (Piastri earlier in 38 of 48 zones where the gap exceeds the uncertainty, median 2.5 m, sign test p < 0.001), and that gap depends on the alignment method: 8 m with FastF1's raw distance, 1 to 2.5 m after GPS alignment. A lead, not a conclusion.
- Correlation, not causation: a faster car brakes later *and* carries more speed.

## What the dashboard shows

![Dashboard](figures/02_dashboard.png)

- Session picker (every 2026 Q and SQ), driver A / driver B, "teammate of A" shortcut.
- Full lap: speed, brake flag and time delta B − A against distance; braking zones shaded.
- Zoom on one braking zone: both braking points with their uncertainty band, minimum speeds.
- The whole grid in that zone: time through the zone, braking point relative to the fastest driver, minimum speed.
- Corner-by-corner table.

![Zone zoom](figures/03_zone_zoom.png)

## Method

1. **Data** [MEASURED]: for each session, the fastest lap of every driver; car data (speed, brake flag, throttle, gear, ~4 Hz) and position (X, Y).
2. **Distance alignment** [DERIVED]: FastF1's distance is integrated from speed and drifts by 20 to 40 m inside a lap, which creates fake "earlier / later braking". Each lap is put on the reference lap's trajectory using GPS position, and the GPS correction is averaged over 3 s to remove its few-metre noise (`src/align.py`). The lap clock is anchored on the timing line.
3. **Braking zones**: detected on the session's fastest lap (brake application with at least 25 km/h of speed lost; applications less than 60 m apart are merged), named after the nearest official corner.
4. **Per driver, per zone** (`src/braking.py`):
   - braking point = midpoint between the last "off" and the first "on" brake sample, ± half the gap between them [MEASURED];
   - minimum speed = lowest sample [MEASURED];
   - brake-on time [MEASURED]; mean deceleration while braking and peak deceleration over 0.5 s [DERIVED];
   - time from 200 m before the reference braking point to 120 m after its apex [DERIVED].

## Limits

- **The public brake channel is on/off, not a pressure.** It tells where braking starts, not how hard. Trail-braking and pressure modulation are invisible.
- **About 4 samples per second**: at 300 km/h two samples are about 20 m apart, so each braking point carries roughly ±10 m (more when a sample is missing; the dashboard shows the actual margin). A smaller gap is not a finding.
- The true minimum speed can be a few km/h below the lowest sample, mostly in slow corners.
- Peak deceleration above 6.5 g is treated as a feed glitch and dropped.
- Madrid and Bahrain have no corner numbers in FastF1: zones are named Z1, Z2...
- Fastest laps only: one lap per driver per session.
- Gaps of 2 to 3 m between drivers move with the distance-alignment method. Treat them as indications.

## Run it (Windows)

Requires Python with `numpy pandas fastf1 matplotlib` (`requirements.txt`).

```
extract_session.bat --list 2026                 # events of the season
extract_session.bat 2026 "Abu Dhabi" Q          # one session (FP1 FP2 FP3 SQ S Q R)
extract_session.bat --season 2026               # every Q and SQ already run (skips existing files)
build_dashboard.bat                             # embeds every session into dashboard/index.html
python src/season_analysis.py                   # season statistics + figure
```

The `.bat` files expect a Python environment in `..\PitWall Strategy\.venv`; otherwise run `python src\extract_session.py ...` directly. The FastF1 cache (`data/cache/`) is not versioned.

## Files

| Path | Role |
|---|---|
| `src/extract_session.py` | FastF1 extraction, one session or a whole season |
| `src/align.py` | GPS distance alignment |
| `src/braking.py` | braking-zone detection and per-driver metrics |
| `src/build_dashboard.py` | embeds sessions into the dashboard |
| `src/season_analysis.py` | season statistics and figure |
| `dashboard/index.html` | the dashboard (open in a browser) |
| `data/sessions/` | extracted sessions (JSON) |

## License

MIT. Data: Formula 1 timing feed through FastF1, for non-commercial analysis.

<!-- portfolio -->
## Other F1 projects

- [Pit Wall Strategy](https://github.com/Skypold/pit-wall-strategy) · race strategy simulator calibrated on the 2026 season
- [Race Engineer](https://github.com/Skypold/f1-race-engineer) · 2026 session replay, pit stops, strategy and analyst
- [Prediction from free practice](https://github.com/Skypold/f1-prediction-essais-libres) · qualifying and race prediction from FP1–FP3 (in French)
- [Twin Garage](https://github.com/Skypold/f1-twin-garage) · 3D garage for an F1 2026 digital twin
- [Ride Height vs Plank Wear](https://github.com/Skypold/f1-ride-height-plank) · ground effect, ride height and plank wear model
- [PU Thermal Efficiency](https://github.com/Skypold/f1-pu-thermal-efficiency) · what one point of ICE efficiency is worth
- [Le Muret](https://github.com/Skypold/le-muret-releases) · simracing telemetry and strategy app (formerly Pit Wall Télémétrie) for AC EVO, F1 25, Forza Horizon 6 and F1 Manager 2024

**Author:** Paul-Émile Ducatel, industrial engineer (EILCO), working towards race strategy and performance engineering in Formula 1.
