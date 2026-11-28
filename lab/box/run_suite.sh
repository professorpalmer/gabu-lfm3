#!/usr/bin/env bash
# Bonsai long-exact-work suite (37 runs per arm), paired request by request: arm A = raw server, arm B = a layer in
# front of the same server. bash run_suite.sh <model file> <tag> <bonsai|gabu> [profile json]
# The profile json (optional) replaces keys of the suite's per-request sampling profile (default: the frozen profile,
# the one Bonsai's record used). Output: /root/lab/out/<tag>/ (DONE when finished).
set -u
L=/root/lab; MODEL=$1; TAG=$2; LAYER=$3; PROFILE=${4:-}; PLAN=${5:-}; O=$L/out/$TAG
mkdir -p $O; rm -f $O/DONE
nvidia-smi --query-gpu=name,driver_version --format=csv > $O/gpu.csv
{ $L/engine/build/bin/llama-server --version 2>&1 | head -1; git -C $L/bonsai rev-parse HEAD; echo "layer $LAYER"; echo "profile $PROFILE"; echo "plan ${PLAN:-default S1}"; } > $O/env.txt
$L/engine/build/bin/llama-server -m $L/models/$MODEL --port 18092 -c 131072 -np 2 -ngl 99 -fit off -lm none \
  --temp 0.1 --top-k 50 --top-p 1.0 --min-p 0 --repeat-penalty 1.1 ${SERVER_EXTRA:-} > $O/server.log 2>&1 &
SP=$!
for i in $(seq 1 180); do sleep 1; curl -s http://127.0.0.1:18092/health | grep -q '"ok"' && break; done
if [ "$LAYER" = bonsai ]; then
  python3 $L/bonsai/layer/bonsai_layer.py --upstream http://127.0.0.1:18092 --port 8081 > $O/layer.log 2>&1 &
else
  python3 $L/bundle/gabu_layer.py --upstream http://127.0.0.1:18092 --port 8081 --log $O/rules.jsonl > $O/layer.log 2>&1 &
fi
LP=$!; sleep 3
echo "start $(date +%FT%T)" > $O/times.txt
cd $L/bonsai
SUITE_PROFILE="$PROFILE" python3 - --base http://127.0.0.1:18092 --base-b http://127.0.0.1:8081 --label-a raw \
  --label-b $LAYER-layer --model lfm3 --out $O/suite ${PLAN:+--plan $PLAN} > $O/suite.log 2>&1 <<'PY'
import json, os, sys
sys.path.insert(0, "suite")
import run_suite
if os.environ.get("SUITE_PROFILE"):
    run_suite.PROFILE.update(json.loads(os.environ["SUITE_PROFILE"]))
sys.argv = ["run_suite.py"] + sys.argv[1:]
run_suite.main()
PY
echo "end $(date +%FT%T) rc $?" >> $O/times.txt
kill $LP $SP 2>/dev/null; wait 2>/dev/null
touch $O/DONE
