# Feasibility: the LFM3 family as one serve on 12 GB and 8 GB cards (feasibility-20261028)

Plan written before the runs (2026-10-28).

## Goal of the project

Liquid AI's LFM3 family (2026-10-27) has six small models for different jobs: LFM3-1.7B (text, 256k context),
LFM3-VL-2B (vision and video), LFM3-Audio-2B (voice, tools), LFM3-Omni-2B (vision, audio, text), d1-2B and
d1-Omni-2B (decision models: typed outputs with calibrated probabilities in one pass). The project: serve all of them
through one OpenAI-compatible endpoint on one consumer card (RTX 4070 12 GB, RTX 2060 SUPER 8 GB), with the right
model for each request, fast switches between models, and each model's state kept across switches.

Memory (GGUF sizes from Hugging Face): Q4_K_M 1.10 GB per model (d1-Omni: Q8_0 1.85 GB, no Q4 file), Q8_0 1.85 GB;
encoders (Q8_0) 0.20-0.54 GB. All six at Q4 with encoders: ~9.0 GB. All six at Q8: ~12.7 GB. So on 12 GB all six fit
at Q4 but not at Q8, and on 8 GB they never all fit: switching models in and out is necessary there.

## What exists upstream (llama.cpp 39febd2ad)

`llama-server` has a router mode: `--models-dir` / `--models-preset`, `--models-max`, `--models-memory-margin`
(unload the least recently used model until a new one fits), autoload and idle sleep. Each model runs as its own
instance; the scheduler is `tools/server/server-models-sched.cpp`. Decision models have their own typed API
(`tools/server/server-decision.cpp`, `/v1/systemone`). LFM3 support: `src/models/lfm3.cpp`. So a front door with
LRU switching exists; this study measures how well it does on our cards before we build anything.

Engine: upstream llama.cpp `39febd2ad` (2026-10-28), built for `75-real;89-real`, CUDA 13. Models:
`models/manifest.json` (SHA-256 checked against Hugging Face).

## Runs (gates declared before the runs)

| Run | What | Reading / gate |
|---|---|---|
| F1 per model | each model alone in `llama-server` on the RTX 4070: VRAM at load (model, context, compute), a short greedy answer in its own modality where we have input (text; an image for VL / Omni / d1), and `llama-bench` pp512 / tg128 for the text-generating models | recorded; any load failure or wrong-modality error is a blocker to fix first |
| F2 upstream router baseline | router mode with all models in `--models-dir`, 4070: (a) all six loaded at Q4: total VRAM; (b) a request to a model that is not loaded: time to the first token, with the GGUF in the OS file cache; (c) a request to a sleeping model; (d) `--models-max 2` with a sequence that alternates three models: switches and time per request | the switch time decides the core of the project: if a 2B switch already takes 0.5 s or less end to end, fast switching has little room and the project's value is in routing and state; if it takes 2 s or more, an in-process switch from pinned host memory (target 0.15 s or less) is the core |
| F3 shared base | read the GGUF tensors of LFM3-1.7B, VL, Audio, Omni and d1: the same names and shapes? byte-identical blocks at Q4? cosine similarity of dequantized weights per tensor between models, against a random-pair baseline | if most backbone tensors are near-identical (cosine 0.99 or more) between the multimodal models, a shared backbone with per-model differences is possible (all six in ~3-4 GB); otherwise each model needs its own weights |
| F4 (later, its own plan) | quality: LFM3-Omni-2B against the specialists on their own tasks, with a declared eval set | decides whether a six-model serve is worth more than Omni + d1 |

Every run gets a line in `runs.jsonl` and its raw output in `data/`. The RTX 2060 SUPER runs F1 / F2 after the 4070.

## F3 result: shared base (2026-10-28)

Data: `data/f3_shared_base.json`. All six models have the same architecture (`lfm3`), the same 287 tensors with the
same shapes, and 1,728.8 M parameters each: one backbone design, six different weight sets. Two different layers of
the same tensor kind in one model give a cosine of 0.001 (unrelated weights). Between the models (167 matrices, median
cosine of the dequantized weights):

