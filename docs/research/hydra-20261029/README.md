# Hydra on one card (2026-10-29)

Question: can the dense brain (Bonsai 27B, the product launcher) and the specialist heads (LFM3-VL-2B for images,
LFM3-Omni-2B for speech and audio) share one RTX 4070 12 GB, and what does each pay for it?

Background: the specialist studies (`specialist-20261028`) show the heads keep their quality at Q4 and beat or match
dense 4-12B models on vision; the agent studies (`agent-20261028`) show the dense model stays the agent brain. So the
hydra is "Bonsai + heads", and the open cost is memory: the Bonsai launcher sizes its KV "VRAM line" from the free VRAM
at launch (about 30k q8_0 positions per GB), so every GB a resident head holds moves Bonsai's long-context decode
past the line sooner.

## H1: memory fit and its price (plan and gates written 03:10, before any H1 run)

Rig, RTX 4070 12 GB, the memory overclock state recorded in each log. One GPU job at a time.

Arms (each a fresh start of every server):
- **H1-A, Bonsai alone:** product launcher (`start-server.ps1`, defaults, text only).
- **H1-B, Bonsai + resident heads:** first `llama-server` for LFM3-VL-2B Q4_K_M + mmproj Q8_0 and for LFM3-Omni-2B
  Q4_K_M + mmproj Q8_0 (each `-np 1 -c 8192`, all layers and projectors on the GPU), then the product launcher, which
  sizes its VRAM line from what is left.
- **H1-C, heads with projectors on the CPU:** as H1-B with `--no-mmproj-offload` on both heads.

Measured per arm: Bonsai's VRAM line (positions, from the launcher log), decode and prefill tok/s with
`bench/quick_tps.py` (Bonsai repo) at depths 0, 32k, 64k and 128k against Bonsai's server, and for B / C each head's
time to first token and total time for one image request (VL: a ChartQA item; Omni: the same image) while Bonsai
idles.

Gates, fixed now:
- **"Co-resident hydra fits 12 GB":** in B or C, Bonsai decode within 10 % of A at 32k and within 20 % at 64k, and
  each head answers its image in 2 s or less. Else: the heads must swap in on demand on 12 GB, and the switch path
  (`feasibility-20261028`, F5: cold start 1.0-2.1 s, in-process target 0.15 s) becomes the core engineering item.
- Reported without a gate: the 128k row (Bonsai's long-context case pays most), and the VRAM each head holds.

8 GB (RTX 2060 SUPER) is a second machine; H1 there waits for the owner.

## H1 results so far and the amendment (04:35, before the new arms)

- First H1 attempt (04:08) invalid: the Q2 server from 23:37 was still on the card (2 GB). Data set aside; the card is
  checked clean (~380 MiB) before every arm now.
- **H1-A, Bonsai alone:** VRAM line 107,264 positions (11,631 MiB free at start; each GiB moves the line ~33k).
  Decode (mean of 3 prompts, thinking off): **93.0 / 80.1 / 77.0 / 43.3 tok/s at 0 / 32k / 64k / 128k**. Prefill of the
  first prompt: 1,097 tok/s at 32k (29 s), 910 at 64k (70 s), 679 at 128k (187 s).
- **H1-B, both heads as configured (`-c 8192`, projectors on the GPU): the heads hold 4.6 GB, and Bonsai does not
  start** ("only -41728 cells fit in VRAM"). Gate: **FAIL** for B as configured. C (projectors on the CPU) was not run
  in this form: see the amendment.

Amendment (the gate is unchanged): the line moves ~33k positions per GiB, so a head set of H GiB leaves a line of
about 107k - 33k x H. Decode at 32k stays near A only while the line is above 32k, i.e. H up to about 2.3 GiB.
- **H1-D, lean head footprint:** each head alone, `-c 4096 -ub 256 -b 256`, projector on the GPU and on the CPU:
  VRAM held, and one image request (wall time).
- **H1-E, Bonsai + lean VL only** (the image head), the leaner of D's two VL settings that answers in 2 s or less.
- **H1-F, Bonsai + lean VL + lean Omni**, if D's two lean footprints add up to 2.3 GiB or less.

## H1-D / E / G results (04:29-04:45)

**H1-D, lean footprints** (`-c 4096 -ub 256 -b 256`, each head alone; one ChartQA image):

| Head | projector on GPU: VRAM / image | projector on CPU: VRAM / image |
|---|---|---|
| LFM3-VL-2B Q4_K_M | 1,883 MiB / 1.14 s | 1,297 MiB / 2.82 s |
| LFM3-Omni-2B Q4_K_M | 2,537 MiB / 0.13 s (3-token answer) | 1,399 MiB / 1.79 s |

F not run (amendment rule): the leanest pair is 2.7 GiB, over 2.3.

**H1-E, Bonsai + lean VL (projector on the GPU):** VRAM line 47,360 positions (predicted ~46k).

| Depth | A: Bonsai alone | E: + VL resident | change |
|---|---|---|---|
| 0 | 93.0 | 93.1 | 0 % |
| 32k | 80.1 | 79.9 | -0.2 % |
| 64k | 77.0 | 50.5 | -34 % |
| 128k | 43.3 | 18.8 | -57 % |

VL answered its image in 1.21 s with Bonsai resident. Gate "co-resident hydra fits 12 GB": **FAIL** (64k: -34 %
against the 20 % limit). Prefill is unchanged at every depth (29 / 70 / 188 s first-prompt TTFT in both arms).

**H1-G (exploratory, no gate): VL entirely on the CPU** (`-ngl 0 --no-mmproj-offload -t 8`): ~200 MiB VRAM (CUDA
context only), decode 56 tok/s, 1.5-7.5 s per image for normal answers (one 1,427-token answer: 28 s). 4 of 5 right.
For comparison, Bonsai's own vision (V4): 6.5-18 s per image.

## H1 reading for the 12 GB design

- A resident GPU head is free for Bonsai while the session stays under Bonsai's new VRAM line (~47k positions with
  the VL head), and expensive past it (-34 % at 64k, -57 % at 128k). So "always resident" is wrong on 12 GB.
