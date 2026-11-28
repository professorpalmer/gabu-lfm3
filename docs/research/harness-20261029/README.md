# R: real repo work in Marionette, 12 GB card (plan written 13:20 10-29, before any run)

The owner: "harness use is the only thing that matters to anyone. benchmarks are bullshit." The driver-eval ladder (M3 /
M-LFM) is saturated: Bonsai 27B and LFM3-1.7B tie at v2 100 % / s4 81.7 %. This study puts each model in the
pilot seat of Marionette's real conversational loop (`ConversationalSession.send`, the same path the app uses:
read_file / write_file / edit / run_command / list_dir, Marionette's own prompts, compaction and guards) on real
repo work, and grades the repo, not the words.

## Tasks (`tools/mtasks_spec.json`, `tools/mtasks.py`)

11 seeded bugs in three real Python libraries (git clones, `data/mtasks/src`): more-itertools (5 tasks, `more.py`
is 5,644 lines, so reading it takes the session deep), toolz (3), tomli (3). Each prompt is a user-style issue:
the symptom and a repro, never the file or the line. `mtasks.py validate`: every pristine library passes its own
suite (toolz `test_has_version` needs an installed dist and is excluded), every seeded bug fails it (1-25
failures). PASS for a task = the library's full suite passes after the session AND no test file or conftest
changed (diff against the baseline commit, plus untracked files).

## Runner (`tools/mar_task.py`)

Marionette's own `build_pilot` builds the pilot from a saved local external (vendor llama.cpp, so the PR #649 rule
sends `code_interpreter: false`). `python` on PATH is the task venv. One user message per task; the session runs
until the pilot yields. Wall cap 1800 s. Dangerous-command approvals are not clicked (recorded; same for every arm).

## Arms

- **B**: Bonsai 27B, 12 GB product launcher as shipped (layer :8080, 262k window).
- **L**: LFM3-1.7B Q8_0 alone on plain llama-server (Liquid sampling, -c 65536), the "small head as the whole
  harness model" case.
- **H** (after B and L, design depends on where B spends its time): Bonsai pilot + an LFM3 head for a side role.

## Gates (written before the runs)

- R0 (validity): every arm has 0 runner errors on at least 10 of 11 tasks; a runner error is not a model fail.
- R1 (quality): an arm "keeps quality" vs B if it passes >= B's passes minus 1 (11 tasks, one run each; a 1-task
  difference is noise until repeated).
- R2 (time): a hydra arm "saves time" only if the median wall time over tasks both arms pass drops >= 20 %.
- The hydra concept beats raw Bonsai in harness use only if an H arm meets R1 AND R2, or passes >= B + 2.

## Smoke (13:53-13:56, `tz-topk`, arm B)

- Run 1: invalid (runner set the key on the wrong env var; the layer answered 401 before any model call). Fixed: the
  runner sets the key on the env var the built pilot names.
- Run 2: PASS in 128.8 s, 23 actions. The fix was in at 22 s (search_files -> read_file -> edit_file). The other
  ~100 s went to verification, then to the pre-existing `test_has_version` failure: Bonsai ran `ensurepip` and
  `pip install -e .` into the shared task venv. Fixed: every session gets its own fresh venv (uv, pytest only); the
  grade runs in the clean shared venv. Marionette reports a 96k context limit for this local endpoint.

## R-B and R-L results, easy tier (13:57-14:26 B, 14:26-15:05 L; one run per task, 0 runner errors)

| task | B pass | B s | L pass | L s |
|---|---|---|---|---|
| mi-distribute | yes | 135 | yes | 38 |
| mi-mark-ends | yes | 55 | yes | 36 |
| mi-padded | yes | 219 | yes | 112 |
| mi-split-at | yes | 147 | yes | 319 |
| mi-windowed | yes | 452 | **no** (no edit) | 179 |
| tl-hex | yes | 200 | yes | 33 |
| tl-micros | yes | 104 | yes | 23 |
| tl-offset | yes | 89 | yes | 60 |
| tz-frequencies | yes | 89 | yes | 24 |
| tz-interpose | yes | 123 | yes | 542 |
| tz-topk | yes | 70 | yes | 28 |

