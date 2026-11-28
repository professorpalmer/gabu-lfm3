#!/usr/bin/env bash
# A1: wait for the Q1 thinking arm, stop Q1 by PID, serve LFM3-1.7B Q8_0 on 18092 with Liquid's agent sampling, smoke 1 task,
# run all 168 AppWorld test_normal tasks, evaluate, stop the server by PID.
set -u
export PYTHONUTF8=1 PYTHONIOENCODING=utf-8 GABU_API_KEY=none OPENAI_API_KEY=none
G=/c/Users/owner/Projects/tinnin; B=/c/Users/owner/Projects/build-tinnin/bin; AW=/c/Users/owner/Projects/gabu-bench/appworld-src
VP=/c/Users/owner/Projects/gabu-bench/appworld-venv/Scripts/python.exe; OUT=$G/docs/research/agent-20261028/data
MODEL=${1:-LFM3-1.7B-Q8_0.gguf}; NAME=${2:-lfm3-text-q8}
until [ -f $G/docs/research/quality-20261028/data/q1_QAD-Q4_0_medium/summary.json ]; do sleep 30; done
echo "== Q1 thinking arm done $(date +%H:%M); stopping Q1"
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { \$_.CommandLine -like '*q1_humaneval.py*' } | ForEach-Object { Get-CimInstance Win32_Process -Filter \"ParentProcessId=\$(\$_.ProcessId)\" | ForEach-Object { Stop-Process -Id \$_.ProcessId -Force }; Stop-Process -Id \$_.ProcessId -Force }; Start-Sleep 4; (Get-Process llama-server -ErrorAction SilentlyContinue | Measure-Object).Count"
cd "$B"
./llama-server.exe -m "$G/models/$MODEL" --port 18092 -c 65536 -np 1 -ngl 99 -fit off -lm none --temp 0.1 --top-k 50 --top-p 1.0 --min-p 0 --repeat-penalty 1.1 > "$OUT/a1_${NAME}.server.log" 2>&1 &
SP=$!; WP=$(cat /proc/$SP/winpid)
for i in $(seq 1 120); do sleep 1; curl -s http://127.0.0.1:18092/health | grep -q '"ok"' && break; done
echo "== server pid $WP up $(date +%H:%M)"
cd "$AW"
T=$($VP -c "from appworld import load_task_ids; print(load_task_ids('test_normal')[0])")
echo "== smoke task $T"
$VP -m appworld.cli run simplified_react_code_agent/gabu_local/$NAME/test_normal --task-id "$T" --no-with-evaluation 2>&1 | grep -v '^|\|^+\|^│\|^┌\|^└' | tail -5
if [ "${SMOKE_ONLY:-0}" = 1 ]; then powershell -NoProfile -Command "Stop-Process -Id $WP -Force"; exit 0; fi
echo "== full run start $(date +%H:%M)"
$VP -m appworld.cli run simplified_react_code_agent/gabu_local/$NAME/test_normal --no-with-evaluation 2>&1 | grep -v '^|\|^+\|^│\|^┌\|^└' | tail -4
$VP -m appworld.cli evaluate simplified_react_code_agent/gabu_local/$NAME/test_normal test_normal 2>&1 | grep -v '^|\|^+\|^│\|^┌\|^└' | tail -12
echo "== done $(date +%H:%M)"
powershell -NoProfile -Command "Stop-Process -Id $WP -Force -ErrorAction SilentlyContinue; Start-Sleep 3; (Get-Process llama-server -ErrorAction SilentlyContinue | Measure-Object).Count"
