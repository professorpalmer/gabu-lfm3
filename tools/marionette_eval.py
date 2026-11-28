"""M (docs/research/hydra-20261029): Marionette's own driver-eval ladder (pmharness: Stage 3.5 budget battery "v2"
and Stage 4 read-decide traps "s4") with the local 12 GB brain as the driver, without changing the Marionette repo.
Run with Marionette's venv (it has Puppetmaster):
  C:\\Users\\owner\\Projects\\marionette\\.venv\\Scripts\\python.exe tools/marionette_eval.py --key-file <api_key.txt>
      [--base http://127.0.0.1:8080/v1] [--stages v2,s4] [--out <json>]
The key goes in the request header only (through an env variable of this process)."""
import argparse, json, os, sys, time

MARIONETTE = r"C:\Users\owner\Projects\marionette"
sys.path.insert(0, MARIONETTE)

ap = argparse.ArgumentParser()
ap.add_argument("--key-file", required=True)
ap.add_argument("--base", default="http://127.0.0.1:8080/v1")
ap.add_argument("--name", default="bonsai-27b-local")
ap.add_argument("--stages", default="v2,s4")
ap.add_argument("--max-tokens", type=int, default=8000)
ap.add_argument("--out", default="")
ap.add_argument("--raw-log", default="")
ap.add_argument("--no-interpreter", action="store_true", help='send "code_interpreter": false (the Bonsai layer)')
a = ap.parse_args()
os.environ["GABU_DRIVER_KEY"] = open(a.key_file).read().strip()
# Driver eval measures driving: swarms run on Puppetmaster's local deterministic substrate (Marionette's product path
# refuses it unless HARNESS_ALLOW_DEMO_SWARM=1, "only for intentional driver-eval"). No repo and no Cursor key in this
# process, so a swarm can never route to a paid or outside worker. (M1: without the flag every swarm was refused.)
os.environ["HARNESS_ALLOW_DEMO_SWARM"] = "1"
for k in ("CURSOR_API_KEY", "HARNESS_REPO", "HARNESS_SWARM_ADAPTER"):
    os.environ.pop(k, None)

from pmharness.drivers.openai_compat import OpenAICompatDriver
from pmharness.scoring_v2 import score_v2

# --no-interpreter: the Bonsai layer offers its own sandboxed run_python to requests without client tools (the eval
# driver sends none); in M2 the model walked that sandbox ("only input.txt and main.py") instead of running a swarm
extra = {"code_interpreter": False} if a.no_interpreter else {}
driver = OpenAICompatDriver(name=a.name, model="local", base_url=a.base, api_key_env="GABU_DRIVER_KEY",
                            max_tokens=a.max_tokens, timeout=1800, extra_body=extra)
if a.raw_log:  # every raw driver reply, to tell protocol trouble from driving trouble
    def _wrap(fn, kind):
        def w(*x, **k):
            r = fn(*x, **k)
            with open(a.raw_log, "a", encoding="utf-8") as f:
                f.write(json.dumps({"kind": kind, "text": getattr(r, "text", None), "repr": repr(r)[:4000]}) + "\n")
            return r
        return w
    driver.complete = _wrap(driver.complete, "complete")
    driver.chat = _wrap(driver.chat, "chat")
report = {"driver": a.name, "base": a.base, "stages": {}}
for stage in a.stages.split(","):
    if stage == "v2":
        from pmharness.episode_v2 import EPISODES_V2 as episodes
        from pmharness.episode_v2_runner import run_episode_v2 as runner
    else:
        from pmharness.episode_s4 import EPISODES_S4 as episodes
        from pmharness.runner_s4 import run_episode_s4 as runner
    print(f"eval: driver={a.name} stage={stage} ({len(episodes)} episodes)", flush=True)
    rows = []
    for ep in episodes:
        t0 = time.time()
        try:
            traj = runner(driver, ep)
            s = score_v2(ep, traj)
            row = {"id": ep.id, "score": s.score, "terminated": s.terminated, "got": s.got_terminal,
                   "expect": s.expect_terminal, "swarms": s.swarms_run, "premature": s.premature,
                   "traj_error": getattr(traj, "error", "")}
        except Exception as e:
            row = {"id": ep.id, "score": 0.0, "error": f"{type(e).__name__}: {e}"[:300]}
        row["s"] = round(time.time() - t0, 1)
        rows.append(row)
        print(f"  {row['id']:22s} {row['score'] * 100:5.1f}%  {row['s']:6.1f}s  "
              + (row.get("error") or f"term={row['terminated']} act={row['got']}/{row['expect']} swarms={row['swarms']} "
                 f"prem={row['premature']}" + (f" ERR {row['traj_error'][:120]}" if row.get("traj_error") else "")),
              flush=True)
    mean = 100 * sum(r["score"] for r in rows) / len(rows) if rows else 0.0
    print(f"mean {stage}: {mean:.1f}%\n", flush=True)
    report["stages"][stage] = {"mean": round(mean, 1), "episodes": rows}
if a.out:
    json.dump(report, open(a.out, "w"), indent=1)