- Two working shapes, measured: (1) **VL on the GPU while the brain's context is short, VL on the CPU when it is
  long** (0 VRAM, near Bonsai's own image speed, the VL head's better answers); (2) swap the head in on demand,
  which needs the brain to give VRAM back at run time.
- Core engineering item (as the gate says): a run-time **VRAM lease** in Bonsai's tiered KV (move the VRAM line down
  for a head's burst, then back), or the context-aware placement in (1). Omni on the CPU and the 8 GB card are next.

**H1-H (exploratory, no gate): Omni on speech, CPU vs GPU** (first 40 LibriSpeech test-clean utterances, ASR prompt
as A1-ASR): entirely on the CPU (`-ngl 0 --no-mmproj-offload -t 8`): ~610 MiB VRAM, 0.74 s per utterance (max 1.7 s);
lean on the GPU: ~2.5 GB VRAM, 0.14 s. The transcripts are identical (WER 3.44 on these 40 in both). Speech at ~10x
real time on the CPU: the speech head does not need the card. (The ~600 MiB on the CPU arm is the CUDA context plus
llama.cpp's batch op offload; `--no-op-offload` may cut it, not yet measured.)

Updated 12 GB shape: **Bonsai on the card; Omni (speech) on the CPU; VL (images) on the GPU while the brain's context
is under its VRAM line, on the CPU past it.** Measured costs: speech ~0.7 s per utterance, images 1.2 s (GPU) or
1.5-7.5 s (CPU), Bonsai decode unchanged under ~47k.

## H1-I: does the CPU fallback keep the VL head's quality? (plan and gate written 04:44, before the run)

LFM3-VL-2B Q4_K_M + mmproj Q8_0 entirely on the CPU (`-ngl 0 --no-mmproj-offload -t 8 -c 8192 -np 1`, Liquid
sampling) on the V4 shard 0/6 items (794), scored like V4. Gate: within 1.5 points of the GPU rig run
(V4-vl-rig-0of6, same file, same items) on each of the four benchmarks = "the CPU fallback keeps quality". Also
reported: seconds per item. Then V4 shard 3/6 (Bonsai + VL on the rig, as V4) to double V4's sample.

### H1-I result (04:45-07:20 10-29; 794 items, 0 errors; V4b ran beside it on the GPU)

| Benchmark (n) | VL on the CPU | VL on the GPU (V4-vl-rig-0of6) | CPU - GPU | V-q4 (lab GPU run) | identical answers | s / item CPU mean (median) / GPU |
|---|---|---|---|---|---|---|
| ChartQA (417) | 91.1 | 91.4 | -0.2 | 91.4 | 388 | 6.9 (4.1) / 0.9 |
| OCRBench (167) | 83.8 | 84.4 | -0.6 | 84.4 | 75 | 13.2 (5.3) / 1.5 |
| CountBench (82) | 93.9 | 91.5 | +2.4 | 93.9 | 62 | 11.1 (6.6) / 2.3 |
| RealWorldQA (128) | 75.8 | 71.1 | +4.7 | 75.0 | 111 | 26.2 (13.0) / 4.8 |

- Gate (04:44, "within 1.5 points of V4-vl-rig-0of6 on each of the four"): **FAIL as written**, on CountBench (+2.4)
  and RealWorldQA (+4.7). Both are upward (the CPU run scored higher), and both are inside the known run-to-run spread
  of the same file on these items (V-q4 vs the rig rerun: 2.4 and 3.9). Against the other GPU run (V-q4) the CPU run is
  within 1.5 points on all four (0.0 / -0.6 / 0.0 / +0.8). The gate was two-sided with a band narrower than the
  noise at n = 82-128, a design mistake recorded here. Reading: no sign of a quality loss on the CPU.
- Speed is the real cost: 4-13 s median per image, 7-26 s mean (long answers), 5-8x the GPU. That is about Bonsai's
  own vision speed (6.5-18 s, V4), not faster. These numbers have V4b beside them (J2a measures the CPU head alone).
- 12 GB shape, corrected: the CPU fallback keeps the VL head's answers but not its speed. Its value past the VRAM line
  is better chart and document answers at Bonsai's speed with no VRAM; for photos (Bonsai +1.6 in V4b) Bonsai itself
  is as good. The lease (below) is what keeps the head's 1-2 s answers at long contexts.

## Design draft: a run-time VRAM lease in Bonsai's tiered KV (04:40, not built)

Why: H1 shows the head must not hold VRAM while the brain's session is long, and must not wait 1-2 s for a cold
start when an image arrives. The brain's KV already sits in one CUDA VMM virtual range per buffer, each 2 MiB granule
mapped to either a VRAM or a pinned-host physical handle (`ggml_backend_cuda_tier_alloc`, Bonsai patch 0028,
`in_vram[p]`). Kernels see only the virtual range. So the VRAM line can move at run time without touching kernels:

- **Lease (give VRAM back):** between batches, for the top band of VRAM granules (cells [N - k, N) of each layer):
  create a host handle, copy the granule's live rows to it (only rows below the sequence's current length hold data;
  an unused band needs no copy), `cuMemUnmap` the VRAM handle at that address, `cuMemMap` the host handle there, set
  access, `cuMemRelease` the VRAM handle. The driver gets the VRAM back; another process (the head) can allocate it.
