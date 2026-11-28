#!/usr/bin/env bash
# Rig queue after A1: Q2 (QAD-Q4_0, N=8, thinking off) seeds 1 and 2. One GPU job; server stopped by its Windows PID.
set -u
export PYTHONUTF8=1 PYTHONIOENCODING=utf-8
G=/c/Users/owner/Projects/tinnin; B=/c/Users/owner/Projects/build-tinnin/bin; O=$G/docs/research/quality-20261028/data
A1LOG=$G/docs/research/agent-20261028/data/a1b_lfm3-text-q8-layer.log
until grep -q "== done" $A1LOG 2>/dev/null; do sleep 60; done
sleep 20
echo "== A1 done, rig free $(date +%H:%M)"
cd "$B"
./llama-server.exe -m "$G/models/LFM3-1.7B-QAD-Q4_0.gguf" --port 18094 -c 65536 -np 8 -ngl 99 -fit off -lm none > "$O/q2_server.log" 2>&1 &
SP=$!; WP=$(cat /proc/$SP/winpid)
for i in $(seq 1 120); do sleep 1; curl -s http://127.0.0.1:18094/health | grep -q '"ok"' && break; done
echo "== server $WP up $(date +%H:%M)"
for SEED in 1 2; do
  python "$G/tools/q2_sample_select.py" --base http://127.0.0.1:18094 --n 8 --temp 0.8 --seed $SEED --arm off --max-tokens 4096 --out "$O/q2_qad4_off_s$SEED" > "$O/q2_qad4_off_s$SEED.log" 2>&1
  echo "== seed $SEED $(tail -1 $O/q2_qad4_off_s$SEED.log | cut -c1-200) $(date +%H:%M)"
done
powershell -NoProfile -Command "Stop-Process -Id $WP -Force -ErrorAction SilentlyContinue"
echo "== done $(date +%H:%M)"
