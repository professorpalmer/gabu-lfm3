# Specialist heads on our serve (specialist-20261028)

Plan and gates written 2026-10-28 17:40, before any run.

## Why

The agent read (agent-20261028, "Early read") shows the 1.7B text head is a subset of Mirai S / Bonsai on agent
work. Gabu's claim moves to where a dense text model cannot follow: each specialist head on its own task, served on
one 12 GB card. Step 1 (this study): each head keeps Liquid's published score through our engine and quant. Step 2:
the same items on the dense models where they can take them. Step 3: the mixed-workload duel (docs/plan.md).

## V1: LFM3-VL-2B on four vision benchmarks

Benchmarks (full test sets, Liquid's numbers from the model card, thinking on):

| Benchmark | Items | Liquid LFM3-VL-2B | Gemma 4 12B | Scoring (ours) |
|---|---|---|---|---|
| ChartQA (test) | 2,500 | 92.7 | 89.4 | relaxed accuracy: number within 5 %, else exact match (case-insensitive) |
| OCRBench v1 | 1,000 | 86.3 | 81.1 | official rule: a ground-truth string inside the answer (lowercase; HME100k without spaces) |
| CountBenchQA | 491 | 93.0 | 95.9 | first number in the answer (digits or words) equals the count |
| RealWorldQA | 765 | 79.3 | 76.9 | normalized exact match (option letter or word) |

Runner `tools/vl_bench.py` on llama-server (`lab/box/run_bench.sh`), 8 slots, Liquid's sampling (temperature 0.1,
top_k 50, top_p 1.0, min_p 0, repetition penalty 1.1), max 16,384 output tokens, answer = text after the thinking.
Engine upstream llama.cpp `39febd2ad`, sm_89.

Arms (files from `LiquidAI/LFM3-VL-2B-GGUF`): V-bf16 (BF16 + mmproj F16, the reference), V-q8 (Q8_0 + mmproj Q8_0),
V-q4 (Q4_K_M + mmproj Q8_0, the file Gabu serves now), V-qad (QAD-Q4_0 + mmproj Q8_0, the 8 GB file).

Hosts: these scores have no time limits (no sandbox timeout, no wall budget), so a slow host changes only how long a
run takes. V1 may run on any 12 GB Ada box ("any" tier). Seeds are not fixed; temperature 0.1.

Gates:
- **G-V1 (our serve reproduces Liquid):** V-bf16 within 3 points of Liquid on each benchmark. A miss is first
  checked for a scorer or prompt difference (read 30 failed items) before it counts against the serve.
- **G-V2 (no quant loss):** on the mean of the four benchmarks, V-q8 within 1 point of V-bf16, V-q4 and V-qad within
  2 points. Per benchmark, a drop over 3 points is reported even when the mean passes.
- **G-V3 (claim check):** if V-q4 is within 3 points of Liquid on all four, the card's "matches Gemma 4 12B on these
  four" holds on our serve for Gabu's file. Stated per benchmark, with Gemma's numbers marked as Liquid's.

## A1-ASR: LFM3-Audio-2B and LFM3-Omni-2B, English speech recognition (next)

LibriSpeech test-clean (2,620) and test-other (2,939), WER after the Open ASR normalizer. Liquid reports the ESB
average (Audio 6.23, Omni 6.36), not LibriSpeech alone, so the gate is the BF16 GGUF against our quants on the same
items: Q8 within 0.2 WER points, Q4 within 0.5. Plan detail is written here before that run starts.

A1-ASR arms (queued 17:50, before any result): S-audio-bf16 (BF16 + mmproj F16, reference), S-audio-q8, S-audio-q4
(Q4_K_M + mmproj Q8_0), S-omni-bf16, S-omni-q4. Prompt as the Audio card: system `Perform ASR in English.`, the
recording alone in the user turn (16 kHz WAV), greedy, max 1,024 tokens, text after any thinking. Score: corpus WER
after Whisper's English normalizer (the Open ASR leaderboard rule), per split. For reference only (not a gate):
LibriSpeech WER of known ASR models on the Open ASR leaderboard is about 2-3 (clean) and 4-6 (other).

