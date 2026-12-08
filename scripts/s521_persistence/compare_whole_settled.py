"""Compare persistence results computed on whole windows vs the settled part (same revision, same runs). Observation only."""
import json, sys, collections
w = json.load(open(sys.argv[1])); s = json.load(open(sys.argv[2])); TOL = 1500.0
W = sorted(w["classified"], key=lambda r: r["freq_hz"]); S = sorted(s["classified"], key=lambda r: r["freq_hz"])
used = set(); pairs = []; only_w = []
for a in W:
    best = None
    for j, b in enumerate(S):
        if j in used: continue
        d = abs(b["freq_hz"] - a["freq_hz"])
        if d <= TOL and (best is None or d < best[0]): best = (d, j)
    if best: used.add(best[1]); pairs.append((a, S[best[1]]))
    else: only_w.append(a)
only_s = [b for j, b in enumerate(S) if j not in used]
trans = collections.Counter((a["class"], b["class"]) for a, b in pairs if a["class"] != b["class"])
same = sum(1 for a, b in pairs if a["class"] == b["class"])
snr = [b["max_snr_db"] - a["max_snr_db"] for a, b in pairs if a.get("max_snr_db") is not None and b.get("max_snr_db") is not None]
snr.sort()
def lc(r): return (r.get("load_control") or r.get("load_state") or "?")
out = {"whole_count": len(W), "settled_count": len(S), "matched": len(pairs), "only_whole": len(only_w), "only_settled": len(only_s),
       "same_class": same, "class_transitions_whole_to_settled": {"%s -> %s" % k: v for k, v in trans.most_common()},
       "snr_gain_db_median": snr[len(snr)//2] if snr else None, "snr_gain_db_p10_p90": [snr[len(snr)//10], snr[9*len(snr)//10]] if snr else None,
       "only_whole_classes": collections.Counter(a["class"] for a in only_w), "only_settled_classes": collections.Counter(b["class"] for b in only_s),
       "only_whole_freqs_mhz": [round(a["freq_hz"]/1e6, 4) for a in only_w if a["class"] != "SINGLE_RUN"],
       "persistent_lost": [round(a["freq_hz"]/1e6, 4) for a, b in pairs if a["class"] in ("SITE_LOCAL_PERSISTENT",) and b["class"] != a["class"]]}
json.dump(out, open("whole_vs_settled.json", "w"), indent=1, default=dict)
print(json.dumps(out, indent=1, default=dict))
print("load-control keys:", [k for k in S[0].keys() if "load" in k])
