#!/usr/bin/env bash
# Gabu lab box: engine (upstream llama.cpp at the pinned commit), AppWorld at the Bonsai-run commit, LFM3 text GGUFs.
# Runs as root on a CUDA devel image. Safe to run again. bash box_setup.sh > /root/lab/setup.log 2>&1
set -euo pipefail
L=/root/lab; B=$L/bundle; ENGINE_COMMIT=39febd2ad; AW_COMMIT=42b5bcf
mkdir -p $L/models $L/out
export DEBIAN_FRONTEND=noninteractive PATH=/root/.local/bin:$PATH
echo "== apt $(date +%T)"
apt-get update -qq && apt-get install -y -qq git git-lfs cmake build-essential curl ca-certificates libssl-dev python3 python3-pip > /dev/null
python3 -m pip install -q wasmtime 2>/dev/null || python3 -m pip install -q --break-system-packages wasmtime
python3 -m pip install -q --break-system-packages uv 2>/dev/null || python3 -m pip install -q uv
echo "== models $(date +%T)"
python3 -I $B/fetch_hf.py $L/models LiquidAI/LFM3-1.7B-GGUF:LFM3-1.7B-Q8_0.gguf LiquidAI/LFM3-1.7B-GGUF:LFM3-1.7B-QAD-Q4_0.gguf &
MP=$!
echo "== engine $(date +%T)"
if [ ! -x $L/engine/build/bin/llama-server ]; then
  git -C $L/engine/src cat-file -e $ENGINE_COMMIT 2>/dev/null || { rm -rf $L/engine/src; git clone -q https://github.com/ggml-org/llama.cpp $L/engine/src; }
  git -C $L/engine/src checkout -q $ENGINE_COMMIT
  cmake -S $L/engine/src -B $L/engine/build -DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=89-real -DCMAKE_BUILD_TYPE=Release -DLLAMA_BUILD_TESTS=OFF > $L/cmake.log 2>&1
  cmake --build $L/engine/build -j"$(nproc)" --target llama-server >> $L/cmake.log 2>&1
fi
$L/engine/build/bin/llama-server --version 2>&1 | tail -2
echo "== appworld $(date +%T)"
if [ ! -f $L/appworld/.lab_ok ]; then
  git -C $L/appworld cat-file -e $AW_COMMIT 2>/dev/null || { rm -rf $L/appworld; git clone -q https://github.com/StonyBrookNLP/appworld $L/appworld; }
  git -C $L/appworld checkout -q $AW_COMMIT
  git -C $L/appworld lfs install --local > /dev/null && git -C $L/appworld lfs pull
  rm -rf $L/awvenv && uv venv -q -p 3.11 $L/awvenv
  uv pip install -q --python $L/awvenv/bin/python -r $B/aw_requirements.txt
  uv pip install -q --python $L/awvenv/bin/python --no-deps -e $L/appworld -e $L/appworld/experiments
  cp -r $B/aw_overlay/configs/. $L/appworld/experiments/configs/
  cd $L/appworld
  $L/awvenv/bin/python -m appworld.cli install --repo > $L/aw_install.log 2>&1
  $L/awvenv/bin/python -m appworld.cli download data > $L/aw_data.log 2>&1
  touch $L/appworld/.lab_ok
fi
$L/awvenv/bin/python -c "import appworld, pydantic; print('appworld', appworld.__version__, 'pydantic', pydantic.VERSION)"
echo "== bonsai suite $(date +%T)"
BONSAI_COMMIT=aab6b50
git -C $L/bonsai cat-file -e $BONSAI_COMMIT 2>/dev/null || { rm -rf $L/bonsai; git clone -q https://github.com/OWNER/bonsai-ada-surgery $L/bonsai; }
git -C $L/bonsai checkout -q $BONSAI_COMMIT
[ -f $L/bonsai/layer/runtime/.lab_ok ] || { bash $L/bonsai/layer/fetch_runtime.sh > $L/bonsai_runtime.log 2>&1 && touch $L/bonsai/layer/runtime/.lab_ok; }
tail -2 $L/bonsai_runtime.log
wait $MP
cd $L/models && sha256sum -c $B/models.sha256
echo "== SETUP OK $(date +%T)"
