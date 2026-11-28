# Agentic baseline: LFM3 heads in the agent harnesses that scored Bonsai (agent-20261028)

Plan written before the runs (2026-10-28). The owner's priority: agentic work first. Real users put one model on one 8/12 GB
card into a coding harness and want a day of real work. The record on this RTX 4070 is our Bonsai 2 27B serve.

## A1: AppWorld test_normal, 168 tasks (the run that gave Bonsai 70.8 %)

Same harness as Bonsai's AW2: AppWorld 0.2.0.dev0 from source at commit 42b5bcf (the last commit before the Bonsai
run, 2026-10-03; rebuilt in `C:\Users\owner\Projects\gabu-bench` because the old %TEMP% copy was cleaned),
`simplified_react_code_agent`, max 50 steps, seed 100, one pass, `appworld evaluate` TGC / SGC. Model entry
`gabu_local/lfm3-text-q8`: LFM3-1.7B Q8_0 on our engine, `-c 65536 -np 1`, Liquid's recommended sampling for
agents (temperature 0.1, top_k 50, top_p 1.0, repetition_penalty 1.1), thinking on (template default),
max_completion_tokens 32768. Then the same with QAD-Q4_0 (the 8 GB file).

Record: Bonsai 2 27B PTQ1_0 on this serve, TGC 70.8 % (119/168, 95 % CI 63.6-77.2), SGC 46.4 %, easy / medium /
hard 93.0 / 58.3 / 60.3, 1 wrong-format failure, 1 step-cap failure.

Reading, fixed before the run:
- This is the single text head, no Gabu system parts. It measures where a 1.7B head stands in a real agent loop.
- Report TGC with a 95 % interval, SGC, per difficulty, and the Bonsai failure census from the task logs: wrong
  format (tool-call text instead of code), step-cap exits, runaway thinking, empty replies.
- "Matches Bonsai" may be said only if the interval's lower bound is above 63.6 (Bonsai's lower bound). Anything
  below is the gap the system (big head + small heads, step checks, best-of-N with tests) must close, and the census
  says which serving-side fixes from the Bonsai layer apply first.

## A2: the long-exact-work suite, 37 runs per arm (Bonsai raw 17, behind the layer 28)

Plan written before the runs (2026-10-28 14:15). Suite and Bonsai layer from the public Bonsai repo at `aab6b50`
(`suite/run_suite.py`, default frozen plan S1, paired request by request; model code runs only in the WASI
sandbox). Runs on lab boxes (`lab/box/run_suite.sh`), LFM3-1.7B Q8_0, server flags as the rig, 2 slots.

- **A2-1:** raw vs the **Bonsai layer** in front of the same LFM3 server, the suite's frozen sampling profile
  (temperature 1.0, top_p 0.95, top_k 20, min_p 0.05: the conditions of Bonsai's record).
- **A2-2:** the same pair with Liquid's agent profile (temperature 0.1, top_k 50, top_p 1.0, min_p 0,
  repetition penalty 1.1).

Gates, fixed now:
- "The Bonsai layer helps LFM3": 4 or more rescues and 1 or fewer losses in the pair (Bonsai's own gate was 2-4
  rescues, 0-1 losses).
- "LFM3 + layer matches Bonsai + layer": 28/37 or more on S1. Within one run of a gate: rerun with fresh seeds
  before it counts (suite README rule).
- The profile pair (A2-1 vs A2-2) picks the profile for the next suite arms: the higher layer score, with ties
  going to Liquid's profile.
- Queued (15:05, before any A2 result): **A2-1b / A2-2b**, the same two arms on a second seed set S2
  (`lab/box/suite_plan_s2.json`: coding seeds 5-8, computation 4-6, workspace 3-4), so each profile gets 74 pairs as
  Bonsai's record did (S1 + S2). The gates above apply to the pooled 74 pairs too (Bonsai pooled: raw 34/74, layer
  57/74).


### A1 amendment (2026-10-28 12:20, after the smoke task, before any scored run)

Smoke task 3d9a636_1 (raw Q8_0): the head reasons correctly ("show venmo's APIs, then the friends API") but all 50
replies put the code in LFM3 tool-call syntax (`<tool_call><function=CODE</parameter></function></tool_call>`)
although the client offers no tools and the prompt's examples use ```python blocks. The agent finds no code and the
task ends at the step cap. This is the Bonsai "wrong format" class (Bonsai AW2: 1 such failure; the stock fork: 16).

Arms, fixed now:
- **A1-raw (census):** the first 12 test_normal tasks, raw server. Count replies with tool-call syntax and no code
  block, step-cap exits, and passes. Purpose: measure the class and catalog its variants.
