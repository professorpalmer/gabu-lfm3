# Specialists: does each head keep Liquid's score through our serve? (spec-20261028)

Plan written before the runs (2026-10-28). Win condition 1 of `docs/plan.md`: each head, on its own task, scores near
Liquid's published number at the quant we serve. Liquid's numbers are vendor claims until we reproduce them.

## Liquid's reference numbers and setup

- VL: 62 benchmarks, `data/liquid_vl_benchmarks.json` (from the model card): vLLM 0.27.1, BF16, reasoning on (a
  second column with thinking off), sampling `temperature 0.1, top_p 1.0, top_k 50, repetition_penalty 1.1`.
- Text: sampling `temperature 0.1, top_k 50, repetition_penalty 1.1` for chat / tools / agents / coding;
  `temperature 1.0, top_p 0.95, top_k 20` for math. The card says: not for agentic coding or complex multi-step
  reasoning (routing note).
- Omni: non-reasoning; greedy for text. Audio: text answers can think (`<think>` prefill). d1: one forward pass,
  no sampling (in llama.cpp: `/v1/systemone`).

## S1: VL head (first)

Benchmarks with automatic scoring and public data; random sample with a fixed seed where the set is large:

| Benchmark | Liquid, think | Liquid, no think | Our sample | Score |
|---|---|---|---|---|
| ChartQA (test) | 92.7 | 81.4 | 300 | relaxed accuracy (5 % numeric tolerance) |
| CountBenchQA | 93.0 | 86.4 | all (~490) | exact count |
| POPE | 88.7 | 86.2 | 500 | yes/no accuracy |
| RealWorldQA | 79.3 | 73.1 | all (765) | multiple choice |
| MMStar | 74.4 | 62.2 | 300 | multiple choice |

Arms: Q4_K_M (served today) with thinking on and off; Q8_0 on the benchmarks where Q4 drops (our own conversion
from the BF16 weights if Liquid has no Q8 VL file). Server: our engine, `-c 16384 -np 4`, Liquid's sampling.

Gate: a head "keeps" its score if our think arm is within 3 points of Liquid's think number on the sample (sample
noise at n=300 is about +-2.5 points at 85 %). A drop of more than 3 points is a finding: we test whether it is the
quant (Q8 / BF16 arm), the prompt / scorer, or the engine, before any claim.

Order on the GPU: after Q1 (HumanEval, running), before Q2.