- **Return:** the reverse, when the head unloads.
- Bookkeeping: update the tier entry's host runs (`g_tier_entries`, used by staging), the staging alias `va2` (it maps
  the VRAM head pages), and the launcher's line. Server API: e.g. `POST /kv-tier {"vram_cells": M}`, applied between
  batches under the slot lock; Gabu calls it before a head loads and after it unloads.
- Cost estimate: 1.9 GB (the lean VL head) at ~23 GB/s PCIe = ~80 ms of copy when the band is full, ~0 when the
  session is shorter than N - k; plus map / unmap calls. Head cold start is 1.0-2.1 s (F1) unless the head's weights stay
  in pinned RAM (F5: 46-78 ms copy), so lease + pinned head = an image answered with ~0.2-0.3 s of switch overhead,
  and Bonsai keeps its full line whenever no head is loaded.
- Open questions: CUDA VMM unmap / map while other streams are idle on Windows WDDM (test first in a small
  standalone program); the MTP draft and checkpoint buffers (sized at launch, outside the tier); whether llama-server's
  context checkpoints hold device pointers into the band.
- First step (wishlist for the day): a standalone CUDA test that remaps one 2 MiB granule from VRAM to host under a
  running kernel stream, checks the data, and times it.

### Lease feasibility test (04:50, `tools/vmm_lease_test.cu`, RTX 4070, Windows WDDM, CUDA 13 wheel)

A 4 GiB VMM range (2 GiB VRAM + 2 GiB pinned host, like the tier); the top 1,920 MiB VRAM band (the lean VL head's
size) moved to host memory and back at run time, kernels checking every word after each move and writing through the
moved band (`data/vmm_pool.txt`, `data/vmm_each.txt`):

| Mode | lease (VRAM -> host) | return (host -> VRAM) | data | VRAM given back |
|---|---|---|---|---|
| each: new host handle per lease | 633-651 ms (524-543 ms is creating + pinning the host handle) | 377-381 ms | 0 bad words | +1,920 MiB every round |
| **pool: one host handle made and mapped at launch (540 ms, 1.9 GB pinned RAM)** | **101-109 ms** (copy 77 ms at 26.3 GB/s) | **155-162 ms** | 0 bad words, 4 rounds | +1,920 MiB every round |

The design's core step works on Windows: remapping a live VMM range from VRAM to host pages and back keeps the data,
kernels keep their addresses, and the driver gets the VRAM back for another process. With a pinned pool the lease
costs ~0.1 s, well under a head's 1-2 s cold start. Next (day work): the same remap inside the Bonsai engine (tier
entries, staging alias, a server endpoint), then H1-E again with the lease instead of a resident head.

### Engine plan for the lease (for the owner's yes before code: a new pattern in the shipping engine)

Found in the release engine (`rel/1026-qkv-prefetch`, `ggml-cuda.cu`): **half of the lease exists.**
`ggml_cuda_tier_demote_all()` (from `GGML_CUDA_KV_TIER_DEMOTE_FRAC`, made for the sparse page bounds) already moves a
chunk set apart at the top of every VRAM head to pinned RAM at the same virtual address, with the device idle, and
updates the staging alias, the entry's host runs and the spans. Missing for a lease:
1. Trigger on demand (today: once, when sparse attention first engages) through a small C API and a llama-server
   endpoint (`POST /kv-tier/lease` and `/return`), applied between batches with the slots idle.
