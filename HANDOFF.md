# Gabu handoff

This file tells you where every part of the Gabu work is. The project stopped on 2026-10-30. Each study folder has its
own README with the plan (written before the runs), the runs, and the verdict.

## The idea

Serve the six LFM3 models (Liquid AI, ~2B each: text, VL, audio, omni, d1, d1-omni) as one system on one 8 GB or
12 GB card: one OpenAI-compatible endpoint, a router picks the head per request, fast flips between heads, state kept.
Plan: `docs/plan.md`. Later plan: a dense 27B "brain" (Bonsai 2 27B) on the card plus LFM3 heads as cheap helpers.

## Verdicts (short)

| Study | Folder | Result |
|---|---|---|
| Feasibility (load, flip, memory) | `docs/research/feasibility-20261028` | All six load; router flip 0.85-1.54 s; pinned-RAM copy 46-78 ms, so an in-process flip of ~0.15 s is possible. All six fit on 12 GB only at ctx 8192. |
| Agent work (AppWorld) | `docs/research/agent-20261028`, `lab-20261028` | LFM3 text head ~16-18 % TGC vs Bonsai 70.8 %, Mirai S 88.7 %. Routing adds speed at best, not quality. |
| Specialists (vision, speech) | `docs/research/specialist-20261028` | VL head matches or beats Gemma 4 12B and Qwen3.5 9B/4B on all 12 rows, 3-8x faster. Omni ~ Audio on WER, so the Audio head is redundant. |
| Memory sharing | `docs/research/hydra-20261029` | Two heads resident: the 27B cannot start. Lean VL head resident: 27B context line 107k -> 47k. Led to the VRAM lease (below). |
| Real harness (Marionette, 17 tasks) | `docs/research/harness-20261029` | Bonsai 17/17, LFM3 1.7B 10/17 (0/6 hard), Mirai S 17/17 at -55 % time. No hydra plan beat one dense model. Only open head role: ears (Omni) when the harness gets audio. |
| Quality / spec decoding | `docs/research/quality-20261028`, `spec-20261028` | See the READMEs. |

## What is in this repo

- `docs/` - all plans, run logs, raw data, verdicts.
- `tools/` - the runners: `lab.py` (rented GPU boxes), `mar_task.py` + `mtasks.py` (Marionette task suite),
  `hydra_proxy.py` (two-head proxy), `lease_*.py` (lease tests), `fetch_*.py` (models and eval sets).
- `patches/vram-lease/` - the run-time VRAM lease for the tiered KV cache (3 commits). See below.
- `docs/research/harness-20261029/data/<arm>/<task>/agent.patch` - the code the agent wrote in each Marionette task
  (diff against the task repo HEAD), with `repo_commits.txt`. The task repos themselves were not kept: rebuild them
  with `tools/mtasks.py make` from the pinned library commits below.
- `bench/appworld/constraints-aw2.txt` - the pip pins for the AppWorld install.

## Not in this repo (download or rebuild)

- Models: `python tools/fetch_models.py`. SHA-256 list: `docs/research/feasibility-20261028/data/models_manifest.json`
  (5x Q4_K_M + d1-omni Q8_0 + Q8 mmproj encoders, 8.96 GB).
- Eval sets (ChartQA, CountBenchQA, MMStar, OCRBench, POPE, RealworldQA, LibriSpeech, HumanEval): `tools/fetch_ds.py`.
- Engine for the LFM3 heads: upstream llama.cpp at commit `39febd2ad`, no local changes. Build with CUDA archs
  `75-real;89-real`. Upstream router mode (`--models-dir`, `--models-max`) does the flips.
- Marionette task libraries (clone, then check out):
  - more-itertools `4aeb4338ae1407d8da9723e86da99efeb446f719` (github.com/more-itertools/more-itertools)
  - tomli `43a86ade8b795c6ef9b4ec53372a607cd1ed426f` (github.com/hukkin/tomli)
  - toolz `451af60dec590a6010e2babdbf391ea8f815122f` (github.com/pytoolz/toolz)
- Harness: Marionette (pip package `puppetmaster-ai`). The harness study used 1.48.0, then the dev commits
  `aa54e949` and `214005cb` (two fixes found in this study: append-only reads, no hidden auto-distill for local pilots).

## VRAM lease patches

Base: Bonsai 2 27B engine (PrismML llama.cpp fork), commit `a38714c63`. Apply with `git am patches/vram-lease/*.patch`.
Opt-in: `GGML_CUDA_KV_TIER_LEASE=1` (+ `DEMOTE_FRAC`), `POST /kv-tier` moves the demotable VRAM chunks of the tiered
KV to pinned RAM and back. Gates: L1 bit-identical, L2 VRAM exact, L3 decode after a cycle -0.6/-0.3/0.0 % at
32/64/128k; head wake + answer ~2.6 s (the 2 s gate failed). Details: `docs/research/hydra-20261029` section L.

## Open items if you continue

1. Ears: Omni head on CPU (0.74 s per utterance, `--no-op-offload`) as the audio input for a dense model that has none.
2. In-process head flip (~0.15 s target) instead of the router's process switch.
3. Lease wake time under 2 s.

Note: local paths in the logs (`C:\Users\...`) are from the original Windows rig. Change them to your own paths.
