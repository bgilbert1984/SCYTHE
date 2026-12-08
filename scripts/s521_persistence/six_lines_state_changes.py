"""For lines whose class differs between a whole-window and a settled results file, list the other-site runs whose presence state
(QUIET / INTERMEDIATE / DETECTING) differs. Observation only. usage: six_lines_state_changes.py WHOLE.json SETTLED.json OUT.json"""
import json, sys
w = json.load(open(sys.argv[1])); s = json.load(open(sys.argv[2])); TOL = 1500.0
sites = {sid: r["site_key"] for sid, r in s["runs"].items()}
rows = []
for a in w["classified"]:
    b = min(s["classified"], key=lambda r: abs(r["freq_hz"] - a["freq_hz"]))
    if abs(b["freq_hz"] - a["freq_hz"]) > TOL or a["class"] == b["class"] or a["class"] != "SITE_LOCAL_PERSISTENT": continue
    for sid in b["per_run"]:
        pa, pb = a["per_run"][sid], b["per_run"][sid]
        if pa["state"] != pb["state"]:
            rows.append({"freq_mhz": round(a["freq_hz"] / 1e6, 4), "whole_class": a["class"], "settled_class": b["class"], "run": sid, "site": sites[sid],
                         "whole": {k: pa[k] for k in ("state", "covering_visits", "detecting_visits", "persistence")},
                         "settled": {k: pb[k] for k in ("state", "covering_visits", "detecting_visits", "persistence")}})
json.dump(rows, open(sys.argv[3], "w"), indent=1)
print(len(rows), "state changes;", sorted({r["freq_mhz"] for r in rows}))