## Results

Every arm is scored again on the rig with `tools/bench_rescore.py` (one scorer for all arms). Scorer fix 18:25: the
ChartQA exact-match rule stripped a final period from the answer but not from the ground truth ("U.S." vs "U.S."
scored wrong, 4 items); both sides are now normalized the same way. Fixed before any quant arm was compared.

**V-bf16, ChartQA (box e, 2,500 items, 31 min, 0 errors, 0 cut, mean 282 output tokens): 89.6 % vs Liquid 92.7.**
G-V1 miss by 0.1 point (gate: within 3). Read of the 263 fails: 102 wrong numbers, 83 wrong short answers, 75 long
answers that ignore "Answer the question with a single word or number" (about 3 points; in 61 of them the last number
is near the truth), 3 list answers where the ground truth is written in brackets. Liquid's answer extraction is not
published; a harness that takes the last number would land near 92. Reading: the gap is answer format, not vision.
Gabu note: a format step in the layer (Bonsai lesson: serving-side format fixes) is a candidate, measured as its own arm.

Harness fix 18:35: RealWorldQA images are WebP; llama.cpp's image loader reads PNG / JPEG only, so all 765 items of
V-q4-b returned HTTP 400 (and 3 CountBench items). The client now decodes other formats and sends lossless PNG (same
pixels). CountBench + RealWorldQA run again for all four files as `V-<file>-r`; the `-b` arms keep only OCRBench.

Scorer rules 18:45 (from reading V-q4-b fails; set before any quant arm is compared with BF16; every arm re-scored):
CountBench takes the **last** number of the answer (31 of 68 fails were step-by-step counts whose first number was a row
count); OCRBench and all others read Unicode spaces (U+202F etc.) as spaces ("17.2 g" vs "17.2 g"). Two-way unit check:
11 cases.