| Pair | Median cos | Matrices with cos >= 0.9 |
|---|---|---|
| Omni / d1-Omni | 0.985 | 100 % |
| Audio / Omni | 0.977 | 99 % |
| Audio / d1-Omni | 0.975 | 99 % |
| VL / d1 | 0.973 | 100 % |
| text / d1-Omni | 0.919 | 84 % |
| text / d1 | 0.907 | 68 % |
| text / others | 0.81-0.88 | 13-35 % |
| VL / Audio, VL / Omni | 0.78 | 11-12 % |

Reading: all six are fine-tunes of one base, in two lines: a vision line (VL -> d1) and an audio line (Audio -> Omni
-> d1-Omni). The text model is between them. Only 5-17 % of the matrices reach the 0.99 of the gate, so **the gate
fails**: each model needs its own weights; a free shared backbone does not exist. (Q4 quantization alone lowers the
cosine of identical weights to about 0.995, so 0.975-0.985 is a real difference: a relative change of about 17-22 %
of each weight matrix, too large to store as a small difference without its own study.)

Useful for the serve: one architecture means one kernel path for every model, and the two lines are the natural
pairs to keep together.

## F1 result: each model alone, RTX 4070 (2026-10-28)

Data: `data/f1_runs.jsonl`, `data/f1.log`, server logs `data/f1_<model>.server.log`. Tool: `tools/f1_per_model.py`.
Settings: `-ngl 99 -c 8192 -np 1`, with the encoder (`--mmproj`) where the model has one; GGUF files in the OS file
cache. Load = from process start to `/health` ok.

| Model | Load (s) | VRAM (MiB) | pp512 (tok/s) | tg128 (tok/s) | Answer check |
|---|---|---|---|---|---|
| LFM3-1.7B | 2.1 | 1,377 | 17,407 | 335.5 | text: empty (see below) |
| LFM3-VL-2B | 1.5 | 1,934 | 18,389 | 338.8 | text, image: empty (see below) |
| LFM3-Audio-2B | 1.5 | 2,122 | 19,025 | 337.0 | audio: "a long, drawn-out sound" (two tones; weak but on topic) |
| LFM3-Omni-2B | 1.5 | 2,705 | 18,746 | 337.0 | text correct; image correct ("blue square and a red circle"); audio: "sustained tone" |
| d1-2B | 1.0 | 1,509 | 18,624 | 305.2 | not tested here (decision API, F4) |
| d1-Omni-2B (Q8_0) | 1.5 | 2,542 | 20,376 | 213.7 | not tested here (decision API, F4) |

- All six load and run on the CUDA path with no CUDA errors: no blocker.
- The empty answers are not failures: LFM3-1.7B and VL are thinking models, and with `max_tokens` 80 all tokens
  went into `reasoning_content`. F2 and later runs use a larger cap or thinking off for these two.
- VRAM sum of the six at c 8192: 12,189 MiB. On the 12 GB card all six together do not fit with context for real
  work, so switching is necessary on 12 GB too, not only on 8 GB.
- Cold start of a full server process is 1.0-2.1 s per model. This is the upper bound for an upstream switch; F2
  measures the router path.

## F2 result: the upstream router as the switch baseline, RTX 4070 (2026-10-28)

Data: `data/f2_runs.jsonl`, `data/f2.log`, router logs `data/f2_<phase>.router.log`, preset `data/f2_preset.ini`.
Tool: `tools/f2_router.py`. Preset: `c 8192, np 1, ngl 99, reasoning off`, encoder per model; GGUF files in the OS
file cache. TTFT = time from the request to the first streamed token ("Say hello in five words.", 16 tokens max).

| Phase | Result |
|---|---|
| A: all six at startup (`--models-max 6`) | all six loaded in 2.85 s (in parallel); 11,586 MiB VRAM together at c 8192: they fit on 12 GB, with almost no room for longer context. Warm TTFT 32-65 ms. With thinking off, text and VL answer correctly |
| B: cold request (model not loaded), 3 reps | TTFT text 0.85-0.93 s, VL 1.07 s, Audio 1.09-1.18 s, Omni 1.28-1.31 s; load d1 1.02 s, d1-Omni 1.27-1.36 s. Warm TTFT after that 13-55 ms. Unload 0.23-0.34 s |
| C: wake from sleep (`sleep-idle-seconds 5`), 3 reps | the model sleeps after ~6 s (VRAM back to ~0.5 GB). Wake TTFT: text 0.65-0.68 s, Omni 1.07-1.08 s. The d1 rows are not valid: a decision model refuses `/v1/completions` (HTTP 501, "use /v1/systemone"), so the tool must wake it with a `/v1/systemone` request |
| D: `--models-max 2`, rotate text -> VL -> Omni, 15 requests | every request is a switch (LRU unload + load): TTFT text 1.12-1.18 s, VL 1.30-1.31 s, Omni 1.52-1.54 s. VRAM with two models: 3.7-5.0 GB. Control (rotate only text and VL, the same max 2): after the first two loads, TTFT 12-47 ms |

