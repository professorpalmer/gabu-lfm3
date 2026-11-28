#!/usr/bin/env bash
# Shards of one AppWorld test_normal arm on a lab box: server (same flags as the rig), Gabu layer, one AppWorld process
# per shard (one server slot each). Evaluation runs on the rig after all shards are merged.
# bash run_shards.sh <model file> <config name> <total shards> <shard,shard,...> [run tag]
# Output: /root/lab/out/<tag>/ (DONE when finished; outputs.tgz has the task folders)
set -u
L=/root/lab; MODEL=$1; NAME=$2; TOTAL=$3; SHARDS=$4; TAG=${5:-$NAME}; O=$L/out/$TAG; VP=$L/awvenv/bin/python
NP=$(echo "$SHARDS" | tr ',' '\n' | wc -l)
mkdir -p $O; rm -f $O/DONE
export PYTHONUTF8=1 GABU_API_KEY=none OPENAI_API_KEY=none MODEL_SERVER_URL=""
nvidia-smi --query-gpu=name,driver_version,memory.total,power.limit,clocks.max.sm,pci.link.gen.max,pci.link.width.max --format=csv > $O/gpu.csv
{ $L/engine/build/bin/llama-server --version 2>&1 | head -1; git -C $L/appworld rev-parse HEAD; nproc; free -g | sed -n 2p; echo "shards $SHARDS of $TOTAL"; echo "rules ${LAYER_RULES:-code_in_text_rescue}"; echo "server_extra ${SERVER_EXTRA:-}"; } > $O/env.txt
$L/engine/build/bin/llama-server -m $L/models/$MODEL --port 18092 -c $((65536 * NP)) -np $NP -ngl 99 -fit off -lm none \
  --temp 0.1 --top-k 50 --top-p 1.0 --min-p 0 --repeat-penalty 1.1 ${SERVER_EXTRA:-} > $O/server.log 2>&1 &
SP=$!
for i in $(seq 1 180); do sleep 1; curl -s http://127.0.0.1:18092/health | grep -q '"ok"' && break; done
python3 $L/bundle/gabu_layer.py --upstream http://127.0.0.1:18092 --port 18093 --log $O/rules.jsonl --rules ${LAYER_RULES:-code_in_text_rescue} > $O/layer.log 2>&1 &
LP=$!; sleep 2
echo "start $(date +%FT%T)" > $O/times.txt
cd $L/appworld
R=experiments/outputs/simplified_react_code_agent/gabu_local/$NAME/test_normal
rm -rf $R
PIDS=""
for s in $(echo "$SHARDS" | tr ',' ' '); do
  $VP -m appworld.cli run simplified_react_code_agent/gabu_local/$NAME/test_normal --no-with-evaluation \
    --num-processes $TOTAL --process-index $s > $O/run_$s.log 2>&1 &
  PIDS="$PIDS $!"
done
FAIL=0; for p in $PIDS; do wait $p || FAIL=$((FAIL + 1)); done
echo "run_end $(date +%FT%T) failed_shards $FAIL" >> $O/times.txt
kill $LP $SP 2>/dev/null; wait 2>/dev/null
tar czf $O/outputs.tgz $R
echo "end $(date +%FT%T)" >> $O/times.txt; touch $O/DONE
