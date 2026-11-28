# Fleet wishlist

Work that wants many 12 GB Ada boxes at once. Written during solo runs on the rig; we spin boxes up together and run
it. Each line: what, why, size (box-hours), tier (gate = dedicated, for time-limited scoring; any = untimed).

## Open

- **AppWorld rule arms with repeats** (gate, ~4 boxes x 4 h per repeat). L2 showed 40 of 168 tasks flip between two
  runs of nearly the same arm: one arm cannot resolve a rule worth under ~10 tasks. Each rule arm needs 3 repeats
  (or greedy decoding, if greedy is first shown not to cost TGC). Candidates: failure-census rules (format, step cap,
  runaway thinking, empty reply).
- **L1: QAD-Q4_0 through the layer** (gate, 4 boxes x 4 h). The 8 GB file on agent work; dropped 10-28 for the
  dense / specialist study. Pairs with L0 (18.5).
- **A2 on Liquid's profile, third seed set** (gate, 1 box x 4 h), if A2-2 + A2-2b land within one task of a gate.
- **V2 repeat for the close calls** (any, ~6 boxes x 3 h): any dense-vs-Gabu benchmark that lands within 1.5 points
  gets a second full run of both arms (sampling noise check).

## Done

- 10-28: V1 (four VL files), A1-ASR, V2 dense arms (Gemma 4 12B, Qwen3.5 9B / 4B), L0, L2, A2-1, A2-1b, A2-2, A2-2b.