- R0 PASS both arms (11/11 valid). Every L pass is a source fix in the right file (checked: no test, config or
  conftest change).
- B 11/11, L 10/11 -> L keeps quality by R1 (>= B - 1). L failed `mi-windowed`: it read more.py and the tests,
  ran the suite, then stopped without an edit.
- Time: median over the 10 tasks both pass, B 114 s, L 37 s (-68 %). Total over 11, B 1682 s, L 1392 s (-17 %):
  L has fat tails (542 s, 319 s; long loops of reads and test runs).
- Cascade computed from the two arms (L first; on an L fail a fresh B session; 3 s switch): 11/11, median 38 s,
  total 1847 s (+10 % vs B: the windowed fail costs L 179 s + B 452 s). With an L time cap of 120 s then
  escalation (cap chosen after seeing the data, so a hypothesis, not a result): total 1445 s (-14 %), 11/11.
- Reading: on single-bug fixes the small head is close to the 27B brain in the real harness and 3x faster in the
  median. The easy tier is near ceiling for both, so the hard tier (multi-bug suite-red, features with hidden
  tests) decides. The cap and the cascade need a live run before any claim.

## Hard tier, single turn (R-B-hard 14:55-15:28, R-L-hard 15:28-15:38; no continues)

| task | B pass | B s | B hit budget | L pass | L s | L hit budget |
|---|---|---|---|---|---|---|
| h-mi-red | no | 283 | yes | no | 93 | yes |
| h-tz-red | no | 143 | yes | no | 78 | yes |
| h-tl-red | no | 462 | yes | no | 61 | yes |
| f-tz-deepmerge | no | 319 | yes | no | 101 | yes |
| f-mi-weight | no | 250 | yes | no | 36 | yes |
| f-tl-parseint | yes | 388 | yes | no | 55 | yes |

- B 1/6 (f-tl-parseint, the deepest feature), L 0/6. All 12 sessions hit Marionette's per-turn tool budget (25
  calls; the pilot then writes a hand-off and asks the user to continue). So the single-turn number mostly measures
  "lands the work inside 25 calls", which is not how a person uses the harness: they type "continue".
- How each spends the budget: B finds the bugs (in h-mi-red and h-tz-red it names all 3 correctly) and is cut off
  before or during the edits. L pages through the big file in small `read_file` windows (13 reads of more.py in a
  row in f-mi-weight, 10 of _parser.py in f-tl-parseint) and reaches the cap in 36-101 s with no edit.
- One grader bug: pytest output for tomli has UTF-8 bytes; the grade decoded with cp1252 and crashed for
  B h-tl-red (the session itself had ended). Fixed (utf-8, errors=replace); h-tl-red regraded offline from the
  kept repo (`grade.json`).
- Next (queued, runs now): the same 6 tasks with `--continues 3` (the runner sends "Continue." when a turn ends on
  the budget, at most 3 times), wall cap 2400 s, both arms. That is the harness number.

## Hard tier with continues (R-B-hard-c3 15:39-16:44, R-L-hard-c3 16:44-17:20; `--continues 3`, cap 2400 s)

| task | B pass | B s | B actions | B turns | L pass | L s | L actions | L turns | L edited source |
|---|---|---|---|---|---|---|---|---|---|
| h-mi-red | yes | 443 | 32 | 2 | no | 216 | 16 | 4 | none |
| h-tz-red | yes | 782 | 58 | 3 | no | 424 | 38 | 3 | dicttoolz.py, itertoolz.py |
| h-tl-red | yes | 867 | 72 | 4 | no | 59 | 27 | 2 | none |
| f-tz-deepmerge | yes | 400 | 36 | 2 | no | 111 | 24 | 1 | curried/exceptions.py, dicttoolz.py |
| f-mi-weight | yes | 912 | 62 | 3 | no | 117 | 29 | 4 | none |
| f-tl-parseint | yes | 697 | 78 | 3 | no | 178 | 33 | 3 | none |