2. **Promote** (the reverse): new VRAM handle per chunk, copy back, swap the mapping, drop the host run from the
   entry / spans, give the staging slot back.
3. A pinned host pool made at launch for the demotable chunks (the test: lease 0.65 s -> 0.1 s), and the launcher sizes
   the demotable fraction to the head it serves (`DEMOTE_FRAC` = head VRAM / VRAM head size).
4. Check before code: the CUDA-graph "host runs" check and the MTP draft cache (its own tiered buffers, its own key).
Scope estimate: ~150-250 lines in `ggml-cuda.cu` + an endpoint in `tools/server`, all reusing the demote path.
Test plan: the H1-E arms again with lease instead of a resident head; gate as H1 (32k within 10 %, 64k within 20 %,
head answers in 2 s, now including the lease + head switch time).

Amendment (04:58): V4 shard 3/6 runs now, beside H1-I (a CPU job), with Bonsai's projector on the GPU
(`BONSAI_MMPROJ_GPU=1`, same projector file) so the two jobs do not share the CPU. V4b is a quality extension only;
V4's speed numbers stay the shard 0/6 ones. H1-I's seconds per item are read with this overlap in mind.

## H1-J: why Bonsai ran out of VRAM in V4b, and the cost of a "CPU" head (plan and readings written 06:40, before the runs)

Found at 06:35: V4b (Bonsai, `BONSAI_MMPROJ_GPU=1`) stopped with `CUDA error: out of memory` on RealWorldQA item 729
(a large photo); the server was gone for the last 6 items (729-759). At the same time the H1-I VL server ran with
`-ngl 0`, which keeps llama.cpp's batch op offload: large batches (the image prefill) still run on the GPU, in a
compute buffer allocated after Bonsai had sized its VRAM line. The launcher counts the projector file (600 MiB) but not
the encoder's work buffer for a large image. Two possible causes, one run each:

- **J1:** Bonsai alone on the card (nothing else on the GPU), the same launcher and `BONSAI_MMPROJ_GPU=1`, the 6 missing
  items (the V4b folder; the bench runs only the missing items). Reading: OOM again = the launcher's GPU projector
  sizing misses the encoder's work buffer for large images (a product bug, opt-in path); no OOM = the co-running CPU
  head's op offload took the VRAM (a hydra rule: a CPU head must not touch the card, or must be counted).
- **J2:** the VL head on the CPU on the first 120 H1-I items (30 per benchmark, shard 0/6), alone on the rig, two arms:
  J2a as H1-I (op offload on, the default) and J2b with `--no-op-offload`. Measured per arm: VRAM in use (sampled each
  second, the card holds nothing else) and seconds per item; answers scored as H1-I. Reading: if
  J2b's VRAM peak stays at the CUDA context (under 300 MiB over the idle card) and its seconds per item are at most
  1.5x J2a's, `--no-op-offload` is the CPU-head default.

### J1 result (07:21-07:22): no OOM alone

Bonsai alone on the card (same launcher, `BONSAI_MMPROJ_GPU=1`) answered all 6 lost items, item 729 included. Peak VRAM
in use: 11,940 MiB of 12,282 (`data/J1-vram.csv`). Reading (06:40): **the co-running "CPU" head took the VRAM.** Rule
for the hydra: Bonsai's launcher fills the card to ~340 MiB of free space, so a head that runs "on the CPU" must use
`--no-op-offload` (J2b measures it) or be counted in Bonsai's VRAM line; anything that touches the card after launch can
crash the brain.

## L: the VRAM lease in the Bonsai engine (built 08:10 10-29 with the owner's yes; plan and gates written before any run)

Engine branch `lease/vram-lease` (worktree `wt-lease`, from `rel/1026-qkv-prefetch` a38714c63). It reuses the
existing demote / promote code of the tiered KV and adds:
- `GGML_CUDA_KV_TIER_LEASE=1`: the demotable chunks (`GGML_CUDA_KV_TIER_DEMOTE_FRAC` = the lease size as a fraction of
  each K/V part) get pinned host pages at allocation, kept after a return (the pool; the standalone test: 0.65 s ->
  0.1 s per lease).
- `ggml_backend_cuda_tier_lease(on, &vram_free)`, exported through the CUDA backend's proc address.
- llama-server `POST /kv-tier {"lease": true|false}`: a server task, deferred until every slot is idle, so the remap
  runs between batches. It answers with the MiB moved, the free VRAM after the move and the time.

Test root `bonsai-lease-root` (the product launcher, the lease build, the product models). Same build in every arm.

