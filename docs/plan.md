# Gabu plan (2026-10-28)

Concept (The owner, 2026-10-28): Liquid shows each LFM3 head near models 5-6x its size, but only on its own task (VL-2B
vision average 71.4 vs Gemma 4 12B 71.7 and GPT-5.6 Luna 73.4; the 1.7B text head beats Qwen3.5-9B on agent and tool
benchmarks; Omni-2B beats Qwen2.5-Omni-7B on audio-visual tasks; d1 makes typed decisions in one pass). Gabu does
not make a supermodel. It finds the task, puts the right specialist head on the GPU fast, and loses nothing on the
way: each head's specialist strength through one endpoint on a card where no single model of similar size can match
all of the specialties.

Win conditions (each measured, each with a gate before the run):
1. No loss in our serve: each head on its own task scores near Liquid's published number (BF16 reference), at the
   quant we serve. Liquid's numbers are vendor claims until we reproduce them.
2. The router picks right: accuracy and confusion on a labeled mixed request set, and the cost of a wrong pick.
3. The system beats a single model of similar size on the same card on that mixed set (best fitting generalist,
   e.g. Qwen3.5-9B Q4 / Gemma 4 E4B; Bonsai 2 27B on the text tasks).
Tasks with no specialist in the family (hard math, broad knowledge) are routed honestly, not claimed.

Principle (Silly Humans): the current best is a record, not a ceiling. Name the translation layer that leaves room,
invent what it left on the table, prove each step with receipts (measured both ways). Public "we beat X" claims pass
the Product Honesty Gate first.

## Where one large model leaves room (the translation layers)

| Layer | One large model today | What small heads can do | Evidence so far |
|---|---|---|---|
| Scheduler: one model per request | the same 27B weights answer every request | send each request to the specialist head (a d1 head decides, with calibrated probabilities, in one pass) | blog: d1-Omni routes voice requests; to measure |
| Flip cost | n/a (one model) | flip heads in ~0.06-0.09 s from pinned host memory instead of 0.85-1.5 s | F2, F5 (pinned copy 46-78 ms) |
| Test-time compute | 100 tok/s at 32k (Bonsai): one answer | 2B decodes at ~335 tok/s; decode is memory-bound, so N samples in one batch cost little more than one; pick with a checker (tests run, or a d1 head's probability) | F1 tg 335 tok/s; batch cost to measure |
| Context | 262k needs KV tiers on 12 GB | LFM3 has 6 global-attention layers: KV ~96 MiB per 8k at f16 (~3 GB at 256k, ~1.5 GB q8) | F5 log (KV 96 MiB at 8k) |
| Perception | text-only, or one large VLM | VL / Audio / Omni heads read the input; the text head reasons on their output | F1 (Omni image and audio answers) |
| Quantization | 1.75 bpw for 27B to fit | each 2B head can run at Q8 or Liquid's QAD-Q4_0 | Q1 compares QAD-Q4_0 and Q4_K_M |

## Phases

1. **Verify each specialist on our serve.** One cheap automatic benchmark per head (text: IFEval + BFCL sample +
   HumanEval Q1/Q2; VL: chart/document/OCR sample; Audio: LibriSpeech WER; Omni: OmniBench sample; d1: its public
   decision suite), at the served quant and at BF16, against Liquid's number. Text agent work: AppWorld on the
   Bonsai runner.
2. **Router + system arms.** d1 as router on a labeled mixed set; batched N-sample decode + checker; head chaining
   for images and audio. Then the mixed-workload duel against the best single model on the same card.
3. **Flip engine.** In-process head flip from pinned memory (target 0.15 s or less, floor ~0.06-0.09 s), with each
   head's state kept. Test upstream PR #20822 (router slot state) first.
4. **8 GB.** The same system on the RTX 2060 SUPER.

## Rig rules

One GPU job and one download at a time. Every server is started by our own script and stopped by its PID. No
leftover processes or temp folders after a run.

## Rules from the wiki (Bonsai / Mirai lessons, read 2026-10-28)

- **Floor first** (2026-10-07 Bonsai 8 GB Floor): measure the record on the same prompts and runner before any
  claim; the record serves (Bonsai 4070 / 2060) are the floor, at several depths (4k / 16k / 32k / 64k).
- **Gates before results** (Bonsai 8 GB first day, DECISIONS.md): each run's decision rule is written before it
  runs. This repo: the plan section of each research README.
- **Quality costs are stated with the speed claim** (Positions Over Drafting On 8 GB): a system arm that loses
  somewhere says so next to where it wins.
- **Product Honesty Gate**: "Gabu beats a 27B serve" only after an apples-to-apples A/B under the same GPU budget
  (same card, same prompts, same runner). "Six models loaded" is a process receipt, not a win.
- **Calibrated Honesty**: no invented scores; "floor pending" until measured; ties and losses are reported.
- **Request-sequence artifacts** (Bonsai 8 GB overnight 10-07): a sudden gain is checked against request order,
  warm caches and batching before it counts (also: a one-server depth table warms; fresh server per depth).

## The duel (The owner, 2026-10-28): Bonsai 2 27B serve vs Gabu, same query

The same query goes to both: Bonsai answers with its full patched serve; Gabu routes to the specialist head. Rules,
fixed before the run:
- One mixed query set, by category, weights declared in advance: vision (charts, documents, screens, photos, video),
  audio (speech, sounds, voice reply), typed decisions, tool calls / agent steps, code with tests, math, knowledge.
- Both get the exact same text and attachments. A system that cannot take an input (Bonsai: images, audio) scores
  that item in a separate "coverage" column, so coverage does not inflate the quality score on shared items.
- Scoring: automatic checker where one exists (tests, exact answers, WER, typed-answer match); open answers by a blind
  pairwise judge with both answer orders.
- Report per category (no single blended number), with latency and VRAM per answer.
Expectation before data (to be checked, not claimed): Gabu wins outright on vision / audio (coverage), likely big on
typed decisions, close on tool calls and tested code, loses on hard math / knowledge / deep reasoning; faster on all.
