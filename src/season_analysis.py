"""
Season-wide analysis of every extracted session (data/sessions/*.json).

1) For each braking zone, every driver is compared with the field median of that zone:
   braking point (m, + = later), minimum speed (km/h), time through the zone (s).
   -> does braking later or carrying more minimum speed go with a quicker zone?
2) Teammates: in how many zones does one brake later / earlier than the other,
   beyond the sampling uncertainty? Two-sided sign test.

Run: python src/season_analysis.py      (writes figures/01_speed_vs_late_braking.png)
"""
import json
import statistics as st
import sys
from collections import defaultdict
from math import comb
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent.parent
MIN_DRIVERS = 12          # a zone is used only if at least 12 drivers have a detected braking


def load(data_dir):
    return [json.loads(f.read_text(encoding="utf-8")) for f in sorted(Path(data_dir).glob("*.json"))]


def field_relative(sessions):
    """Rows (driver, d_brake - median, v_min - median, zone_time - median)."""
    rows = []
    for s in sessions:
        for i in range(len(s["zones"])):
            ok = {c: d["zones"][i] for c, d in s["drivers"].items() if d["zones"][i]}
            if len(ok) < MIN_DRIVERS:
                continue
            mb = st.median(r["d_brake"] for r in ok.values())
            mv = st.median(r["v_min"] for r in ok.values())
            mt = st.median(r["zone_time"] for r in ok.values())
            rows += [(c, r["d_brake"] - mb, r["v_min"] - mv, r["zone_time"] - mt) for c, r in ok.items()]
    return rows


def sign_test(k, n):
    """Two-sided p-value: probability of a split at least this uneven if it were 50/50."""
    m = min(k, n - k)
    return min(1.0, 2 * sum(comb(n, i) for i in range(m + 1)) / 2 ** n) if n else 1.0


def teammates(sessions):
    pairs = defaultdict(lambda: {"later": 0, "earlier": 0, "n": 0, "gaps": []})
    for s in sessions:
        teams = defaultdict(list)
        for c, d in s["drivers"].items():
            teams[d["team"]].append(c)
        for cs in teams.values():
            if len(cs) != 2:
                continue
            a, b = sorted(cs)
            for za, zb in zip(s["drivers"][a]["zones"], s["drivers"][b]["zones"]):
                if not (za and zb):
                    continue
                gap = zb["d_brake"] - za["d_brake"]
                unc = (za["unc_m"] ** 2 + zb["unc_m"] ** 2) ** 0.5
                p = pairs[(a, b)]
                p["n"] += 1
                p["gaps"].append(gap)
                p["later"] += gap > unc
                p["earlier"] += gap < -unc
    return pairs


def spearman(x, y):
    rank = lambda a: np.asarray(a).argsort().argsort()
    return float(np.corrcoef(rank(x), rank(y))[0, 1])


def figure(rows, n_q, n_sq, path):
    X = np.array([r[1] for r in rows]); V = np.array([r[2] for r in rows]); Y = np.array([r[3] for r in rows])
    rb, rv = spearman(X, Y), spearman(V, Y)
    bg, ink, ink2, line = "#0a0b0f", "#f3f4f6", "#a2a8b5", "#262a36"
    fig, axs = plt.subplots(1, 2, figsize=(12, 6.75), dpi=150, sharey=True)
    fig.patch.set_facecolor(bg)
    for ax, x, lo, hi, col, label, r in [
            (axs[0], X, -40, 40, "#16aec4", "Braking point vs field median [m]   (+ = later)", rb),
            (axs[1], V, -12, 12, "#ec7028", "Minimum speed vs field median [km/h]", rv)]:
        ax.set_facecolor(bg)
        m = (x >= lo) & (x <= hi) & (np.abs(Y) < 1.0)
        ax.scatter(x[m], Y[m], s=5, color="#4a5060", alpha=.45, lw=0, zorder=2)
        edges = np.linspace(lo, hi, 13)
        mid = (edges[1:] + edges[:-1]) / 2
        med = [np.median(Y[(x >= a) & (x < b)]) if ((x >= a) & (x < b)).sum() > 20 else np.nan
               for a, b in zip(edges[:-1], edges[1:])]
        ax.plot(mid, med, color=col, lw=2.5, marker="o", ms=6, mec=bg, mew=1.5, zorder=3)
        ax.axhline(0, color=ink2, lw=.8); ax.axvline(0, color=ink2, lw=.8)
        ax.set_xlabel(label, color=ink2); ax.tick_params(colors=ink2, length=0)
        for sp in ax.spines.values():
            sp.set_visible(False)
        ax.grid(True, color=line, lw=.7, zorder=0)
        ax.text(0.03, 0.95, f"Spearman ρ = {r:.2f}", transform=ax.transAxes, color=ink,
                fontsize=12, fontweight="bold", va="top")
    axs[0].set_ylabel("Time through braking zone vs field [s]   (− = quicker)", color=ink2)
    axs[0].set_ylim(-0.6, 0.8)
    fig.text(0.06, 0.94, "Carrying speed through the corner beats braking late", color=ink, fontsize=18, fontweight="bold")
    fig.text(0.06, 0.895, f"Every driver × braking zone of the 2026 season · {n_q} Qualifying + {n_sq} Sprint Qualifying · "
             f"{len(rows)} samples · line = median per bin", color=ink2, fontsize=10.5)
    fig.text(0.06, 0.02, "Data: FastF1 (official timing feed). Laps aligned on GPS position. Brake channel is on/off "
             "(no pressure), ~4 Hz. Correlation, not causation: faster cars do both. · Paul-Émile Ducatel",
             color=ink2, fontsize=8.5)
    plt.subplots_adjust(left=0.08, right=0.98, top=0.85, bottom=0.15, wspace=0.08)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(path, facecolor=bg)
    return rb, rv


def main(data_dir=ROOT / "data" / "sessions", out=ROOT / "figures" / "01_speed_vs_late_braking.png"):
    sessions = load(data_dir)
    n_q = sum(s["session_code"] == "Q" for s in sessions)
    n_sq = sum(s["session_code"] == "SQ" for s in sessions)
    rows = field_relative(sessions)
    rb, rv = figure(rows, n_q, n_sq, out)
    print(f"{len(sessions)} sessions ({n_q} Q, {n_sq} SQ), {len(rows)} driver x zone samples")
    print(f"Spearman, zone time vs braking point: {rb:+.3f}   vs minimum speed: {rv:+.3f}")
    print("\nTeammates: B brakes later / earlier than A (beyond uncertainty), sign test")
    for (a, b), p in sorted(teammates(sessions).items(), key=lambda kv: sign_test(kv[1]["later"], kv[1]["later"] + kv[1]["earlier"])):
        print(f"  {a}-{b}: {b} later {p['later']:3d} / earlier {p['earlier']:3d} of {p['n']:3d} zones, "
              f"median {st.median(p['gaps']):+5.1f} m, p = {sign_test(p['later'], p['later'] + p['earlier']):.3f}")
    print("\nDrivers vs field median: braking point [m], minimum speed [km/h], zone time [s]")
    by = defaultdict(list)
    for r in rows:
        by[r[0]].append(r[1:])
    for c, v in sorted(by.items(), key=lambda kv: -st.median(x[0] for x in kv[1])):
        print(f"  {c}  {st.median(x[0] for x in v):+5.1f}  {st.median(x[1] for x in v):+5.1f}  "
              f"{st.median(x[2] for x in v):+.3f}   ({len(v)} zones)")


if __name__ == "__main__":
    main(*sys.argv[1:])