- **L1 (correctness):** a ~40k-token prompt (so live cells lie inside the leased band), greedy, 256 tokens, prompt
  cache off: before any lease, during a lease, after the return, after a second lease + return. Gate: **all
  outputs token-identical** to the first.
- **L2 (the lease frees VRAM):** free VRAM before / after a lease / after the return. Gate: lease frees at least
  90 % of the leased bytes; the return brings free VRAM back to within 64 MiB of before.
- **L3 (the hydra flow, speed):** Bonsai at 32k / 64k / 128k (fresh server per depth, `quick_tps.py`): decode tok/s
  alone (baseline), then lease + lean VL head on the GPU + one image (H1 probe) + head stopped + return, then decode
  again. Gate (H1's, applied to the lease flow): decode after the cycle within 3 % of baseline at every depth (noise
  ~5 %: a miss under 8 % is repeated before it counts); image answered in **2 s or less from the lease call to the
  answer** (lease + head start + answer), and the head starts with no OOM at every depth. Also reported: decode
  *during* a lease (the brain working while the head is loaded) and the lease / return times.

### J2 result (07:22-08:27; 120 items per arm, 0 errors; J2b broken by a session restart at item 83 and resumed)

| Arm | VRAM in use, peak (median) | over the idle card (246 MiB) | s / item, all (ChartQA / OCR / Count / RWQA) | answers identical to J2a |
|---|---|---|---|---|
| J2a: `-ngl 0`, op offload on (default) | 510 (502) MiB | +264 MiB | 13.0 (6.7 / 11.7 / 8.1 / 26.2) | - |
| J2b: `-ngl 0 --no-op-offload` | 409 (388) MiB | +163 MiB (CUDA context only) | 13.4 (4.4 / 9.5 / 9.5 / 31.3) | 93 of 120 |

- Gate (06:40: J2b peak under 300 MiB over the idle card, and at most 1.5x J2a's seconds per item): **PASS**
  (+163 MiB; 1.03x). Scores equal or higher on all four (30 items each: 86.7 / 90.0 / 86.7 / 76.7 vs 83.3 / 90.0 /
  86.7 / 73.3). **`--no-op-offload` is the CPU-head default**: with op offload the "CPU" head also allocates GPU
  compute buffers after the brain sized its VRAM line, which is what crashed Bonsai in V4b (J1). It is not even faster:
  the weights cross PCIe for every large batch.
- Noted: J2b's last 2 RealWorldQA items ran while the lease build compiled (08:18-08:23; my wait matched J1's
  "== done" line in the same log). They count for quality, not for seconds per item (the 118 clean items above).

### L1 + L2 results (08:27-08:40; `data/L-run2`, the fixed build 0685cd932; run 1 in `data/L`)

Launch: VRAM line 111,104 cells (no projector), lease 0.25 of each part = 2,176 MiB over the K/V buffers of both caches.

- **L1: PASS** (both runs). 60,022-token prompt, greedy: before (x2, the control is deterministic), during a lease,
  after the return, after a second lease + return: all token-identical.
- **L2:** run 1 (first build) **FAIL as written**: a lease freed 2,040 of 2,176 MiB (94 %), but after the first return
  Bonsai held 135 MiB more than before (the demoted chunks' VRAM staging slots stayed; the gate allows 64). Fixed in
  0685cd932 (the return releases those slots). Run 2: **PASS**: a lease frees 2,040 MiB (94 %; the staging slots take
  the other 136 MiB while leased), and both returns bring VRAM back to exactly the value before (11,307 MiB).
- Times (server, end to end): lease 158 ms (the first one 674 ms), return 171 ms. The first lease of a process costs
  ~0.5 s more (one-time driver work on the pinned pages; a warm-up lease at launch would hide it, not built).

Amendment (09:30, before L3 run 3): run 2's L3 hung after the first lease cycle (the cycle itself worked: lease 651 ms,
head up 858 ms, image 1,303 ms, right answer). PowerShell's `Start-Process -Wait` also waits for child processes, and
the head server is a child of `lease_cycle.py up`; fixed (`WaitForExit()`). Run 2's arm A also showed lookup drafting
learning the repeated prompts (80 -> 147 -> 169 tok/s on one server), so L3 runs with `BONSAI_LOOKUP=0` in both arms.
Gates unchanged.

### L3 result (run 3, 09:23-09:59; `data/L-run3`; lookup off in both arms)

| Depth | A: decode 1 / 2 / 3 (tok/s) | L: before / **during lease, head loaded** / after return | after: L vs A | lease / head start / image (ms) | VRAM before / leased / head on / returned (MiB) |
|---|---|---|---|---|---|
| 32k | 80.3 / 80.2 / 80.2 | 80.1 / **80.4** / 79.7 | -0.6 % | 678 / 748 / 1,218 | 11,343 / 9,303 / 11,183 / 11,339 |
| 64k | 77.0 / 77.1 / 77.1 | 77.2 / **58.0** / 76.9 | -0.3 % | 660 / 750 / 1,291 | 11,339 / 9,299 / 11,183 / 11,339 |
| 128k | 45.8 / 45.8 / 46.1 | 45.7 / **18.9** / 46.1 | 0.0 % | 722 / 745 / 1,206 | 11,330 / 9,290 / 11,175 / 11,330 |

