"""One seeded-bug task through Marionette's real conversational loop (ConversationalSession.send).

Run with Marionette's venv:
  <marionette>/.venv/Scripts/python.exe tools/mar_task.py --task mi-windowed --out data/R/B/mi-windowed \
      --base-url http://127.0.0.1:8080/v1 --model bonsai --key-file <file>

The pilot is built by Marionette's own build_pilot from a saved local external (vendor llama.cpp), the same
path the app uses. `python` on PATH is the task venv, so the model's `python -m pytest` runs the real suite.
Writes events.jsonl, result.json (grade + timings) and the task repo under --out.
The key file content goes only into the env var the driver reads; it is never printed or written.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

GABU = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GABU / "tools"))
import mtasks  # noqa: E402


def register_external(state_dir: Path, base_url: str, model: str, vendor: str, key: str = ""):
    import harness.local_model_manager as lmm
    catalog = {"version": 1, "runtime": {"id": "llama.cpp", "release": "t", "binary": "llama-server",
                                         "assets": {}}, "models": []}
    mgr = lmm.LocalModelManager(root=str(state_dir / "local-models"), catalog=catalog)
    # The app probes a saved endpoint and stores its window; without it Marionette budgets for 96k.
    ctx = None
    try:
        ctx = mgr.probe(base_url, api_key=key).get("context_length")
    except Exception:
        pass
    st = mgr._state()
    st["externals"] = [{"id": "gabu", "vendor": vendor, "base_url": base_url, "models": [model],
                        "selected_model": model, "healthy": True, "has_key": False, "kind": "loopback",
                        "requires_key": False, **({"context_length": int(ctx)} if ctx else {})}]
    mgr._save(st)
    lmm.get_manager = lambda: mgr
    return "local:gabu/%s" % model, ctx


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--base-url", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--vendor", default="llama.cpp")
    ap.add_argument("--key-file", default="")
    ap.add_argument("--max-seconds", type=int, default=1800)
    ap.add_argument("--continues", type=int, default=0,
                    help="send 'Continue.' up to N times when a turn ends on the per-turn tool-call budget")
    a = ap.parse_args()

    out = Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    repo = out / "repo"
    mtasks.make(a.task, repo)
    state = out / "state"
    os.environ["HARNESS_STATE_DIR"] = str(state)
    # The session gets its own venv (it may pip install); the grade runs in the clean shared one.
    venv = out / "venv"
    subprocess.run(["uv", "venv", "-q", str(venv), "--python", "3.11", "--seed"], check=True)
    subprocess.run(["uv", "pip", "install", "-q", "--python", str(venv / "Scripts" / "python.exe"), "pytest"],
                   check=True)
    os.environ["PATH"] = str(venv / "Scripts") + os.pathsep + os.environ.get("PATH", "")
    os.environ.pop("VIRTUAL_ENV", None)
    for k in ("HARNESS_REPO", "HARNESS_SWARM_ADAPTER", "CURSOR_API_KEY", "HARNESS_DRIVER"):
        os.environ.pop(k, None)

    key = Path(a.key_file).read_text(encoding="utf-8").strip() if a.key_file else ""
    spec, ctx_probe = register_external(state, a.base_url, a.model, a.vendor, key)

    from harness.config import HarnessConfig
    from harness.conversation import ConversationalSession
    from harness.providers import build_pilot
    cfg = HarnessConfig(repo=str(repo), swarm_adapter="demo", driver=spec, state_dir=str(state))
    # Constructed configs pin 96k like test fixtures; the app (from_env) leaves the window to the stored probe.
    cfg.max_context_tokens_pinned = False
    session = ConversationalSession(cfg)
    session.pilot = build_pilot(spec)
    if key:  # the driver reads its key env var at request time
        os.environ[session.pilot.api_key_env] = key

    ids = a.task.split(",")
    prompts = [mtasks.TASKS[i]["issue"] + "\n\nDo not edit the test files. "
               "Run the test suite (`python -m pytest -q`) to confirm the fix before you finish." for i in ids]
    stop = {"hit": False}

    def guard():
        stop["hit"] = True
        session.cancel()
    timer = threading.Timer(a.max_seconds, guard)
    timer.daemon = True
    timer.start()

    counts: dict = {}
    t0 = time.time()
    first_action = None
    err = ""
    sends = 0
    per_issue = []
    with open(out / "events.jsonl", "w", encoding="utf-8") as ev_f:
        try:
          for n_issue, prompt in enumerate(prompts, 1):
            if stop["hit"]:
                break
            t_issue, acts0, sends0 = time.time(), counts.get("action_start", 0), sends
            msg = prompt
            while msg and not stop["hit"]:
                sends += 1
                budget_hit = False
                for ev in session.send(msg):
                    counts[ev.kind] = counts.get(ev.kind, 0) + 1
                    if ev.kind == "action_start" and first_action is None:
                        first_action = time.time() - t0
                    if ev.kind == "message_delta":
                        continue
                    data = {k: (v[:4000] if isinstance(v, str) else v) for k, v in (ev.data or {}).items()}
                    line = json.dumps({"t": round(time.time() - t0, 2), "send": sends, "kind": ev.kind,
                                       "data": data}, default=str)
                    budget_hit = budget_hit or "tool-call budget exhausted" in line
                    if len(line) > 40000:  # keep every line valid JSON
                        line = json.dumps({"t": round(time.time() - t0, 2), "send": sends, "kind": ev.kind,
                                           "data": {"kind": data.get("kind"), "truncated": line[:4000]}})
                    ev_f.write(line + "\n")
                    ev_f.flush()
                # The user's side of the per-turn tool budget: Marionette asks them to continue.
                msg = "Continue." if budget_hit and sends - sends0 <= a.continues else ""
            if len(prompts) > 1:  # chain checkpoint: depth and how much of the suite is still red
                try:
                    use = session.get_context_usage()
                except Exception:
                    use = {}
                red = mtasks.run_suite(mtasks.TASKS[ids[0]]["lib"], repo)
                per_issue.append({"issue": n_issue, "task": ids[n_issue - 1], "s": round(time.time() - t_issue, 1),
                                  "actions": counts.get("action_start", 0) - acts0, "sends": sends - sends0,
                                  "context_tokens": use.get("total"), "context_limit": use.get("limit"),
                                  "compactions": use.get("history_compactions"), "suite_red": red["n_bad"]})
                print(json.dumps(per_issue[-1]), flush=True)
        except Exception as e:  # recorded, the grade still runs
            err = "%s: %s" % (type(e).__name__, e)
    timer.cancel()
    wall = time.time() - t0

    usage = {}
    try:
        usage = session.get_context_usage()
    except Exception:
        pass
    g = mtasks.grade(a.task, repo)
    actions = [json.loads(l)["data"].get("kind") for l in open(out / "events.jsonl", encoding="utf-8")
               if '"kind": "action_start"' in l]
    res = {"task": a.task, "model": a.model, "base_url": a.base_url, "pass": g["pass"], "grade": g,
           "wall_s": round(wall, 1), "first_action_s": first_action and round(first_action, 1),
           "timed_out": stop["hit"], "error": err, "event_counts": counts,
           "actions": actions, "n_actions": len(actions), "sends": sends, "continues_allowed": a.continues,
           "context_probe": ctx_probe, "per_issue": per_issue, "context_usage": usage}
    (out / "result.json").write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    print(json.dumps({k: res[k] for k in ("task", "pass", "wall_s", "n_actions", "timed_out", "error")}))


if __name__ == "__main__":
    main()