- B 6/6 (both suite-red classes and all three features, hidden tests included), 400-912 s, 2-4 user turns.
- L 0/6. After the first turn hits the budget, L answers "Continue." with a one-step reply and no tool call: it
  still thinks the budget is spent and tells the user to make the edit by hand ("You're one edit away ... please do
  the following"). Marionette resets the budget per turn (B used 72 calls over 4 turns). On 4 of 6 L never edited
  a source file.

## Verdict on the hydra (text head) in harness use (17 tasks, one run each)

| plan | pass | total s | vs B |
|---|---|---|---|
| B alone (Bonsai 27B, 12 GB product) | 17/17 | 5784 | - |
| L alone (LFM3-1.7B) | 10/17 | 2498 | -57 % time, -7 tasks |
| cascade: L first, B on a fail (3 s switch) | 17/17 | ~7073 | +22 % |
| ideal router: easy -> L, hard -> B | 16/17 | 5494 | -5 % |

- No plan meets the hydra gate (R1 AND >= 20 % time cut, or B + 2 passes). The time the head saves on one-bug fixes
  (median 37 s vs 114 s) is small against the multi-step work where only the brain succeeds; a cascade pays for
  every head failure in full.
- Decision: in Marionette the 12 GB product is Bonsai alone. The LFM3 text head is not a harness pilot and not a
  worth-it cascade stage. With H2 (vision tie, Bonsai's own projector on CPU = 0 VRAM), the only open head role is
  a sense the brain lacks (ears: Omni), when Marionette gets audio. The lease stays on its branch for that.
- Not tested and worth noting: LFM3's failure is a harness-reading failure (budget belief, small read windows), so
  a tuned small-model prompt could change L; that is "make LFM3 a better pilot", not the hydra question.

## D: one long session at depth (plan written 17:40, before the run)

The owner's question was whether the 12 GB system works "at meaningful agentic context lengths". Every R session above
was a fresh session (30-60k tokens at the end). D puts 6 issues in ONE Marionette session on one repo that holds all
6 bugs (more-itertools: windowed, split_at, padded, distribute, mark_ends + the batched_by_weight feature with
hidden tests), sent in order, `--continues 3` per issue, wall cap 5400 s. The runner now probes the endpoint like
the app does and stores its context window (the R runs had no probe, so Marionette budgeted for its 96k default;
none of them came near it). After each issue: time, actions, Marionette's context count, compactions, and how much
of the visible suite is still red.

- D1 (works at depth): the final grade passes (full suite + hidden tests) AND the session reaches >= 100k tokens of
  context at some checkpoint without a server error.
- D2 (no decay): the per-issue time for issues 4-6 is within 2x the fresh-session time for the same tasks (R-B,
  R-B-hard-c3), so depth does not make the brain unusably slow on 12 GB.

### D run 1: invalid (17:41-17:58, kept as `data/R-B-chain-96k-partial`)

After issue 1 (mi-windowed: 931 s, 63 actions, 3 turns, 8 tests still red) Marionette reported a 96,000 limit at
79k tokens. Cause: the runner builds `HarnessConfig(...)` directly, and a constructed config pins
`max_context_tokens=96000` (`max_context_tokens_pinned=True`, the test-fixture path). The app uses `from_env()`,
which leaves the window to the stored probe (the Bonsai layer reports `n_ctx` 262144; Marionette's probe reads it).
Fixed (`cfg.max_context_tokens_pinned = False`); run stopped by PID, D restarted.

Effect on R: every R session ran with the 96k pin. Max context per arm: B 54k, B-hard 56k, B-hard-c3 80k (1
history compaction, task still passed), L 68k, L-hard 37k, L-hard-c3 49k. L never came near the cap, so its fails
are not a window effect; B passed everything under the pin. The R verdict stands.

## M arm: Mirai S in the same harness (plan written 19:05, before the run; the owner: "go ahead and run it")

Mirai S as users get it: the public bundle 20261026 (engine `2c49257ea`) extracted to a clean folder
(`C:\Users\owner\Projects\mirai-release-root`; models and layer runtime are junctions to the serve repo), its own
launcher (layer :8080, 262k tiered window, MTP), its own generated key, stopped with its `tooling\stop.ps1`
(the launcher restarts a server that exits). Same runner, tasks and settings as B: easy tier with no continues
(R-M), hard tier with `--continues 3`, cap 2400 s (R-M-hard-c3). Starts when D ends.

- Reading (not a gate; one run per task): M vs B on passes (17 tasks) and on median and total time. A pass
  difference of 1 is noise; time differences under 8 % are noise (feedback: A/B noise ~5 %).

### D run 2 result (17:27-18:58, `data/R-B-chain`; window 262,144 from the probe)

| issue | task | s | actions | turns | context after | suite red after |
|---|---|---|---|---|---|---|
| 1 | mi-windowed | 660 | 39 | 2 | 71k | 8 |
| 2 | mi-split-at | 437 | 14 | 1 | 91k | 5 |
| 3 | mi-padded | 706 | 23 | 1 | 118k | 4 |
| 4 | mi-distribute | 440 | 12 | 1 | 125k | 3 |
| 5 | mi-mark-ends | 533 | 15 | 1 | 137k | 0 |
| 6 | f-mi-weight | (to the cap) | | | 194k at the end | |

- D1 PASS: the final grade passes (full suite + hidden batched_by_weight tests) in one session of 150 actions, at
  194k tokens, 0 history compactions, 0 server errors. The 5400 s cap hit during issue 6 after the feature was
  written (the session was re-checking it), so issue 6 has no checkpoint.
- D2 FAIL: issues 4-5 took 440 and 533 s against 135 and 55 s fresh (3.3x and 9.7x).
- Cause of most of the slowdown (server log, `launcher.log.err`): 12 FULL re-prefills of the whole conversation,
  in pairs, at 67k, 88k, 114k, 122k, 133k and 180-182k tokens, 75-322 s each = ~2,400 s of 5,431 s (44 %).
  Decode itself held 44-87 tok/s. Each pair starts at a new user message: the first request of the turn, then
  the request after the turn's first tool result.
- Root cause, shown GPU-free (`tools/prefix_probe.py`: a scripted fake OpenAI server under Marionette's real send
  loop, every request body diffed against the one before): Marionette's stale-read elision
  (`_elide_stale_reads`, applied to every outgoing request) replaces an EARLIER read of a file with a pointer
  ("[earlier read of a.py elided to save tokens ...]") as soon as the file is read again. That rewrites a message
  deep in the prompt. Bonsai and Mirai (Qwen3.5-family GDN, recurrent layers) cannot reuse a partial prefix, so the
  server reads the whole conversation again; a cloud prefix cache loses everything after that message too. The
  probe with 3 user turns: requests 4 and 6 change message 3 / 7 (the earlier read). The other half of each pair
  in D is the same mechanism on a second re-read.
- Fix (Marionette, branch `fix/append-only-keeps-reads`): `_wire_history` skips the elision when append-only
  context is on (Marionette's own prefix-cache mode, auto-on for local hosts and agentic cloud backends; it keeps
  the system prefix stable but did not cover this rewrite). Probe after the fix: every request extends the one
  before. A D rerun on the fixed branch is the receipt for the time.

### M run 1: invalid (18:59-19:25, kept as `data/R-M-invalid-mixed-code`)

The runner imports Marionette from the worktree `wt-marionette-eval`. At 19:02:45 that worktree moved to newer `dev`
and then got the elision fix (D root cause), while M was running: mi-windowed and mi-split-at ran on the R code
(`d79de7a3`), later tasks on other code. Stopped by PID. The battery now runs from its own frozen checkout
`C:\Users\owner\Projects\wt-marionette-bench` (detached at `d79de7a3`, own venv, puppetmaster-ai 1.48.0); M restarted
from the first task. LESSON: a benchmark imports its harness from a checkout nobody develops in.

### The fix shipped and the receipt is queued (19:45)

- Marionette PR #651 merged into `dev` (`aa54e949`): append-only keeps earlier reads on the wire. Two-sided proof by the probe
  (rewrite before, extends after); 205 related tests pass; full suite no new failures (21 of 23 fail on clean dev
  too; the other 2 are a flaky file that fails on dev 3/3).
- Frozen checkout for it: `C:\Users\owner\Projects\wt-marionette-bench-fix` (detached `aa54e949`, own venv);
  `mt_rig.ps1 -Harness` picks the checkout (default stays the R code, `wt-marionette-bench`).
- Queued after R-M-hard-c3: D on the fixed harness for B (`R-B-chain-fix`, the receipt against R-B-chain: same 6
  issues, same caps) and for M (`R-M-chain-fix`). Reading rule: the fix pays if B's full re-prefills drop to ~0 and
  the session time drops by >= 20 % with the final grade still PASS.

## M result (R-M 19:32-19:55, R-M-hard-c3 19:55-20:30; frozen harness d79de7a3; public bundle 20261026)

| task | M pass | M s | M actions | B s | B actions |
|---|---|---|---|---|---|
| mi-distribute | yes | 38 | 7 | 135 | 20 |
| mi-mark-ends | yes | 56 | 11 | 55 | 10 |
| mi-padded | yes | 47 | 11 | 219 | 22 |
| mi-split-at | yes | 73 | 13 | 147 | 23 |
| mi-windowed | yes | 276 | 20 | 452 | 14 |
| tl-hex | yes | 47 | 9 | 200 | 26 |
| tl-micros | yes | 42 | 8 | 104 | 23 |
| tl-offset | yes | 48 | 13 | 89 | 17 |
| tz-frequencies | yes | 22 | 7 | 89 | 17 |
| tz-interpose | yes | 257 | 26 | 123 | 16 |
| tz-topk | yes | 34 | 5 | 70 | 11 |
| f-mi-weight | yes | 459 | 69 | 912 | 62 |
| f-tl-parseint | yes | 408 | 59 | 697 | 78 |
| f-tz-deepmerge | yes | 86 | 20 | 400 | 36 |
| h-mi-red | yes | 228 | 23 | 443 | 32 |
| h-tl-red | yes | 147 | 27 | 867 | 72 |
| h-tz-red | yes | 340 | 29 | 782 | 58 |

M pass 17/17, total 2608 s, median 73 s; B total 5784 s, median 200 s
actions M 357 B 537

- M 17/17 = B 17/17, in 55 % less time and with fewer steps: per task it reads less and finishes in one turn
  far more often. Bonsai 27B and Mirai S are both Qwen3.8-27B quants (The owner 10-29: Bonsai ternary ~1.72 bpw, Mirai S
  trellis 2.4 bpw + QAT), so the difference is bits + method, not the base model.
- One run per task; per-task times vary up to ~5x between runs (M mi-windowed 53 s in the invalid run, 276 s here),
  so read totals, not single rows.
- Verdict for Marionette on 12 GB at these session lengths (fresh sessions, 30-80k tokens): Mirai S is the best
  pilot tested. Depth (D) for M is the next receipt (R-M-chain-fix, on the fixed harness), because M's VRAM line is
  ~58k positions vs B's ~111k.

### Second re-read cause: the hidden auto-distill call (21:10)

- R-B-chain-fix (#651 in) still had 11 full re-reads at 75-96k (87-123 s each, ~1,200 s), about one per user turn.
- `tools/prefix_probe.py --mix real` (per turn: search_files, the 5.6k-line read, pytest, edit, read, pytest; 3
  turns; fixed harness) found it: after a turn ends, Marionette's background auto-distill sends a 2-message
  request with its own system prompt ("You distill a completed investigation into a REUSABLE skill ..."). On a
  one-slot local host that request takes the conversation's slot; the next turn shares no prefix and reads the
  whole conversation again (and the distill itself prefills the digest).
- Fix: Marionette PR #652 merged (`214005cb`): local pilots skip the hidden auto-distill (same rule as the
  compaction summarizer); `HARNESS_LOCAL_AUTO_DISTILL=1` opts back in; manual distill unchanged. Probe: 21 of 21
  requests extend the one before; with the opt-in the distill call is back at request 15. 230 distill/wiki tests
  pass, full suite no new failures.
- Queued: D on a checkout with both fixes (`wt-marionette-bench-fix2`, `214005cb`): R-B-chain-fix2 and
  R-M-chain-fix2, after R-M-chain-fix. R-*-chain-fix = #651 only.

### R-B-chain-fix result (#651 only; 19:53-20:46)

| issue | s | actions | turns | context after |
|---|---|---|---|---|
| 1 | 928 | 52 | 3 | 80k (suite already green: B fixed all 5 bugs here) |
| 2 | 120 | 5 | 1 | 86k |
| 3 | 160 | 4 | 1 | 91k |
| 4 | 288 | 7 | 1 | 94k |
| 5 | 404 | 7 | 1 | 97k |
| 6 | 1249 | 30 | 2 | 122k |

PASS (full suite + hidden tests), 3,149 s, 105 actions, 0 compactions (run 2 before the fix: 5,431 s to the cap, 150
actions, 194k). Server: 14 full re-reads at 75-114k (87-159 s each), prefill 1,794 s = 57 % of the session; decode
96k tokens at 80.8 tok/s. The re-reads are the auto-distill (fixed in #652). Not a clean A/B for #651: the session
took a different path (all bugs on issue 1, a smaller context); the both-fix runs are the measure.

### R-M-chain-fix result (Mirai S, #651 only; 20:47-21:12)

| issue | s | actions | turns | context after | suite red after |
|---|---|---|---|---|---|
| 1 | 273 | 32 | 2 | 34k | 8 |
| 2 | 99 | 8 | 1 | 38k | 5 |
| 3 | 123 | 8 | 1 | 44k | 4 |
| 4 | 105 | 7 | 1 | 48k | 3 |
| 5 | 174 | 12 | 1 | 57k | 0 |
| 6 | 676 | 40 | 2 | 76k | 0 |

PASS (full suite + hidden tests), 1,449 s, 107 actions, 0 compactions. Versus B on the same harness: 3,149 s (-54 %),
and M's context stayed at 34-76k against B's 80-122k (M reads less; that keeps it near its ~58k VRAM line).
Server: 5 full re-reads at 53-67k (55-74 s each, the auto-distill again), prefill 426 s = 29 %, decode 57k tokens at
70.1 tok/s.

### R-B-chain-fix2 result (Bonsai, #651 + #652; 21:13-21:43): the receipt

| issue | s | actions | turns | context after | suite red after |
|---|---|---|---|---|---|
| 1 | 528 | 31 | 2 | 63k | 8 |
| 2 | 200 | 15 | 1 | 81k | 5 |
| 3 | 114 | 9 | 1 | 91k | 4 |
| 4 | 78 | 9 | 1 | 97k | 3 |
| 5 | 77 | 7 | 1 | 101k | 0 |
| 6 | 770 | 38 | 2 | 148k | 0 |

| B long session | wall | full re-reads | prefill | peak context |
|---|---|---|---|---|
| no fixes (run 2) | 5,431 s (cap) | 12 | ~2,400 s (44 %) | 194k |
| #651 | 3,149 s | 14 | 1,794 s (57 %) | 122k |
| #651 + #652 | **1,768 s** | **0** | **135 s (8 %)** | 148k |

- D1 PASS (final grade incl. hidden tests; 148k; 0 compactions; 0 server errors). D2 PASS: issues 4-5 at 78 / 77 s
  against 135 / 55 s fresh (0.6x / 1.4x, under 2x).
- Every request now reads only its new tokens (117 requests, 72k prefill tokens in total). What is left is decode:
  100k tokens at 70.6 tok/s = 80 % of the session.
- The fix pays by the rule written before the run: re-reads ~0 and -67 % session time vs run 2 (-44 % vs #651
  only) with the grade still PASS. Paths differ run to run (one run each), so read the re-read count and prefill
  share as the mechanism and the wall time as the size.

### R-M-chain-fix2 result (Mirai S, #651 + #652; 21:43-21:53)

| issue | s | actions | turns | context after | suite red after |
|---|---|---|---|---|---|
| 1 | 185 | 16 | 1 | 28k | 8 |
| 2 | 82 | 8 | 1 | 32k | 5 |
| 3 | 88 | 9 | 1 | 38k | 4 |
| 4 | 60 | 9 | 1 | 41k | 3 |
| 5 | 62 | 7 | 1 | 45k | 0 |
| 6 | 165 | 28 | 2 | 58k | 0 |

PASS, 642 s, 77 actions, 0 full re-reads (prefill 28k tokens in 51 s over 84 requests), decode 26k tokens at 72.7 tok/s.

## D summary: one long Marionette session, 6 issues, 12 GB card

| model | harness | wall | full re-reads | prefill | peak context | grade |
|---|---|---|---|---|---|---|
| Bonsai 27B | no fixes | 5,431 s (cap) | 12 | ~2,400 s | 194k | PASS |
| Bonsai 27B | #651 | 3,149 s | 14 | 1,794 s | 122k | PASS |
| Bonsai 27B | #651 + #652 | 1,768 s | 0 | 135 s | 148k | PASS |
| Mirai S | #651 | 1,449 s | 5 | 426 s | 76k | PASS |
| Mirai S | #651 + #652 | **642 s** | 0 | 51 s | 58k | PASS |

- Marionette now keeps the prompt a pure extension on local hosts, so recurrent-layer models (Qwen3.5-family GDN)
  reuse their cache on every request. With that, depth stops being the problem on 12 GB: Bonsai at 148k and Mirai
  at 58k both run at fresh-session speed per issue; what is left is decode.
- Mirai S is the best 12 GB Marionette pilot measured: 17/17 on the battery at -55 % time vs Bonsai, and the
  long session in 642 s vs 1,768 s. It reads less, so a real session stays near its ~58k VRAM line.
- One run per cell; paths differ between runs. The re-read counts and prefill shares are the mechanism; the wall
  times are the size, with run-to-run spread.

## F: the battery on the fixed harness (plan written 21:58, before the runs)

Same 17 tasks, same settings as R (easy tier no continues; hard tier `--continues 3`, cap 2400 s), harness
`wt-marionette-bench-fix2` (`214005cb`, #651 + #652), arms M then B. Reading (one run per task): pass counts
should not drop (fixes change only what the server re-reads, not what the model sees, except earlier reads are
no longer elided); total time per arm vs R is the size of the fix on single sessions. A pass drop of 2+ on
either arm = look at the diffs before any claim.

## F result: the battery on the fixed harness (F-M 22:00-23:20, F-B 23:20-02:10)

| arm | pass | easy s | hard s | total s | median s | actions |
|---|---|---|---|---|---|---|
| M old (R) | 17/17 | 940 | 1668 | 2608 | 73 | 357 |
| M fixed (F) | 17/17 | 865 | 1570 | 2435 | 66 | 369 |
| B old (R) | 17/17 | 1682 | 4102 | 5784 | 200 | 537 |
| B fixed (F) | 15/17 | 2278 | 3615 | 5894 | 332 | 480 |

- M: 17/17 on both harnesses; -7 % total time on the fixed one (inside the run-to-run spread).
- B: 15/17 on the fixed harness. The two misses are easy-tier tasks without continues, both budget-bound: on
  tz-interpose B wrote a wrong rewrite (chain.from_iterable over the first element) and ran out of its 25 calls
  before it verified; on tl-hex it named the exact bug and ran out of calls before the edit. B passed both in R.
  No re-reads in F-B (server log: only each session's first ~12k prompt); mi-padded took 564 s on 20k tokens of
  thinking. Read as run-to-run spread in B's budget use, not a harness effect.
- Single sessions are short (fresh, 30-80k), so the prefix fixes change little there; their effect is in long
  sessions (D: B 5,431 -> 1,768 s, M 1,449 -> 642 s).
- Final reading for Marionette on 12 GB: Mirai S is the pilot (17/17 twice, ~2.4x less time than Bonsai, steady on
  budget). Bonsai is a strong second that sometimes spends its per-turn budget on thinking and verification.
