#!/usr/bin/env bash
# One AppWorld test_normal arm on a lab box: server (same flags as the rig), Gabu layer, all tasks, evaluate.
# bash run_arm.sh <model file> <config name> [slots]   Output: /root/lab/out/<config name>/ (DONE when finished)
set -u
L=/root/lab; MODEL=$1; NAME=$2; NP=${3:-4}; O=$L/out/$NAME; VP=$L/awvenv/bin/python
mkdir -p $O; rm -f $O/DONE
export PYTHONUTF8=1 GABU_API_KEY=none OPENAI_API_KEY=none
nvidia-smi --query-gpu=name,driver_version,memory.total,power.limit,clocks.max.sm,pci.link.gen.max,pci.link.width.max --format=csv > $O/gpu.csv
{ $L/engine/build/bin/llama-server --version 2>&1 | head -1; git -C $L/appworld rev-parse HEAD; nproc; free -g | sed -n 2p; } > $O/env.txt
$L/engine/build/bin/llama-server -m $L/models/$MODEL --port 18092 -c $((65536 * NP)) -np $NP -ngl 99 -fit off -lm none \
  --temp 0.1 --top-k 50 --top-p 1.0 --min-p 0 --repeat-penalty 1.1 > $O/server.log 2>&1 &
SP=$!
for i in $(seq 1 180); do sleep 1; curl -s http://127.0.0.1:18092/health | grep -q '"ok"' && break; done
python3 $L/bundle/gabu_layer.py --upstream http://127.0.0.1:18092 --port 18093 --log $O/rules.jsonl > $O/layer.log 2>&1 &
LP=$!; sleep 2
echo "start $(date +%FT%T)" > $O/times.txt
cd $L/appworld
$VP -m appworld.cli run simplified_react_code_agent/gabu_local/$NAME/test_normal --no-with-evaluation --num-processes $NP > $O/run.log 2>&1
echo "run_end $(date +%FT%T)" >> $O/times.txt
$VP -m appworld.cli evaluate simplified_react_code_agent/gabu_local/$NAME/test_normal test_normal > $O/eval.log 2>&1
kill $LP $SP; wait 2>/dev/null
R=experiments/outputs/simplified_react_code_agent/gabu_local/$NAME/test_normal
tar czf $O/outputs.tgz --exclude='*/dbs' --exclude='*/checkpoints' $R
cp -r $R/evaluations $O/ 2>/dev/null
echo "end $(date +%FT%T)" >> $O/times.txt; touch $O/DONE