- **A1-layer (scored):** all 168 tasks through `tools/gabu_layer.py`, rule `code_in_text_rescue`: only when the
  request has no tools and the conversation already carries ```python blocks, and the reply has tool-call syntax and
  no ```python block, the code inside the tool call is moved into one ```python block. Every firing is logged.
  Unit check both ways: it rewrites the two LFM3 forms and leaves fenced code, plain text, and tool-offering
  requests alone. This arm is the number compared with Bonsai's 70.8 % (same gate as above).

### A1-raw result (census, 12 tasks, 12:14-13:06)

Data: `data/a1b_raw_census.jsonl` (one row per task, from each task's `lm_calls.jsonl`). Pass / fail is not yet
evaluated (the census is about format).

| Measure (visible reply only, the part the agent reads) | Count |
|---|---|
| Model calls | 533 |
| Replies with a ```python block | 139 (26 %) |
| Replies with tool-call syntax and no ```python block (the agent finds no code) | 342 (64 %) |
| Prose replies with no code | 49 (43 in one task) |
| Empty replies | 3 |
| Replies with no code whose thinking has a ```python block | 191 |
| Tasks with one or more tool-call replies | 11 / 12 |
| Tasks that end at the 50-step cap | 8 / 12 |
| Tasks passed (AppWorld evaluate, run on the rig with `tools/lab_eval.py`) | 0 / 12 |

Correction (14:40): the first version of this table (commit 3334a98) searched the whole reply record, thinking
included, and gave 155 tool-call replies. The agent reads only the visible reply. The table above counts that.

Second finding: in 191 replies with no code, the thinking has a ```python block. The head writes the code in its
thinking and then puts a tool call (or prose) in the reply. Candidate rule 2 (not in the running arm): when the reply
has no usable code and the thinking ends with a ```python block, use that block. It needs its own arm, because a
thinking draft can be a wrong or early version.

