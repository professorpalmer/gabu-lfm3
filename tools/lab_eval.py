"""Merge the shard outputs of one lab arm and evaluate them on the rig (AppWorld evaluate, same as the rig runs).
python tools/lab_eval.py <arm name> <pulled shard dir>...
Each shard dir is what `lab.py pull` copied (has outputs.tgz). Tasks go to gabu-bench outputs lab/<arm>/test_normal.
Prints TGC / SGC with a Wilson 95 % interval and writes <arm>.summary.json next to the first shard dir."""
import io, json, math, os, shutil, subprocess, sys, tarfile

AW = r"C:\Users\owner\Projects\gabu-bench\appworld-src"
VP = r"C:\Users\owner\Projects\gabu-bench\appworld-venv\Scripts\python.exe"


def wilson(k, n, z=1.96):
    if not n:
        return 0.0, 0.0
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return round(100 * (c - h), 1), round(100 * (c + h), 1)


def main():
    arm, dirs = sys.argv[1], sys.argv[2:]
    exp = f"lab/{arm}/test_normal"
    dest = os.path.join(AW, "experiments", "outputs", *exp.split("/"), "tasks")
    shutil.rmtree(os.path.dirname(dest), ignore_errors=True)
    os.makedirs(dest)
    n = 0
    for d in dirs:
        with tarfile.open(os.path.join(d, "outputs.tgz")) as t:
            for m in t.getmembers():
                parts = m.name.split("/")
                if "tasks" not in parts:
                    continue
                rel = parts[parts.index("tasks") + 1:]
                if not rel:
                    continue
                m.name = "/".join(rel)
                t.extract(m, dest, filter="data")
    n = len(os.listdir(dest))
    print(f"{arm}: {n} task folders merged")
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    # evaluate_tasks over the merged tasks in dataset order (all 168 for a full arm: the same as `appworld evaluate`).
    code = ("import json, os, sys; from appworld.task import load_task_ids; from appworld.evaluator import evaluate_tasks;"
            "have = set(os.listdir(sys.argv[2])); ids = [t for t in load_task_ids('test_normal') if t in have];"
            "d = evaluate_tasks(ids, experiment_name=sys.argv[1]); os.makedirs(sys.argv[3], exist_ok=True);"
            "json.dump(d, open(os.path.join(sys.argv[3], 'test_normal.json'), 'w'), indent=1)")
    evdir = os.path.join(AW, "experiments", "outputs", *exp.split("/"), "evaluations")
    r = subprocess.run([VP, "-c", code, exp, dest, evdir], cwd=AW, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    ev = os.path.join(AW, "experiments", "outputs", *exp.split("/"), "evaluations", "test_normal.json")
    if not os.path.exists(ev):
        sys.exit("evaluate failed:\n" + (r.stdout + r.stderr)[-3000:])
    data = json.load(open(ev, encoding="utf-8"))
    per = data.get("individual") or {}
    passed = sum(1 for v in per.values() if v.get("success"))
    tot = len(per)
    out = {"arm": arm, "tasks_merged": n, "tasks_evaluated": tot, "tgc_pass": passed,
           "tgc": round(100 * passed / tot, 1) if tot else None, "tgc_ci95": wilson(passed, tot),
           "aggregate": data.get("aggregate")}
    print(json.dumps(out, indent=1))
    json.dump(out, open(os.path.join(os.path.dirname(dirs[0].rstrip("/\\")), f"{arm}.summary.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
