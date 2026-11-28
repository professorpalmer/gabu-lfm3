# Upstream work that Gabu uses

Rule: before a local fix, test or feature, search the upstream open PRs and issues. If the work exists, we test it
and add to it; we do not make a copy.

## llama.cpp (ggml-org/llama.cpp)

| Item | State | What it is for us | Our work |
|---|---|---|---|
| PR #30254 `--models-max 0` with load-on-startup | open since 2026-10-09, no review | the router stops when `--models-max 0` ("unlimited") and models load at startup (we hit it in F2) | validated both ways, below |
| PR #20822 auto-save/restore slot state in router mode | open | keep each model's conversation state across switches | to test with LFM3 |
| PR #23732 / #23747 VMM-backed allocator for weight buffers | closed | a possible base for an in-process fast switch | read why they closed |

### PR #30254 validation (2026-10-28)

Base: master `39febd2ad`. Patch: `gh pr diff 30254` applied to the same commit. CPU-only builds of `llama-server`
(the check runs before any device work). Two presets `m1`, `m2` (LFM3-1.7B Q4_K_M, `load-on-startup = true`).
Tool and logs: `pr-30254/`.

| Build | `--models-max` | Result |
|---|---|---|
| master | 0 | exits 1: "number of models to load on startup (2) exceeds models_max (0)" |
| master + #30254 | 0 | runs, m1 and m2 loaded |
| master | 1 | exits 1: "... (2) exceeds models_max (1)" |
| master + #30254 | 1 | exits 1: "... (2) exceeds models_max (1)" (the real limit still works) |
| master + #30254 | 2 | runs, m1 and m2 loaded |

The PR fixes the bug and keeps the limit for `--models-max` > 0. The scheduler already treats `models_max <= 0` as no
limit (`server-models-sched.cpp:87`, `:172`); the PR makes the startup check the same.
