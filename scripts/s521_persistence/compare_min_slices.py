"""Sensitivity of the settled persistence results to the minimum number of settled 20 ms slices (SETTLED_MIN_SLICES: 15 / 30 / 60).
Same 24 runs, same revision; lines matched one to one within 1.5 kHz against the 30-slice (default) results. Observation only."""
import json, sys, collections
files = {15: sys.argv[1], 30: sys.argv[2], 60: sys.argv[3]}
R = {n: json.load(open(f)) for n, f in files.items()}
TOL = 1500.0
def match(a_list, b_list):
    used = set(); pairs = []; only_a = []
    for a in sorted(a_list, key=lambda r: r["freq_hz"]):
        best = None
        for j, b in enumerate(b_list):
            if j in used: continue
            d = abs(b["freq_hz"] - a["freq_hz"])
            if d <= TOL and (best is None or d < best[0]): best = (d, j)
        if best: used.add(best[1]); pairs.append((a, b_list[best[1]]))
        else: only_a.append(a)
    only_b = [b for j, b in enumerate(b_list) if j not in used]
    return pairs, only_a, only_b
out = {"min_slices": {}}
base = R[30]["classified"]
for n in (15, 30, 60):
    r = R[n]
    visits_used = sum(x["visits_used"] for x in r["runs"].values()); excl = sum(x["visits_excluded"] for x in r["runs"].values())
    e = {"distinct_rf_fixed": r["distinct_rf_fixed_frequencies"], "class_counts": r["class_counts"], "visits_used": visits_used, "visits_excluded": excl}
    if n != 30:
        pairs, only_n, only_30 = match(r["classified"], base)
        trans = collections.Counter((a["class"], b["class"]) for a, b in pairs if a["class"] != b["class"])
        e.update({"matched_with_30": len(pairs), "only_in_this": len(only_n), "only_in_30": len(only_30),
                  "only_in_this_classes": collections.Counter(a["class"] for a in only_n), "only_in_30_classes": collections.Counter(b["class"] for b in only_30),
                  "same_class_as_30": sum(a["class"] == b["class"] for a, b in pairs),
                  "class_transitions_this_to_30": {"%s -> %s" % k: v for k, v in trans.most_common()}})
    out["min_slices"][str(n)] = e
json.dump(out, open("min_slices_sensitivity.json", "w"), indent=1, default=dict)
print(json.dumps(out, indent=1, default=dict))
