"""
Embed every extracted session (data/sessions/*.json) into the dashboard.
Run: python src/build_dashboard.py   (or build_dashboard.bat)
Writes dashboard/index.html (complete page) and dashboard/artifact.html (body for claude.ai).
Traces are thinned to 10 m to keep the page light; braking metrics are untouched
(they were computed on the raw samples during extraction).
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def thin(ses, step=10.0):
    k = max(1, round(step / ses["step_m"]))
    ses = dict(ses)
    ses["distance"] = ses["distance"][::k]
    ses["step_m"] = ses["step_m"] * k
    ses["drivers"] = {c: {**{f: v for f, v in d.items() if f not in ("speed", "brake", "time", "throttle", "gear")},
                          "speed": [round(x) for x in d["speed"][::k]],
                          "brake": d["brake"][::k],
                          "time": [round(x, 2) for x in d["time"][::k]]} for c, d in ses["drivers"].items()}
    return ses


def build(data_dir=ROOT / "data" / "sessions"):
    files = sorted(Path(data_dir).glob("*.json"))
    sessions = [thin(json.loads(f.read_text(encoding="utf-8"))) for f in files]
    sessions.sort(key=lambda x: (x["year"], x.get("round", 0), x["session_code"] != "SQ"))   # SQ before Q
    html = (ROOT / "dashboard" / "template.html").read_text(encoding="utf-8")
    html = html.replace("/*SESSIONS*/[]", json.dumps(sessions, separators=(",", ":")))
    (ROOT / "dashboard" / "artifact.html").write_text(html, encoding="utf-8")
    head, rest = html.split("</style>", 1)
    page = ('<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n' + head + "</style>\n</head>\n<body>"
            + rest + "</body>\n</html>\n")
    (ROOT / "dashboard" / "index.html").write_text(page, encoding="utf-8")
    print(f"{len(sessions)} session(s) embedded, {len(page) / 1024:.0f} KB -> dashboard/index.html")


if __name__ == "__main__":
    build(sys.argv[1] if len(sys.argv) > 1 else ROOT / "data" / "sessions")