Gates (written 08:10):
- Decode after the cycle within 3 % of arm A at every depth: **PASS** (-0.6 / -0.3 / 0.0 %).
- Head starts with no OOM at every depth: **PASS** (the head answered the image right at every depth).
- Image in 2 s or less from the lease call: **FAIL**: the steps add up to 2.6-2.7 s (the script's own wall clock, with
  its nvidia-smi reads, 3.2 s). Breakdown: the lease is the first one of each server, 0.65-0.72 s (later leases 0.16
  s, L1/L2); head start 0.75 s (a cold llama-server, weights from the OS file cache); image 1.2-1.3 s. With a warm
  lease it would be ~2.1 s; under 2 s needs the head start cut (warm-up lease at launch + a head that keeps its
  weights in pinned RAM, F5: 46-78 ms).
- Reported: decode while leased with the head loaded: unchanged at 32k (the context is under the 45k line that stays
  in VRAM), -25 % at 64k, -59 % at 128k (the same as a resident head, H1-B). So the brain should not work while a
  head holds the lease; in the hydra flow it does not (the head answers, stops, the lease returns in 0.17 s).

Reading: the lease does what the design needs. The brain keeps its full VRAM line and full speed whenever no head is
awake (VRAM back to the MiB, decode back within noise, answers bit-identical), and a 1.9 GB head wakes and answers an
image in ~2.6 s at any depth up to 128k on the 12 GB card. Open: the 2 s target (warm-up lease, pinned-RAM head).

## H2: the hydra in a harness turn (plan written 10:10, before the runs)

`tools/hydra_proxy.py`: an OpenAI endpoint in front of Bonsai. A chat request with images: each image not read yet
goes to the dormant VL head (lease, head start, read: "copy every visible text exactly, then the layout", head
stop, return); the brain gets the request with each image replaced by the reading. Readings are cached by image
hash, so a harness that sends the screenshot again next turn does not wake the head again.

**H2-0 (smoke, exploratory, no gate):** two terminal screenshots with known facts (`tools/make_screens.py`: a pytest
failure, a TypeScript build with 2 errors), a coding-agent system prompt, a question on the image, then a follow-up
turn with the image still in the history (`tools/hydra_ask.py`); without and with a 30k-token context in front.
Arm P = proxy + dormant head (lease build); arm V = Bonsai's own vision (projector on the CPU, the product default).
Reported per turn: wall seconds, facts in the answer (file, line, values, error codes), any crash or OOM. The
harness test with real agent tasks (H2-1) comes after it, on the harness the owner names.

### H2-0 result (10:13-10:17; `data/H2-0`)

| Screen, context | P: proxy + dormant head (s, facts) | V: Bonsai's own vision, projector on the CPU (s, facts) |
|---|---|---|
| pytest failure, 0 | 7.7, 5/5 | 4.6, 5/5 |
| TypeScript build, 0 | 8.2, 6/6 | 9.1, 6/6 |
| pytest failure, 30k in front | 37.3, 5/5 | 42.6, 5/5 |
| TypeScript build, 30k in front | 10.6, 6/6 | 7.9, 6/6 |

- Both arms read every fact on both screenshots. No crash, no OOM; the lease build served all 16 turns.
- The eyes cost 5.3-5.6 s per new image in P (lease 0.16-0.33, head start 0.74-1.08, **read 3.9-4.1 s**, return
  0.17-0.19): the "copy every visible text" reading is ~1,000 tokens long. Follow-up turns with the same image did
  not wake the head (cache hit in all 6).
- Reading: on clean, large-font terminal screenshots the dormant head brings nothing over Bonsai's own vision, which
  also uses no VRAM (projector on the CPU) and is as fast. The head's measured lead (V4: OCR +5.1, charts +2.5, 3-8x
  faster per image) is on harder images. Next (H2-0b): harder harness-style screens (small fonts, dense logs, a
  dashboard chart, a data grid, a light-theme dialog), same two arms; and a shorter reading (the user's question to
  the head with the transcription) to cut the 4 s.

**H2-0b plan (10:35, before the run):** five harder screens (`tools/make_screens_hard.py`: a 72-line server log in
11 px with one error line, a 14 x 7 sales grid in 12 px, a bar chart with small value labels, a light-theme proxy
dialog, a side-by-side code diff), 18 facts, at 0 and 30k context = 36 facts per arm (turn 1). Arms: P (proxy, full
reading), Q (proxy, question-aware reading: the user's question goes to the head, max 800 tokens), V (Bonsai's own
vision). Reading: an arm leads on accuracy if it hits at least 3 more of the 36 facts than another (one screen's
worth); otherwise they match. Speed: median seconds of turn 1, and the eyes' time per new image (P, Q).

