#!/usr/bin/env bash
# Specialist head benchmarks (docs/research/specialist-20261028). One server with the head + mmproj, NP slots.
# bash run_bench.sh <HF repo> <model file> <mmproj file> <tag> <bench list, comma-separated> [slots] [sampling json] [server flags] [shard k/n]
# Output /root/lab/out/<tag>/ (results.jsonl, summary.json, server.log, env.txt, DONE).
set -u
L=/root/lab; REPO=$1; MODEL=$2; MMPROJ=$3; TAG=$4; BENCH=$5; NP=${6:-${NP:-8}}; SAMPLING=${7:-}; EXTRA=${8:-}; SHARD=${9:-}; O=$L/out/$TAG
mkdir -p $O $L/data $L/models; rm -f $O/DONE
# a dead box's finished items travel in the bundle (lab/box/seed/<tag>.jsonl): resume from them
[ -f $L/bundle/seed/$TAG.jsonl ] && [ ! -s $O/results.jsonl ] && cp $L/bundle/seed/$TAG.jsonl $O/results.jsonl
echo "start $(date +%FT%T)" > $O/times.txt
if ! $L/benchvenv/bin/python -c "import whisper_normalizer, soundfile, jiwer, pyarrow" 2>/dev/null; then
  rm -rf $L/benchvenv; uv venv -q -p 3.11 $L/benchvenv && uv pip install -q -p $L/benchvenv/bin/python pyarrow pillow numpy jiwer soundfile whisper-normalizer
fi
python3 -I $L/bundle/fetch_hf.py $L/models $REPO:$MODEL $REPO:$MMPROJ
for b in $(echo $BENCH | tr ',' ' '); do
  case $b in
    chartqa) python3 -I $L/bundle/fetch_ds.py $L/data HuggingFaceM4/ChartQA:data/test-00000-of-00001-e2cd0b7a0f9eb20d.parquet ;;
    ocrbench) python3 -I $L/bundle/fetch_ds.py $L/data echo840/OCRBench:data/test-00000-of-00001.parquet ;;
    countbench) python3 -I $L/bundle/fetch_ds.py $L/data vikhyatk/CountBenchQA:data/test-00000-of-00001.parquet ;;
    ls-clean) python3 -I $L/bundle/fetch_ds.py $L/data openslr/librispeech_asr:all/test.clean/0000.parquet ;;
    ls-other) python3 -I $L/bundle/fetch_ds.py $L/data openslr/librispeech_asr:all/test.other/0000.parquet ;;
    rwqa) python3 -I $L/bundle/fetch_ds.py $L/data xai-org/RealworldQA:data/test-00000-of-00002.parquet xai-org/RealworldQA:data/test-00001-of-00002.parquet ;;
  esac
done
nvidia-smi --query-gpu=name,driver_version --format=csv > $O/gpu.csv
{ $L/engine/build/bin/llama-server --version 2>&1 | head -1; echo "repo $REPO model $MODEL mmproj $MMPROJ"; echo "bench $BENCH np $NP sampling ${SAMPLING:-liquid} flags ${EXTRA:-none} shard ${SHARD:-all}"; lscpu | grep 'Model name'; } > $O/env.txt
$L/engine/build/bin/llama-server -m $L/models/$MODEL --mmproj $L/models/$MMPROJ --port 18092 -c $((20480 * NP)) -np $NP \
  -ngl 99 -fit off -lm none $EXTRA --temp 0.1 --top-k 50 --top-p 1.0 --min-p 0 --repeat-penalty 1.1 > $O/server.log 2>&1 &
SP=$!
for i in $(seq 1 180); do curl -s localhost:18092/health | grep -q '"ok"' && break; sleep 2; done
if ! curl -s localhost:18092/health | grep -q '"ok"'; then  # no server: no results, no DONE (the collector skips it)
  echo "server never healthy $(date +%FT%T)" >> $O/times.txt; touch $O/FAILED; kill $SP 2>/dev/null; exit 1
fi
$L/benchvenv/bin/python $L/bundle/vl_bench.py --base http://127.0.0.1:18092 --data $L/data --out $O --bench $BENCH --np $NP ${SAMPLING:+--sampling "$SAMPLING"} ${SHARD:+--shard $SHARD} > $O/bench.log 2>&1
kill $SP 2>/dev/null; wait 2>/dev/null
echo "end $(date +%FT%T)" >> $O/times.txt; touch $O/DONE