Upstream bug: `--models-max 0` is documented as "unlimited", but with `load-on-startup` on all models the router
stops: "number of models to load on startup (6) exceeds models_max (0)" (`tools/server/server-models.cpp:914`, the
check does not treat 0 as unlimited). Work-around: `--models-max 6`. A one-line upstream fix.

### Decision on the F2 gate

The gate said: a switch of 0.5 s or less means the value is in routing and state; a switch of 2 s or more means an
in-process switch from pinned host memory is the core. The measured upstream switch is 0.85-1.54 s: between the two
limits. Decision: **the fast switch is a core part of the project**, together with routing. Reasons:

1. The gap is large. A switch costs 20-100x a warm TTFT (1.1-1.5 s against 12-55 ms). A 2B Q4 model is 1.1-1.9 GB;
   a copy from pinned host memory at PCIe 4.0 (~25 GB/s) takes ~45-80 ms, so a target of 0.15 s or less is ~10x
   faster than upstream.
2. Switches are frequent in real use. On 8 GB never more than ~2-3 models fit; on 12 GB all six fit only at c 8192.
   A conversation that moves between text, an image and a voice clip switches at each turn.
3. The upstream cost is mostly not the weights: a new process, a new CUDA context and new buffers at each load. The
   next study (F5) measures where the 0.85-1.5 s goes (process start, CUDA init, weight upload, warm-up) from the
   router and child logs, before we build the in-process switch.

## F5: where the switch time goes (2026-10-28)

Plan (written after the F2 decision, before the runs): (a) split a cold start of one `llama-server` into its steps
from debug logs with timestamps (`-lv 4 --log-timestamps`), and measure config variants that need no code change;
(b) measure the host -> device copy speed, pinned and pageable, at the size of one model: the lower limit of an
in-process switch. Tools: `tools/f5_timeline.py`, `tools/f5_variants.py`, `tools/f5_pcie.py`. Data:
`data/f5_runs.jsonl`, `data/f5a_*.log`. RTX 4070, files in the OS file cache, 3 reps, medians.

### F5b: copy speed (torch, 5 copies, median)

| Size | Pinned | Pageable |
|---|---|---|
| 1.10 GB (one Q4_K_M model) | 46 ms (23.8 GB/s) | 80 ms (13.8 GB/s) |
| 1.85 GB (d1-Omni Q8_0) | 78 ms (23.8 GB/s) | 129 ms (14.3 GB/s) |

### F5a: steps of a cold start, LFM3-1.7B, default settings (`data/f5a_text_debug.log`)

| Step | Time |
|---|---|
| process start, CUDA device query | ~0.08 s + 0.06 s |
| `--fit` memory probe (runs also when the context is set) | 0.15 s |
| metadata and tokenizer | 0.12 s |
| weight upload, mmap path, 1.04 GB to CUDA0 | 0.36 s (~2.9 GB/s) |
| context, KV cache, graph reserve | 0.01 s |
| warm-up | 0.04 s |
| encoder (`--mmproj`), multimodal models only | +0.35-0.40 s |

### F5a: config variants (time to `/health` from process start)

| Variant | Text | Omni (with encoder) | Weight upload |
|---|---|---|---|
| default | 0.86 s | 1.24 s | 0.36 s |
| `-fit off` | 0.69 s | 1.10 s | 0.36 s |
| `--no-warmup` | 0.85 s | 1.22 s | 0.36 s |
| `-lm none` | 0.76 s | 1.17 s | 0.26 s |
| `-lm dio` | 0.75 s | 1.15 s | 0.26 s |
| `-fit off --no-warmup -lm none` | **0.58 s** | **0.96 s** | 0.26 s |