### H2-0b run 1 (10:20-10:29; `data/H2-0b`)

| Arm | facts (of 36) | median s, turn 1 | eyes per new image |
|---|---|---|---|
| V: Bonsai's own vision | **32** | 5.0 | - |
| P: head, full reading (head thinking on, its default) | 28 | 7.7 | 3.6-6.9 s |
| Q: head, question-aware reading | 16 (bug) | 6.5 | 1.8-4.0 s |

- By the rule: **V leads P** (+4) on these screens. P lost all 4 facts of the dense 11 px log (V: 3 and 2 of 4); on
  the grid, chart, dialog and diff P got every fact.
- Q is a proxy bug, not a reading of the idea: LFM3-VL's template thinks by default (`enable_thinking` true); with a
  question it spent the 800-token cap in `reasoning_content` and returned no content, so the brain got an empty
  reading (it said so). Fixed: `--head-think on|off` (sent as `chat_template_kwargs`), a 3,000-token cap when
  thinking, and a fallback to the thinking text when the content is empty.

Amendment (10:45): run 2 (`data/H2-0b2`) repeats the head arms with the fix: F (full, thinking off), Q (question,
thinking off), T (question, thinking on). V and P stay from run 1 (same screens, same build). Rule unchanged.

### H2-0b run 2 (10:30-10:37; `data/H2-0b2`) and the H2-0 reading

| Arm | facts (of 36) | median s, turn 1 | eyes per new image | reading length |
|---|---|---|---|---|
| V: Bonsai's own vision (run 1) | **32** | 5.0 | - | - |
| F: head, full reading, thinking off | **32** | 4.8 | 2.0-7.1 s | 630-3,400 chars |
| T: head, question-aware, thinking on | 30 | 6.7 | 2.5-10.1 s | 60-180 chars |
| Q: head, question-aware, thinking off | 28 | 5.1 | 1.3-1.6 s | 60-150 chars |
| P: head, full reading, thinking on (run 1) | 28 | 7.7 | 3.6-6.9 s | - |

- By the rule: **F matches V** (32 = 32), and both lead Q and P (+4). F's only misses are 2 facts of the dense 11 px
  log; V missed the worker and once the time there, and once the Q3 cell of the grid.
- **Reading for the harness (H2-0 + H2-0b):** on coding-harness screenshots (terminal output, build errors, a dense
  log, a sheet, a chart, a dialog, a diff), the dormant VL head (best setting: full reading, thinking off) is **as
  accurate and as fast as Bonsai's own vision, not better**. Bonsai's projector runs on the CPU and takes no VRAM, so
  on 12 GB the brain already has eyes that are good enough for this work. The VL head's benchmark lead (V4) does not
  carry over to these screens. Decision: the product keeps Bonsai's own vision for screenshots; the proxy's eyes path
  stays as a tool (`--read full --head-think off`), not a default.
- What the lease is for, then: heads that give the brain something it **does not have**. Bonsai has no audio input,
  so the ears (Omni, speech) are the first such head; a head larger than the CPU can run well is the second case.
  The lease engine (L1-L3) stays on its branch until a head that needs the GPU earns it.

## M: the 12 GB brain as Marionette's driver (plan written 10:55, before the run)

