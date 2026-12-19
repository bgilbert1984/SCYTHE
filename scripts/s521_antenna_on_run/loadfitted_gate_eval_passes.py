"""Frozen canary-1 visit gate and floor over a multi-pass load-fitted capture (capture_loadfit.py layout: passN/tNNN_dD.u8, capture_log.json with passes[].captures[]).
Same method as the single-pass loadfitted gate_eval.py used for hwy99_load_20261202: rf_canary_gate.visit_gate on the sequencer's candidates, canary pair +-256 kHz,
floor = median of the averaged 4096-point Hann power spectrum (dB, the file's own u8 scale). Run from the capture directory with the SCYTHE venv Python.
usage: python loadfitted_gate_eval_passes.py [SCYTHE_REPO_DIR]   -> writes gate_results.json (rows carry the pass number)
"""
import json
import sys

import numpy as np

repo = sys.argv[1] if len(sys.argv) > 1 else "/home/spectrcyde/SCYTHE"
sys.path.insert(0, repo)
import rf_canary_gate as g  # noqa: E402
import rf_spur_catalogue_sequencer as seq  # noqa: E402

W = seq.WINDOW_BYTES
N = 4096
WIN = np.hanning(N)


def floor_db(x):
    acc = np.zeros(N)
    k = 0
    for s in range(0, len(x) - N + 1, N * 4):
        acc += np.abs(np.fft.fft(x[s:s + N] * WIN)) ** 2
        k += 1
    return float(np.median(10 * np.log10(acc / k + 1e-9)))


rows = []
log = json.load(open("capture_log.json"))
for p in log["passes"]:
    for c in p["captures"]:
        raw = open(c["file"], "rb").read()
        wb = [raw[i * W:(i + 1) * W] for i in range(len(raw) // W)]
        dec = [seq._decode_iq(w) for w in wb]
        cs = seq.detect_candidates(dec)
        r = g.visit_gate(cs, wb, [-256000.0, 256000.0])
        ex = {}
        for side, s in (("neg", -1), ("pos", 1)):
            e = [x.excess_db for x in cs if abs(x.baseband_hz - s * 256000) < g.CANARY_MATCH_TOL_HZ]
            ex[side] = max(e) if e else None
        a = np.frombuffer(raw, dtype=np.uint8)
        rows.append(dict(file=c["file"], pass_number=p["pass"], tuning_index=c["tuning_index"], centre_hz=c["centre_hz"], gain_db=29.0, passed=r["passed"], reasons=r["reasons"],
                         neg=ex["neg"], pos=ex["pos"], std=float((a.astype(np.float32) - 127.5).std()), clip_pct=r["clipped_pct"], n_cands=len(cs),
                         floor_db=floor_db(np.asarray(dec[0]).ravel())))
json.dump(rows, open("gate_results.json", "w"), indent=1)
print("gate pass", sum(r["passed"] for r in rows), "/", len(rows))
for pn in sorted({r["pass_number"] for r in rows}):
    rr = [r for r in rows if r["pass_number"] == pn]
    print(" pass", pn, sum(r["passed"] for r in rr), "/", len(rr))