Reading:
- Config alone saves 0.28 s per cold start (33 % text, 23 % Omni): `-fit off` (0.15-0.17 s) and `-lm none`
  (0.10 s, the upload goes from 0.36 to 0.26 s; on Windows mmap is slower than a plain read for a CUDA upload).
  Warm-up costs only ~0.01-0.03 s. Gabu's presets use `-fit off -lm none` from now (the context is always
  set, so `--fit` has nothing to decide). Keep warm-up on: it is cheap and it makes the first request normal.
- The best process start is still 0.58-0.96 s. The weights are only 0.26 s of that, and from pinned memory they
  take 0.05-0.08 s. The rest (process, CUDA context, probe, tokenizer, encoder) is the same work at each switch.
- So an in-process switch that keeps the process, the CUDA context, the tokenizers and the encoders resident, and
  copies only the weights from pinned host memory, has a floor of ~0.05-0.08 s plus the context/KV setup
  (0.01 s): 7-12x faster than the best upstream configuration. The 0.15 s target holds.

## F6: shared parts outside the backbone (2026-10-28)

Question (after the Liquid AI blog of 2026-10-27: all six models "branched from the same LFM3-1.7B-Base backbone",
d1-2B "built on LFM3-VL-2B", d1-Omni-2B "built on LFM3-Omni-2B"): if the backbones differ (F3), do the models at
least share their encoders or tokenizer, so that one copy can serve several models? Tool: `tools/f6_shared_parts.py`
(SHA-1 per tensor of the mmproj files; SHA-1 of tokens + merges + token types). Data: `data/f6_shared_parts.json`.

| Encoder file | Size | Parts |
|---|---|---|
| VL, d1 | 193.6 MiB each | vision 168.1 + projector 25.5 |
| Audio | 322.2 MiB | audio 316.3 + projector 5.9 |
| Omni | 515.8 MiB | vision 168.1 + audio 316.3 + projector 31.4 |
| d1-Omni | 311.0 MiB | vision 168.1 + audio 111.5 (smaller) + projector 31.4 |

Byte-identical tensors between encoders: Audio / Omni 69.5 MiB (100 of 319 tensors, ~22 % of the audio encoder);
every other pair 0.2 MiB or less (only small norm and bias tensors). So the encoders were also trained further per
model: no encoder can serve two models, except 69.5 MiB between Audio and Omni.

Tokenizer: two vocabularies. Text, Audio, Omni, d1-Omni share one; VL and d1 share another. Each model has its own
chat template (VL and text share one). The tokenizer is small, but its load costs ~0.12 s per cold start (F5), so an
in-process serve keeps the two vocabularies loaded.

Reading: the family is one body by lineage, not in memory. Each model carries its own backbone (F3) and its own
encoder (F6). This confirms the design: keep every model's weights in pinned host memory and switch them on the GPU;
a "shared body in VRAM" does not exist in these files. Open question for a later study: are the d1 deltas (d1 vs VL,
cos 0.973; d1-Omni vs Omni, cos 0.985) low-rank? If yes, a d1 model could be stored as an adapter on its parent. This
needs BF16 weights (Q4 noise hides a low-rank structure).

## F7 plan: are the fine-tunes low-rank changes of their parents? (written before the run, 2026-10-28)

Data: the BF16 safetensors of all seven repos (base + six, SHA-256 checked). Tool: `tools/f7_delta_rank.py`. Pairs:
each head against LFM3-1.7B-Base, Omni against Audio, d1 against VL, d1-Omni against Omni. Backbone 2D matrices of
layers 0 / 6 / 12 / 18 / 23. Per matrix: |dW| / |W|, share of the delta's energy in the top 16 / 64 / 256 singular
values, and the rank for 90 % / 99 %; a Gaussian matrix of the same shape is the full-rank baseline.

Gate: if the top 256 singular values hold 90 % or more of the delta energy for a pair (median over its matrices),
that head can be stored as an adapter on its parent (rank 256 on a 2048-wide matrix is ~25-50 % of a full matrix
pair; lower ranks save more), and the next step is a quality check (KL of the adapter head against the full head).
Below 90 %, each head keeps full weights (the current design), and F7 closes.
Runs on the CPU after Q1 (HumanEval timeouts are CPU-sensitive), never at the same time.