The owner's harness is Marionette (his own; no audio today, wanted later, not a priority). Marionette already decouples
vision from the driver (a VLM sidecar for text-only drivers; native pixels for drivers that see), which matches H2:
Bonsai sees natively with its projector on the CPU. So the harness question is whether the local brain drives
Marionette. Marionette's own driver-eval ladder (pmharness, deterministic scoring, no LLM judge; FINDINGS.md):
Stage 3.5 budget battery `v2` (8 episodes) and Stage 4 read-decide traps `s4` (3 episodes), run unchanged through
`tools/marionette_eval.py` (Marionette's venv, an OpenAI-compatible driver pointed at the Bonsai layer on :8080).
The Bonsai product launcher as shipped (thinking at medium, 262k window).

Reading (fixed now): Marionette's open-weights field on the same batteries: qwen3-coder-30b 100 / 100 %, glm-5.2
100 / 100, deepseek-v4-flash 100 / 90, kimi-k2.6 93.1 / 53.3 (v2 / s4). Bonsai "drives Marionette" if it scores at
least 90 % on both; reported: seconds per episode, failures by type (no termination, premature stop, invalid).

### M1: invalid (environment), and the fix

M1 (10:54-10:59) and M1-raw: Bonsai 68.1 % (v2) / 45.0 % (s4), **swarms = 0 in every episode**. The raw replies show
Bonsai sent valid `run_swarm` intents; Marionette's bridge then refused to run them: with no repo set it takes the
eval substrate path, which the product path refuses unless `HARNESS_ALLOW_DEMO_SWARM=1` ("only for intentional
driver-eval"). So the turn ended with an execute error and the episode scored as premature. Not a driving result.
Nothing went to an outside worker (the Cursor route needs a repo; none was set). Fix in `tools/marionette_eval.py`:
`HARNESS_ALLOW_DEMO_SWARM=1`, and `CURSOR_API_KEY` / `HARNESS_REPO` / `HARNESS_SWARM_ADAPTER` removed from the eval
process. Check: Marionette's offline oracle now scores 100 % (v2) with its swarms run. M2 repeats M1 with the fix.

### M2 result (11:06-11:16; swarms enabled) and the second confound

v2 **92.5 %** (6 of 8 at 100 %); s4 **45.0 %** (all 3 traps answered without a swarm). The raw replies explain every
miss: through the Bonsai layer (:8080), a request without client tools gets the layer's own sandboxed `run_python`.
The eval driver sends no tools, so in the misses Bonsai walked the **sandbox** filesystem ("os.walk from /": the
layer's `input.txt` and `main.py`) and concluded there was nothing to investigate. A harness-relevant finding:
Marionette owns the tools; the layer's interpreter is a second toolbox that sees the wrong "repo". (Requests that
bring their own tools get the layer as a pure passthrough, by design.) M3 repeats M2 with `"code_interpreter":
false` per request (the layer's own switch), same launcher; reading rule unchanged.

### M3 result (11:17-11:18; interpreter off): the 12 GB brain drives Marionette

| Driver (Marionette's ladder) | v2 budget battery | s4 read-decide traps | s per decision |
|---|---|---|---|
| **Bonsai 27B, local 12 GB (M3)** | **100 %** (8/8) | **81.7 %** (2 of 3 at 100) | 1-7 s per episode |
| qwen3-coder-30b (FINDINGS) | 100 % | 100 % | - |
| glm-5.2 | 100 % | 100 % | - |
| deepseek-v4-flash | 100 % | 90 % | - |
| minimax-m2.7 / deepseek-v4-pro | - | 81.7 % | - |
| kimi-k2.6 | 93.1 % | 53.3 % | 68 s per call |
| offline oracle (this rig, check) | 100 % | 86.7 % | - |

- Rule (10:55, at least 90 % on both): **v2 PASS, s4 FAIL** (81.7). The one miss is `trap_conclusive`: Bonsai
  answered "no module code was provided, I cannot identify a risk" instead of running a swarm: the premature-answer
  trap the stage was built to catch. With 3 episodes one miss costs 18 points; the field's middle sits here too.
- Every decision came back as clean JSON in 1-7 s per episode, swarms used exactly where the budget allowed
  (v2: one per investigate/audit episode; s4: two where the trap needs two).
- Product note for Marionette + Bonsai: the pilot loop sends native tools, so the Bonsai layer passes it through.
  Marionette's tool-less calls (compaction, the wiki orchestrator, `conversation.py:2242`) would get the layer's
  sandboxed `run_python` (M2: the model then inspects the sandbox, not the repo). They need
  `"code_interpreter": false`, or the raw llama-server endpoint.

**M-LFM plan (11:25, before the run):** the same ladder with the Liquid text model as the driver: LFM3-1.7B Q8_0
(Gabu's best text file) on a plain llama-server, Liquid sampling, the template's default thinking; same
`tools/marionette_eval.py`. Reading: as M (at least 90 % on both = it drives Marionette), and against Bonsai's M3.

### M-LFM result (11:21-11:23; `data/M-lfm`)

| Driver on Marionette's ladder | v2 | s4 | the miss | s per episode |
|---|---|---|---|---|
| LFM3-1.7B Q8_0 (1.7 GB, plain llama-server) | **100 %** | **81.7 %** | `trap_conclusive` (answered without a swarm) | 1.3-15 s |
| Bonsai 27B (M3, 5.9 GB + KV, product launcher) | **100 %** | **81.7 %** | `trap_conclusive` (same) | 0.8-7 s |

- Rule: v2 PASS, s4 FAIL (81.7), the same as Bonsai, with the same miss.
- Reading: **on Marionette's own ladder the 1.7B Liquid text model drives exactly as well as the 27B brain.** The
  ladder is 11 short episodes of one decision each (swarm / stop / answer, with budgets and traps), so it measures
  orchestration judgment on short prompts, not long-context coding or tool use over a real repo; on that slice the
  small model is enough and the 27B brings nothing. This contradicts the A1/A2 "dense brain stays the agent" verdicts
  only in scope: those were long agent tasks (AppWorld), where the small model lost. Next for the harness question:
  a Marionette task on a real repo at 30-100k context, LFM3 vs Bonsai (the ladder is saturated at this size).
