#!/usr/bin/env bash
# A1b: raw census on the first 12 tasks, then all 168 tasks through the Gabu layer. Server and layer stopped by PID.
set -u
export PYTHONUTF8=1 PYTHONIOENCODING=utf-8 GABU_API_KEY=none OPENAI_API_KEY=none
G=/c/Users/owner/Projects/tinnin; B=/c/Users/owner/Projects/build-tinnin/bin; AW=/c/Users/owner/Projects/gabu-bench/appworld-src
VP=/c/Users/owner/Projects/gabu-bench/appworld-venv/Scripts/python.exe; OUT=$G/docs/research/agent-20261028/data
MODEL=${1:-LFM3-1.7B-Q8_0.gguf}; NAME=${2:-lfm3-text-q8}; NP=${NP:-1}
cd "$B"
./llama-server.exe -m "$G/models/$MODEL" --port 18092 -c $((65536 * NP)) -np $NP -ngl 99 -fit off -lm none --temp 0.1 --top-k 50 --top-p 1.0 --min-p 0 --repeat-penalty 1.1 > "$OUT/a1b_${NAME}.server.log" 2>&1 &
SP=$!; WP=$(cat /proc/$SP/winpid)
for i in $(seq 1 120); do sleep 1; curl -s http://127.0.0.1:18092/health | grep -q '"ok"' && break; done
echo "== server $WP up $(date +%H:%M)"
cd "$AW"
if [ "${SKIP_RAW:-0}" != 1 ]; then
  for T in $($VP -c "from appworld import load_task_ids; print(' '.join(load_task_ids('test_normal')[:12]))"); do
    $VP -m appworld.cli run simplified_react_code_agent/gabu_local/$NAME/test_normal --task-id "$T" --no-with-evaluation > /dev/null 2>&1
    echo "   raw $T done $(date +%H:%M)"
  done
fi
"$VP" "$G/tools/gabu_layer.py" --upstream http://127.0.0.1:18092 --port 18093 --log "$OUT/a1b_${NAME}-layer.rules.jsonl" > "$OUT/a1b_layer.stdout.log" 2>&1 &
LP=$!; LWP=$(cat /proc/$LP/winpid); sleep 2
echo "== layer $LWP up; full run start $(date +%H:%M)"
$VP -m appworld.cli run simplified_react_code_agent/gabu_local/${NAME}-layer/test_normal --no-with-evaluation --num-processes $NP 2>&1 | grep -v '^|\|^+\|^│\|^┌\|^└' | tail -4
$VP -m appworld.cli evaluate simplified_react_code_agent/gabu_local/${NAME}-layer/test_normal test_normal 2>&1 | grep -v '^|\|^+\|^│\|^┌\|^└' | tail -12
echo "== done $(date +%H:%M)"
powershell -NoProfile -Command "Stop-Process -Id $LWP,$WP -Force -ErrorAction SilentlyContinue; Start-Sleep 3; (Get-Process llama-server -ErrorAction SilentlyContinue | Measure-Object).Count"