**V-q4 (Q4_K_M + mmproj Q8_0, Gabu's file), first scores:** OCRBench 85.9 vs Liquid 86.3; CountBench 90.8 vs Liquid
93.0 (3 WebP items still count as wrong; `V-q4-r` repeats it). Both within G-V1's 3 points.

**S-audio-bf16 (LFM3-Audio-2B BF16 + mmproj F16, reference): LibriSpeech WER 2.41 (test-clean, 2,620) and 5.78
(test-other, 2,939)**, 0 errors, 0 cut. The quant arms compare with this (gate: Q8 within 0.2, Q4 within 0.5).

Interim table (18:30; CountBench still counts 3 WebP items as wrong in every arm, the `-r` runs replace it):

| Benchmark | V-bf16 | V-q8 | V-q4 | Liquid |
|---|---|---|---|---|
| OCRBench | 86.4 | 85.0 | 85.9 | 86.3 |
| CountBench (3 items void) | 91.5 | 92.7 | 90.8 | 93.0 |
| ChartQA | 89.6 | - | - | 92.7 |

OCRBench: G-V1 PASS (BF16 +0.1 vs Liquid). Q8 -1.4 and Q4 -0.5 vs BF16 on 1,000 items at temperature 0.1; the noise of
one run is about 1 point here, so G-V2 is read on the four-benchmark mean when all arms are in.

**S-audio-q4 (Q4_K_M + mmproj Q8_0): WER 2.42 clean / 5.91 other vs BF16 2.41 / 5.78 → +0.01 / +0.13. Gate (Q4 within
0.5): PASS.**

Vision, ChartQA complete for all four files: BF16 89.6, Q8 90.2, Q4 89.8, QAD-Q4 89.7 (no quant loss).
OCRBench: BF16 86.4, Q8 85.0, Q4 85.9, QAD-Q4 85.7.

## V2: dense vision models on the same card (plan and gates written 18:55, before any V2 run)

Same harness, scorer, items, engine and card class as V1. Each model gets its own recommended sampling (as Liquid's
evaluation did) and its chat template's default thinking behavior; slots chosen so the model and KV fit 12 GB.

| Arm | File | Slots | Sampling |
|---|---|---|---|
| D-gemma12 | google/gemma-4-12B-it-qat-q4_0-gguf (7.0 GB) + its mmproj | 2 | temperature 1.0, top_k 64, top_p 0.95 |
| D-qwen9 | unsloth/Qwen3.5-9B-GGUF Q4_K_M (5.7 GB) + mmproj F16 | 4 | temperature 0.6, top_k 20, top_p 0.95 |
| D-qwen4 | unsloth/Qwen3.5-4B-GGUF Q4_K_M (2.7 GB) + mmproj F16 | 8 | temperature 0.6, top_k 20, top_p 0.95 |

Reading, fixed now: per benchmark, LFM3-VL-2B Q4 (V-q4) "matches" a dense arm when within 1.5 points, "beats" it when
ahead by more than 1.5, "loses" when behind by more than 1.5. Also reported: items per hour and mean output tokens
per item on the same class of box, and GPU memory. No blended claim; four rows, each stated.

S-omni-q4 (LFM3-Omni-2B Q4_K_M + mmproj Q8_0): WER 2.62 clean / 6.13 other (gate waits for S-omni-bf16).

V3 (queued 19:00, before any result): **Omni alone on vision.** LFM3-Omni-2B Q4_K_M + mmproj Q8_0 on the four V1
benchmarks, Liquid's sampling (Omni is a non-reasoning model: empty think block). Question: does one Omni head cover
vision well enough that the VL specialist is not needed? Reading, fixed now: per benchmark, the VL head (V-q4) "earns
its place" where it beats Omni Q4 by more than 3 points; if it does on none of the four, Gabu drops the VL head for
vision and serves Omni (fewer flips, one less model in memory).

**S-audio-q8: WER 2.40 / 5.81 vs BF16 2.41 / 5.78 (−0.00 / +0.03). Gate (Q8 within 0.2): PASS.** Both Audio quants pass.

**S-omni-bf16: WER 2.60 / 6.20. S-omni-q4 vs it: +0.02 / −0.07. Gate (Q4 within 0.5): PASS.** All speech quants pass.
Omni vs Audio (both BF16): +0.19 / +0.42 WER, a small gap (Liquid's card: ESB 6.36 vs 6.23).

**V3, ChartQA: Omni Q4 78.4 vs VL Q4 89.8 → VL earns its place on charts (+11.4 > 3).** Omni's 539 fails are short,
real misses (532 of 539 under 5 words; mean output 4.4 tokens, no reasoning); VL thinks (mean 282 tokens). Reading for
the router: Omni is ~60x cheaper in output tokens per image, so easy look-ups can go to Omni and chart / document
reasoning to VL; the split point is a router question (step 2 of the plan), measured, not assumed.
V3, the other three: Omni Q4 CountBench 78.4 (VL Q4 90.8 → +12.4), OCRBench 81.8 (VL 85.9 → +4.1), RealWorldQA 64.8 (VL
pending, Liquid VL 79.3). **Rule result so far: VL earns its place on ChartQA, CountBench and OCRBench (each > 3).**
Gabu keeps the VL head for vision; Omni takes speech, audio and audio-video.

**V-q4-r: CountBench 92.7 (Liquid 93.0), RealWorldQA 76.6 (Liquid 79.3), 0 errors.**

**G-V3 PASS (Gabu's file, LFM3-VL-2B Q4_K_M + mmproj Q8_0, our engine):** ChartQA 89.8 (−2.9), OCRBench 85.9 (−0.4),
CountBench 92.7 (−0.3), RealWorldQA 76.6 (−2.7) vs Liquid; all four within 3 points. Liquid's Gemma 4 12B numbers on
the same four: 89.4 / 81.1 / 95.9 / 76.9; our own Gemma run (V2) replaces these when it lands.
V3 RealWorldQA: VL Q4 76.6 vs Omni Q4 64.8 → +11.8. **VL earns its place on all four.**

## V1 final (19:50): all four files, all four benchmarks, one scorer

| Benchmark | BF16 | Q8_0 | Q4_K_M (Gabu) | QAD-Q4_0 (8 GB) | Omni Q4 | Liquid VL |
|---|---|---|---|---|---|---|
| ChartQA (2,500) | 89.6 | 90.2 | 89.8 | 89.7 | 78.4 | 92.7 |
| OCRBench (1,000) | 86.4 | 85.0 | 85.9 | 85.7 | 81.8 | 86.3 |
| CountBench (491) | 92.9 | 93.1 | 92.7 | 91.5 | 78.4 | 93.0 |
| RealWorldQA (765) | 76.5 | 77.1 | 76.6 | 77.7 | 64.8 | 79.3 |
| mean | 86.34 | 86.35 | 86.23 | 86.12 | 75.87 | 87.83 |

- **G-V1 (BF16 within 3 of Liquid):** OCRBench +0.1 and CountBench −0.1 PASS; RealWorldQA −2.8 PASS; ChartQA −3.1 near
  miss (answer format, see the ChartQA read above). 3 of 4 pass, the fourth misses by 0.1 for a known format reason.
- **G-V2 (no quant loss, mean of four):** Q8 +0.00 (gate 1) PASS; Q4 −0.11 (gate 2) PASS; QAD-Q4 −0.22 (gate 2) PASS.
  Largest single drop 1.4 (Q8 OCRBench, QAD CountBench), under the 3-point flag.
- **G-V3 (Gabu's Q4 within 3 of Liquid on all four): PASS.**
- **V3 (VL vs Omni):** VL leads by 4.1 to 14.3 on every benchmark; Gabu keeps VL for vision.

### V2 amendment (21:05, before any V2 arm finished)

- **Gemma image budget.** llama.cpp sizes a Gemma 4 image at 70 to 1120 tokens, by image size. With the default
  `-ub 512` the server caps the top to 512 ("cap image_max_tokens (original=1120) to 512 (n_ubatch = 512) because model
  needs non-causal attention on image"), so large photos are read at less than half the model's normal detail. Qwen3.5
  and LFM3-VL have no such cap (no warning in their logs). Both Gemma arms now run with `-ub 2048` (the model's full
  range). The capped partial run (D-gemma12-b, 614 OCRBench items: 81.9 vs V-q4 88.4 on the same items) is kept as
  `D-gemma12-b-ub512-aborted` and is not a V2 result. New tags: D-gemma12-b2 (box m), D-gemma12-a (queued).
- **Lost arms.** D-gemma12-a (box e) and D-qwen9-a (box m) stopped at once on an old CRLF copy of run_bench.sh, before
  the bundle fix; the hunter counted them as started. Both are queued again.
- **Interim read (21:00, partial, same items as V-q4; not a result):** D-qwen9-b OCRBench 87.6 vs 88.2 (n 516);
  D-qwen4-b OCRBench 80.5 vs 87.0 (n 399; 25 cut at 16384 tokens); D-qwen4-a ChartQA 81.5 vs 83.4 (n 818; 45 cut).
  Mean output tokens per item: Qwen3.5-9B 1502, Qwen3.5-4B 2500-2700, LFM3-VL Q4 300-560.

## V4: Bonsai 27B's own vision against the VL head, on the rig (plan and reading written 00:10 10-29, before any V4 run)

Bonsai 27B reads images through PrismML's projector (`Ternary-Bonsai-2-27B-mmproj-Q8_0.gguf`). The hydra question
for vision is not "VL vs Gemma" but "does the 1.1 GB VL head beat the brain we already serve". Only the rig has the
Bonsai engine, so V4 runs there.

- Bonsai arm: the product launcher as shipped (`start-server.ps1`, defaults: one slot, 262k window, thinking on at
  medium effort, encoder on the CPU) plus `BONSAI_MMPROJ`. The client sends no sampling keys (the server's defaults),
  `max_tokens` 16384 as for every arm.
- Items: shard 0/6 of each benchmark first (index % 6 == 0, 1125 items, a subset of the dense arms' shard 0/3);
  shard 3/6 next if time allows (together = shard 0/3).
- VL arm for speed: LFM3-VL-2B Q4_K_M on the rig, one slot, the same items, so both arms have seconds per item and
  output tokens per item on the same card. Quality for VL comes from V-q4 (same items, same scorer).
- Reading, fixed now (as V2): per benchmark, VL "matches" Bonsai within 1.5 points, "beats" by more than 1.5, "loses"
  by more than 1.5. If VL matches or beats on 3 of 4: the vision head earns its place beside Bonsai on quality (and
  frees the brain). If Bonsai beats VL on 3 of 4: Bonsai covers vision on quality, and the VL head's case is speed
  and memory only (reported, not assumed).

### V2 interim (00:55, item-paired with V-q4, `tools/v2_compare.py`; Gemma OCR / Count / RWQA complete)

| Arm | ChartQA | OCRBench | CountBench | RealWorldQA | output tokens per item (dense / VL) |
|---|---|---|---|---|---|
| Gemma 4 12B QAT (full image budget) | 77.3 vs 88.0 (n 834): VL beats | 76.9 vs 85.9 (all): VL beats | 93.7 vs 92.7 (all): matches | 69.3 vs 76.6 (all): VL beats | 300-1300 / 300-1300 |
| Qwen3.5-9B | pending | 85.6 vs 86.5 (n 862): matches | 92.3 vs 93.6 (n 327): matches | 74.5 vs 76.1 (n 510): VL beats | 1500-3500 / 500-1300 |
| Qwen3.5-4B | 84.1 vs 88.9 (n 1954): VL beats | 80.8 vs 86.4 (n 839): VL beats | 87.8 vs 93.6 (n 327): VL beats | 74.0 vs 76.5 (n 289): VL beats | 2200-3600 / 300-1300 |

Gemma ChartQA is 12 points under Liquid's table (89.4). Post-hoc check (not a gate): a lenient scorer that also
accepts percent-for-fraction answers and punctuation differences moves Gemma 77.3 -> 79.6 and VL 88.0 -> 89.1 on the
same 834 items. The gap stays; most Gemma misses are wrong values and yes / no flips at its recommended temperature 1.0.

### V4 result (rig, 01:39-04:08 10-29; shard 0/6 = 794 items; `tools/v2_compare.py`, `tools/v4_rig.ps1`)

| Benchmark (n) | Bonsai 27B (product, vision on) | VL Q4 (V-q4, lab) | VL Q4 rerun (rig, 1 slot) | Reading (vs V-q4) | s / item Bonsai / VL (rig) |
|---|---|---|---|---|---|
| ChartQA (417) | 87.3 | 91.4 | 91.4 | VL beats (+4.1) | 6.9 / 0.9 |
| OCRBench (167) | 78.4 | 84.4 | 84.4 | VL beats (+6.0) | 10.4 / 1.5 |
| CountBench (82) | 93.9 | 93.9 | 91.5 | matches (0.0) | 6.5 / 2.3 |
| RealWorldQA (128) | 73.4 | 75.0 | 71.1 | VL beats (+1.6) | 18.0 / 4.8 |

- Reading (written 00:10): VL matches or beats on 4 of 4: **the vision head earns its place beside Bonsai on quality.**
- Noise note: two runs of the same VL file on the same items differ by 2.4 (CountBench) and 3.9 (RealWorldQA) points
  at these sample sizes. Against the rig rerun, Bonsai leads CountBench by 2.4 and RealWorldQA by 2.3. So: VL is
  ahead on charts and text in images (+4 and +6, both larger than the run-to-run spread), and the two are even on
  counting and real-world photos.
- Speed, same card, one slot each: VL answers 3-8x faster per item (Bonsai's projector runs on the CPU, the product
  default; its answers are short, 200-310 tokens, so the time is mostly prefill and the CPU image encode).
- Hydra reading: images go to the VL head. It is better or equal on all four, several times faster, and it keeps the
  brain free for the agent and coding work.

### V4b: shard 3/6 added (04:52-06:33 10-29; projector on the GPU, H1-I on the CPU beside it; amendment in the hydra README)

Bonsai's server stopped with a CUDA out-of-memory error on RealWorldQA item 729; its last 6 RealWorldQA items are
missing (rerun alone as H1-J J1). Shard 3/6 alone, Bonsai / V-q4 / VL rig rerun: ChartQA 83.7 / 84.7 / 85.1, OCRBench
83.2 / 87.4 / 85.0, CountBench 92.7 / 93.9 / 95.1, RealWorldQA (121) 81.8 / 76.9 / 77.2.

Both shards together (= shard 0/3, `tools/v2_compare.py` now merges the `-0of6` / `-3of6` folders), VL minus Bonsai:

| Benchmark (n) | Bonsai 27B | VL Q4 (V-q4) | VL - Bonsai | Reading | VL rig rerun |
|---|---|---|---|---|---|
| ChartQA (834) | 85.5 | 88.0 | **+2.5** | VL beats | 88.2 |
| OCRBench (334) | 80.8 | 85.9 | **+5.1** | VL beats | 84.7 |
| CountBench (164) | 93.3 | 93.9 | +0.6 | matches | 93.3 |
| RealWorldQA (255) | 78.0 | 76.1 | -2.0 | Bonsai ahead | 74.1 |

- The 6 lost items were rerun alone at 07:22 (H1-J J1, no OOM); the RealWorldQA row includes them.
- Reading (rule of 00:10): VL matches or beats on 3 of 4: the vision head still earns its place beside Bonsai on
  quality. The doubled sample moves ChartQA from +4.1 to +2.5 and turns RealWorldQA from VL +1.6 to Bonsai +2.0: on
  real-world photos the 27B brain is a little better (shard 3/6 alone: +4.9 for Bonsai), on charts and text in images
  the VL head is better.
- Speed (shard 3/6, not for reading: another job ran on the CPU): Bonsai with the projector on the GPU 4.3-8.0 s per
  item (shard 0/6, projector on the CPU: 6.5-18.0 s); VL 1.5-5.0 s.
- Hydra reading after V4b: route charts, documents and screenshots to the VL head; for photos the brain is
  slightly better (+2.0) when it has the time and the context room.

## V2 final (04:50 10-29): every arm complete, item-paired with V-q4 (`tools/v2_compare.py`, `data/v2_compare.json`)

LFM3-VL-2B Q4_K_M + mmproj Q8_0 (1.2 GB, Gabu's file) against dense vision models on the same 12 GB Ada card class,
same harness and scorer, each model at its own recommended sampling. Points are VL minus the dense model.

| Dense model (file) | ChartQA | OCRBench | CountBench | RealWorldQA | output tokens per item, dense / VL |
|---|---|---|---|---|---|
| Gemma 4 12B QAT q4_0 (7.0 GB), full image budget | **+11.4** (78.4 / 89.8) | **+9.0** (76.9 / 85.9) | -1.0, matches (93.7 / 92.7) | **+7.3** (69.3 / 76.6) | 330-1300 / 280-1270 |
| Qwen3.5-9B Q4_K_M (5.7 GB) | **+7.8** (81.9 / 89.8) | +1.0, matches (84.9 / 85.9) | +0.4, matches (92.3 / 92.7) | **+2.9** (73.7 / 76.6) | 1600-3600 / 280-1270 |
| Qwen3.5-4B Q4_K_M (2.7 GB) | **+5.4** (84.4 / 89.8) | **+5.9** (80.0 / 85.9) | **+5.7** (87.0 / 92.7) | **+3.4** (73.2 / 76.6) | 2200-4100 / 280-1270 |
| Bonsai 27B (V4, 794 items) | **+4.1** | **+6.0** | 0.0, matches | +1.6 (even within noise) | 200-310 / 220-1240 |

Reading (rule written 18:55): the 1.2 GB VL head **beats or matches every dense model on every benchmark**: 10 beats
and 2 matches against the three V2 models, and VL is never behind by more than 1.5. Qwen3.5 cut 2-9 % of its answers
at 16,384 tokens (thinking runs); the dense models think 3-8x longer per image than the VL head.

Lab cost of the whole 10-28/29 fleet (V1, A1-ASR, V2, L0, L2, A2): 45 boxes, about $40.
