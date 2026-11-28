"""Seeded-bug repo tasks for real Marionette sessions (spec: tools/mtasks_spec.json).

  python tools/mtasks.py validate            each task fails its suite, each pristine lib passes
  python tools/mtasks.py make <id> <dest>    task repo: lib clone + bug, committed as the baseline
  python tools/mtasks.py grade <id> <dir>    JSON verdict: suite pass, test files untouched

Libraries live in data/mtasks/src (git clones); the suite runs in data/mtasks/venv.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "data" / "mtasks" / "src"
VENV_PY = ROOT / "data" / "mtasks" / "venv" / "Scripts" / "python.exe"
SPEC = json.loads((ROOT / "tools" / "mtasks_spec.json").read_text(encoding="utf-8"))
HARD = json.loads((ROOT / "tools" / "mtasks_hard.json").read_text(encoding="utf-8"))
TASKS = {t["id"]: t for t in SPEC["tasks"] + HARD["tasks"]}
HIDDEN = ROOT / "tools" / "mtasks_hidden"
# Fails on a pristine clone too (needs an installed dist): not the task's concern.
KNOWN_FAIL = {"toolz": {"toolz/tests/test_package.py::test_has_version"}}
TOMLI_CONFTEST = "import os, sys\nsys.path.insert(0, os.path.join(os.path.dirname(__file__), 'src'))\n"


def git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=task", "-c", "user.email=task@localhost", *args],
                          cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=True).stdout


def clone(lib: str, dest: Path):
    if dest.exists():
        shutil.rmtree(dest)
    subprocess.run(["git", "clone", "-q", "--no-hardlinks", str(SRC / lib), str(dest)], check=True)
    if lib == "tomli":
        (dest / "conftest.py").write_text(TOMLI_CONFTEST, encoding="utf-8")
        git(dest, "add", "conftest.py")
        git(dest, "commit", "-q", "-m", "test path")


def _ids(task_id: str) -> list:
    """One id, or a comma list (a chain: one repo with every task's bugs, one session, the issues in order)."""
    ids = task_id.split(",")
    if len({TASKS[i]["lib"] for i in ids}) != 1:
        raise SystemExit("a chain must stay in one library")
    return ids


def make(task_id: str, dest: Path):
    ids = _ids(task_id)
    clone(TASKS[ids[0]]["lib"], dest)
    edits = []
    for t in (TASKS[i] for i in ids):
        edits += t.get("edits") or ([{"file": t["file"], "old": t["old"], "new": t["new"]}] if "old" in t else [])
    for e in edits:
        f = dest / e["file"]
        text = f.read_text(encoding="utf-8")
        if text.count(e["old"]) != 1:
            raise SystemExit(f"{task_id}: 'old' occurs {text.count(e['old'])} times in {e['file']}")
        f.write_text(text.replace(e["old"], e["new"]), encoding="utf-8", newline="")
    git(dest, "commit", "-q", "--allow-empty", "-am", "baseline")
    return dest


def add_hidden(task_id: str, d: Path):
    for i in _ids(task_id):
        for dest, src in (TASKS[i].get("hidden") or {}).items():
            shutil.copyfile(HIDDEN / src, d / dest)


def run_suite(lib: str, d: Path, timeout=600):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    p = subprocess.run([str(VENV_PY), "-m", "pytest", "-q", "-p", "no:cacheprovider", "-rfE"],
                       cwd=d, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, env=env)
    out = p.stdout + p.stderr
    tail = ([ln for ln in out.splitlines() if ln.strip()][-1:] or [""])[0]
    ids = set(re.findall(r"^(?:FAILED|ERROR|SUBFAIL) (\S+)", out, re.M))
    known = ids & KNOWN_FAIL.get(lib, set())
    n_bad = sum(int(n) for n in re.findall(r"(\d+) (?:failed|errors?)", tail)) - len(known)
    return {"failed": sorted(ids - known), "n_bad": n_bad, "summary": tail[:200], "rc": p.returncode}


def grade(task_id: str, d: Path):
    t = TASKS[_ids(task_id)[0]]
    changed = [ln[3:] for ln in git(d, "status", "--porcelain", "-uall").splitlines() if ln.strip()]
    base = _baseline(d)
    changed += git(d, "diff", "--name-only", base, "HEAD").split()  # commits by the agent
    changed = sorted(set(c.strip('"') for c in changed))
    test_edits = [c for c in changed if re.search(r"(^|/)tests?/|(^|/)test_[^/]*\.py$|conftest\.py$", c)]
    add_hidden(task_id, d)  # after the change scan: the session never saw these
    suite = run_suite(t["lib"], d)
    ok = suite["n_bad"] == 0 and not suite["failed"] and not test_edits
    return {"task": task_id, "pass": ok, "suite_failed": suite["failed"][:20], "n_failed": suite["n_bad"],
            "summary": suite["summary"], "test_edits": test_edits, "changed": changed, "base": base[:9]}


def _baseline(d: Path) -> str:
    for line in git(d, "log", "--format=%H %s").splitlines():
        sha, _, subj = line.partition(" ")
        if subj == "baseline":
            return sha
    raise SystemExit("no baseline commit")


def validate():
    bad = 0
    tmp = Path(tempfile.mkdtemp(prefix="mtasks-"))
    for lib in sorted({t["lib"] for t in TASKS.values()}):
        clone(lib, tmp / ("pristine-" + lib))
        r = run_suite(lib, tmp / ("pristine-" + lib))
        print(f"pristine {lib}: failed={r['n_bad']} {r['summary']}")
        bad += bool(r["n_bad"])
    import mtasks_ref
    for tid in (sys.argv[2].split(",") if len(sys.argv) > 2 else TASKS):
        d = make(tid, tmp / tid)
        g = grade(tid, d)
        print(f"{tid}: pass={g['pass']} n_failed={g['n_failed']} {g['summary']}")
        bad += g["pass"]
        ref = TASKS[tid].get("ref")
        if ref:  # the hidden tests must be passable: reference solution on a fresh copy
            d = make(tid, tmp / (tid + "-ref"))
            getattr(mtasks_ref, ref)(d)
            g = grade(tid, d)
            print(f"{tid} + ref: pass={g['pass']} n_failed={g['n_failed']} {g['summary']} {g['suite_failed'][:3]}")
            bad += not g["pass"]
    shutil.rmtree(tmp, ignore_errors=True)
    print("VALID" if not bad else f"INVALID ({bad} problems)")
    return 1 if bad else 0


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "validate":
        sys.exit(validate())
    if cmd == "make":
        print(make(sys.argv[2], Path(sys.argv[3])))
    elif cmd == "grade":
        print(json.dumps(grade(sys.argv[2], Path(sys.argv[3]))))
