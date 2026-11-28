# Lab runs on rented 4070-class boxes (2026-10-28)

Plan written before the first lab result. The owner's scope: 4070 first. The rig keeps builds, bundles, speed, latency and
release gates. Rented Ada 12 GB boxes (RTX 4070 / 4070 Super, sm_89, the same kernels as the rig) run quality and
agent arms in parallel. No speed claim comes from a rented box.

## Setup

- Boxes: Vast.ai on-demand, `nvidia/cuda:12.4.1-devel-ubuntu22.04`. Rent and destroy log: `lab/rentals.jsonl`.
- Engine: upstream llama.cpp `39febd2ad` (the rig's `tinnin-engine` commit), built on each box for sm_89, `llama-server`
  only. Server flags are the rig's flags (`lab/box/run_shards.sh`).
- AppWorld: commit `42b5bcf`, Python 3.11, the rig venv's package versions (`lab/box/aw_requirements.txt`), data
  0.2.0, our model entries (`lab/box/aw_overlay`).
- Models: from HF, SHA-256 checked against the rig files (`lab/box/models.sha256`).
- One arm = 168 test_normal tasks in 24 shards (AppWorld `--num-processes 24 --process-index i`), 4 shards per box,
  one server slot per shard (65,536 tokens per slot, as on the rig). Task outputs come back to the rig;
  `tools/lab_eval.py` merges them and runs AppWorld's `evaluate_tasks` on the rig.

Check of the evaluate path (rig, before the boxes): the 12 A1-raw census tasks give 0 / 12 (raw server, no layer).

## L0: lab trust check (first lab arm)

L0 = the A1-layer arm (Q8_0, Gabu layer, same config) on the lab, while the rig runs the same arm with 4 slots.
Gate, fixed now: the lab is trusted for AppWorld arms if L0 TGC is within 5 points of the rig arm's TGC. If not, the
lab runs only repeats of rig arms until the cause is found (shard order, card, driver, slot count).

## Queued arms (written 14:55, before any lab result; they start on each box right after L0)

Same 32-shard split, same boxes (a, b, e, f) and shard numbers as L0, so each task runs on the same box in every arm.
Paired reading: per task, a rescue = fail in L0 and pass in the arm; a loss = the reverse.

- **L1: QAD-Q4_0 through the layer** (rule 1 only). Gate: TGC within 5 points of L0 = "no loss from QAD" (the 8 GB
  file can carry the agent work). Below that: QAD costs agent quality, and the 8 GB plan needs Q8_0 or Q6_K.
- **L2: Q8_0, rules 1 + 2** (`code_in_text_rescue,thinking_code_rescue`). Gate: rule 2 is adopted if rescues -
  losses >= 5 tasks and rescues >= 2 x losses. Also report how often rule 2 fired, and in how many rescued tasks the
  rescued step's code ran without an exception.

## Queue after L1 / L2

1. L1: QAD-Q4_0 through the layer (the 8 GB file). Gate: TGC within 5 points of L0 counts as "no loss from QAD".
2. Failure census on L0 (Bonsai classes: format, step cap, runaway thinking, empty reply, skill), then one layer rule
   per class with a two-sided unit check, one arm per rule.
3. Sampling and thinking arms (greedy; thinking off) only after 2, because serving fixes come first (Bonsai lesson).

## Log

- 16:40: L0 is behind plan (131 / 168 tasks started at 16:33; plan was 16:10). Box b runs at about half speed: its
  host is shared (load 34 on 80 cores), `llama-server` sits at 100 % of one CPU core, GPU 45 %, decode 27 tok/s per
  slot against 45 on box e. b finishes L0 (shards 24-31) alone; its queued L1 / L2 shards move to a new box h
  (RTX 4070, same shards 24-31, tags `L1-h`, `L2-h`). b's queue is empty, so the reaper takes b after L0 is pulled.
  The paired reading for shards 24-31 is then box b (L0) against box h (L1, L2). Sampling is not greedy, so the
  same-box pairing was never exact.
- Rig A1 (4 slots) is at 57 / 168 at 16:35; it ends near 22:00. The L0 gate waits for it.

## Results (23:50, AppWorld evaluate on the rig, 168 test_normal tasks)

| Arm | Where | TGC | SGC | Passes |
|---|---|---|---|---|
| A1 (rig): Q8_0 + Gabu layer, rule 1, 4 slots | rig 4070 | 16.1 | 3.6 | 27 / 168 |
| L0: the same arm | lab (a, b, e, f) | 18.5 (95 % 13.3-25.0) | 7.1 | 31 / 168 |
| L2: rules 1 + 2 | lab (h, i, j, k) | 21.0 | 5.4 | 35 / 167 |

- **L0 trust gate (within 5 points of the rig arm): PASS** (18.5 vs 16.1). Paired with A1: 15 tasks pass only on L0,
  11 only on A1. The lab is trusted for AppWorld arms.
- **L2 gate (rescues - losses >= 5 and rescues >= 2 x losses): FAIL** (22 rescues, 18 losses: net +4, ratio 1.2).
  Rule 2 is not adopted. Rule 2 fired 13 times (rule 1: 171). The pair-level churn (40 of 168 tasks flip between two
  runs of nearly the same arm) is the sampling noise floor: a single AppWorld arm cannot resolve a rule worth less
  than about 10 tasks. Next rule arms need repeats or greedy decoding.
- Bonsai on the same 168 tasks: 70.8 TGC. The LFM3-1.7B text head stays a fast worker, not the agent brain.