Variants seen: the two forms the rule handles (`<function=CODE</parameter>` and
`<function=NAME><parameter=P>VALUE</parameter>`). The rate changes much per task (0 to 46 of 50 replies). In
task 325d6ec_1 the head logged in with an invented password (`dummy_spotify_pass`), got 401, and then wrote
43 prose replies that explain why it cannot continue. That is a skill failure (it did not read the supervisor
app's passwords), not a format failure. The layer does not change it.

Notes from the first layer tasks (no change to the running arm; candidates for the next layer version):
- With the rescue, the conversation history carries ```python blocks, and the head then writes fewer tool calls
  (3 firings in the first 72 calls, against 29 % raw).
- Firing 1 lost part of the call: `<function=print><parameter=apis>api_docs.show_app_descriptions()` became
  `api_docs.show_app_descriptions()`. The correct code is `print(apis.api_docs.show_app_descriptions())`.
  Candidate rule 1b: when the function name is a callable and the value does not start with a call, rebuild
  `NAME(PARAM.VALUE)`. Check both ways before use.
- Cost: the first 3 layer tasks took about 23 minutes and up to 162k completion tokens per task (thinking up to
  9.4k tokens per step). At this rate the 168 tasks take about 20 hours.

### A1-layer restart (13:45, before any task was scored)

The first layer start (13:06) was stopped after 3 tasks (no evaluation run, outputs deleted; its rule log is in
`data/a1b_aborted/`). Reason: speed only. One request at a time takes about 20 hours for 168 tasks. The new start
uses 4 server slots (`-np 4`, 65,536 tokens per slot, as before) and 4 AppWorld processes. Model, sampling, seed,
step cap and rule are the same. The rule is not changed: the raw replies show 575 tool-call blocks, all in the two
forms that the rule handles, or with no code; the one lossy rewrite (rule 1b above) is a single case. 4 slots in a
batch can change the numbers a little against `-np 1` (other float order); the Bonsai record ran with one slot.

## Early read 17:10 (partial; the gates wait for full arms)

- L0 (lab, Q8_0 + layer, 8 slots, Linux): 30 / 123 finished tasks, TGC 24.4 % (95 % CI 17.7-32.7). Unfinished tasks
  are the long ones (more likely fails), so the full arm is likely lower.
- Rig A1 (same arm, 4 slots, Windows): 8 / 63 finished tasks, TGC 12.7 % (6.6-23.1).
- Same 46 tasks in both: rig 6, lab 13; 35 agree, 9 lab-only, 2 rig-only (McNemar p ~ 0.07). Same config file,
  same server flags. The lab-only passes show no Windows error; the rig runs end in different paths, 2 of them at the
  50-step cap with 41-47 exceptions. Reading: one run per task is noisy for this head; arms need repeats.
- Routing ceiling against Mirai S (per-task receipt 149 / 168 = 88.7 %): over the 140 tasks LFM3 has run, LFM3 passes
  34 (best of 1-2 runs), Mirai passes 127. Of the 13 tasks Mirai fails, LFM3 passes 1. Of LFM3's 34 passes, 33 are
  also Mirai passes. On agent work the text head is a subset of the big model: routing tasks to it can save time, not
  add quality.
- A2-1 suite (box g, 23 / 37 pairs): raw 2 / 23, Bonsai layer 9 / 23 (computation 9 / 11, coding 0 / 12).

## A2-1 result (S1, frozen profile, box g = dedicated 4070 Ti, finished 18:03)

| family | raw | Bonsai layer | Bonsai record (raw / layer) |
|---|---|---|---|
| computation | 4 / 15 | 11 / 15 | |
| workspace | 4 / 10 | 4 / 10 | |
| coding | 0 / 12 | 0 / 12 | |
| total | 8 / 37 | 15 / 37 | 17 / 37 / 28 / 37 |

Paired: 9 rescues, 2 losses (knapsack seed, weblog seed). Completion tokens: raw 1.22 M, layer 0.97 M.

Gates (written 15:05):
- "The Bonsai layer helps LFM3" (4+ rescues, 1 or fewer losses): **FAIL by the letter** (9 rescues, 2 losses). The net
  gain is +7 tasks, all in computation. A2-1b (S2 seeds, queued on g) decides; it is not counted as a pass until then.
- "LFM3 + layer matches Bonsai + layer" (28 / 37): **FAIL** (15 / 37). The gap is coding (0 / 12) and the hard workspace
  tasks (dedupeH, invoiceH, ledgerH: 0 / 6 on both arms).

## A2-2 result (S1, Liquid's agent profile, box n = dedicated 4070 Ti, finished 20:50)

| family | raw | Bonsai layer | A2-1 (frozen profile) raw / layer |
|---|---|---|---|
| computation | 4 / 15 | 14 / 15 | 4 / 15 / 11 / 15 |
| workspace | 3 / 10 | 4 / 10 | 4 / 10 / 4 / 10 |
| coding | 0 / 12 | 0 / 12 | 0 / 12 / 0 / 12 |
| total | 7 / 37 | 18 / 37 | 8 / 37 / 15 / 37 |

Paired: 11 rescues, 0 losses. Completion tokens: raw 1.29 M, layer 0.98 M.

Gates (written 15:05):
- "The Bonsai layer helps LFM3" (4+ rescues, 1 or fewer losses): **PASS** (11 rescues, 0 losses).
- "LFM3 + layer matches Bonsai + layer" (28 / 37): **FAIL** (18 / 37). The gap is the same as A2-1: coding 0 / 12
  and the hard workspace tasks (dedupeH, invoiceH, ledgerH: 0 / 6 on both arms).
- Profile choice: Liquid's profile (layer 18 / 37 against 15 / 37). The next suite arms use it. A2-2b (S2, box l)
  completes the pooled 74 pairs for this profile.

Reading: the layer turns LFM3-1.7B computation from 4 / 15 to 14 / 15. It does not give the small head coding or the
hard workspace tasks. Bonsai + layer passes 28 / 37 on the same plan, so the dense model stays the agent brain.

## A2-1b result (S2 seeds, frozen profile, box g = dedicated 4070 Ti, finished 21:05)

Raw 5 / 37, Bonsai layer 15 / 37 (computation 12 / 15, workspace 3 / 10, coding 0 / 12). Paired: 10 rescues, 0 losses.
Completion tokens: raw 1.14 M, layer 0.89 M.

Pooled frozen profile (A2-1 + A2-1b, 74 pairs): raw 13 / 74, layer 30 / 74, 19 rescues, 2 losses (Bonsai pooled: raw
34 / 74, layer 57 / 74).
- "The layer helps LFM3" on the pooled pairs (4+ rescues, 1 or fewer losses): **FAIL by the letter** (2 losses, both in
  A2-1). Net +17 tasks. The S2 half alone passes (10 / 0).
- "Matches Bonsai + layer": **FAIL** (30 / 74 against 57 / 74).
- The Liquid-profile pool (A2-2 + A2-2b) decides the profile result; A2-2b runs on box l.

## A2-2b result and the pooled verdict (S2 seeds, Liquid's profile, box l = dedicated 4070, finished 01:30 10-29)

A2-2b: raw 8 / 37, Bonsai layer 17 / 37 (computation 13 / 15, workspace 4 / 10, coding 0 / 12). Paired: 10 rescues,
1 loss (sales). Completion tokens: raw 1.19 M, layer 1.06 M.

| Profile (74 pairs, S1 + S2) | raw | layer | rescues / losses | "helps" (4+ / 1 or fewer) | "matches Bonsai" (57 / 74) |
|---|---|---|---|---|---|
| frozen (A2-1 + A2-1b) | 13 / 74 | 30 / 74 | 19 / 2 | FAIL by the letter | FAIL |
| **Liquid's (A2-2 + A2-2b)** | 15 / 74 | **35 / 74** | 21 / 1 | **PASS** | **FAIL** |
| Bonsai record | 34 / 74 | 57 / 74 | | | |

- Profile choice (written 15:05): Liquid's profile (35 > 30). The next LFM3 suite arms use it.
- Verdict: the Bonsai layer more than doubles LFM3-1.7B on long exact work (15 -> 35 of 74), all of it computation
  and easy workspace tasks. Coding stays 0 / 24 and the hard workspace tasks 0 / 12 in every arm. With AppWorld
  (LFM3 + layer 16.1-21.0 TGC against Bonsai 70.8), the small text head is a fast worker for computation, not the
  agent brain. In Gabu the dense model keeps agent and coding work.
