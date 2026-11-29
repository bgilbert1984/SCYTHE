"""Measure one absolute frequency in every capture of a canary-style capture set that can observe it.

For a set directory holding capture_log.json and the .u8 files, and an absolute frequency, it reports for each capture whose
centre puts the frequency inside the eligible part of the pass-band (outside the DC guard, the canary lines and the edges, the
same mask the persistence pass uses): the offset from the centre, the peak level over the local floor within +/-3 kHz of the
expected bin, and the frequency of that peak. A line that stays at the same absolute frequency while the centre moves by
hundreds of kHz is not a receiver spur fixed relative to the centre.

usage: measure_line_in_capture_set.py SET_DIR FREQ_HZ [--json OUT]
"""
import argparse
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import persistence_pass as pp  # noqa: E402

SEARCH_BINS = 6                  # +/-3 kHz of 500 Hz bins


def measure(set_dir, freq_hz):
    with open(os.path.join(set_dir, "capture_log.json")) as fh:
        captures = json.load(fh)["captures"]
    out = []
    for c in captures:
        off = freq_hz - c["centre_hz"]
        if not bool(pp.eligible_offsets(off)) or abs(abs(off) - pp.CANARY_HZ) <= 2 * pp.CANARY_GUARD_HZ or abs(off) >= pp.EDGE_HZ - 5_000.0:
            continue
        with open(os.path.join(set_dir, c["file"]), "rb") as fh:
            raw = fh.read(pp.EXPECTED_BYTES)
        pp.validate_window(raw, None)
        db = pp.psd_db(raw)
        floor = pp.running_median(db, pp.FLOOR_HALF)
        k0 = int(round(off / pp.BIN_HZ)) + pp.NFFT // 2
        ks = np.arange(k0 - SEARCH_BINS, k0 + SEARCH_BINS + 1)
        kp = int(ks[np.argmax((db - floor)[ks])])
        out.append({"file": c["file"], "tuning_index": c["tuning_index"], "centre_hz": c["centre_hz"], "offset_hz": off,
                    "peak_snr_db": float((db - floor)[kp]), "peak_freq_hz": c["centre_hz"] + (kp - pp.NFFT // 2) * pp.BIN_HZ})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("set_dir")
    ap.add_argument("freq_hz", type=float)
    ap.add_argument("--json")
    a = ap.parse_args()
    rows = measure(a.set_dir, a.freq_hz)
    for r in rows:
        print(f"{r['file']:18s} centre {r['centre_hz']/1e6:.4f} offset {r['offset_hz']/1e3:8.1f} kHz  peak SNR {r['peak_snr_db']:5.1f} dB  peak at {r['peak_freq_hz']/1e6:.4f} MHz")
    if rows:
        snr = np.array([r["peak_snr_db"] for r in rows])
        pk = np.array([r["peak_freq_hz"] for r in rows])
        print(f"n {len(rows)} | SNR min/median/max {snr.min():.1f}/{np.median(snr):.1f}/{snr.max():.1f} dB | peak frequency spread {(pk.max() - pk.min())/1e3:.1f} kHz "
              f"(bin {pp.BIN_HZ/1e3:.1f} kHz) | centres {min(r['centre_hz'] for r in rows)/1e6:.2f}-{max(r['centre_hz'] for r in rows)/1e6:.2f} MHz")
    else:
        print("no capture in this set can observe that frequency")
    if a.json:
        with open(a.json, "w") as fh:
            json.dump(rows, fh, indent=1)


if __name__ == "__main__":
    main()
