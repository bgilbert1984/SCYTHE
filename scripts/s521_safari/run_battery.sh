#!/bin/sh
# Two passes on fresh working directories, network disabled. Usage: run_battery.sh REPO WORKROOT FIXTURE OUTDIR [MODE]
# Pass 1 finds GET routes that change persisted state; pass 2 runs the attack battery without them.
set -e
REPO=$1; WORK=$2; FIX=$3; OUT=$4; MODE=${5:-safari}
PY=${PYTHON:-python3}
HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$OUT"; rm -rf "$WORK/probe" "$WORK/attack"
unshare -rn env PYTHONDONTWRITEBYTECODE=1 $PY "$HERE/battery.py" --repo "$REPO" --work "$WORK/probe" --mode "$MODE" --fixture "$FIX" --probe-only --out "$OUT/probe_$MODE.json" > "$OUT/probe_$MODE.log" 2>&1
unshare -rn env PYTHONDONTWRITEBYTECODE=1 $PY "$HERE/battery.py" --repo "$REPO" --work "$WORK/attack" --mode "$MODE" --fixture "$FIX" --exclude "$OUT/probe_$MODE.json" --out "$OUT/report_$MODE.json" > "$OUT/attack_$MODE.log" 2>&1
echo finished
