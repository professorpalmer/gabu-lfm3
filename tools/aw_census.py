"""Failure census of one AppWorld arm (Bonsai classes), from the task logs and the evaluation file.
python tools/aw_census.py <experiment dir (has tasks/ and evaluations/test_normal.json)> [--out rows.jsonl]

Per task, one class (first match):
  pass          the evaluation passed
  format        1/3 or more replies have no ```python block (tool-call text, prose, or empty)
  runaway       a reply ended at the token limit (finish_reason "length")
  step_cap      the agent used all 50 steps
  error_loop    the same exception type in 5 or more environment outputs in a row
  gave_up       the agent stopped early without passing (complete_task with a wrong answer, or prose)
Also per task: calls, replies without code, max completion tokens, last exception."""
import argparse, json, os, re
from collections import Counter

EXC = re.compile(r"(?m)^(\w+(?:Error|Exception))\b")


def classify(task_dir, ev):
    rows = [json.loads(l) for l in open(os.path.join(task_dir, "logs", "lm_calls.jsonl"), encoding="utf-8")]
    nocode = length = 0
    maxtok = 0
    for r in rows:
        out = r.get("output") or {}
        ch = (out.get("choices") or [{}])[0]
        c = (ch.get("message") or {}).get("content") or ""
        if "```python" not in c:
            nocode += 1
        if ch.get("finish_reason") == "length":
            length += 1
        maxtok = max(maxtok, (out.get("usage") or {}).get("completion_tokens", 0))
    io = open(os.path.join(task_dir, "logs", "environment_io.md"), encoding="utf-8", errors="replace").read()
    excs = EXC.findall(io)
    run, best = 1, 1
    for a, b in zip(excs, excs[1:]):
        run = run + 1 if a == b else 1
        best = max(best, run)
    n = len(rows)
    if ev.get("success"):
        cls = "pass"
    elif n and nocode / n >= 1 / 3:
        cls = "format"
    elif length:
        cls = "runaway"
    elif n >= 50:
        cls = "step_cap"
    elif best >= 5:
        cls = "error_loop"
    else:
        cls = "gave_up"
    return {"task": os.path.basename(task_dir), "class": cls, "difficulty": ev.get("difficulty"), "calls": n,
            "no_code": nocode, "length_stops": length, "max_completion_tokens": maxtok,
            "tests": f"{len(ev.get('passes') or [])}/{ev.get('num_tests')}", "exc_run": best, "last_exc": excs[-1] if excs else None}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("exp")
    ap.add_argument("--out")
    a = ap.parse_args()
    ev = json.load(open(os.path.join(a.exp, "evaluations", "test_normal.json"), encoding="utf-8"))["individual"]
    rows = [classify(os.path.join(a.exp, "tasks", t), e) for t, e in ev.items()]
    c = Counter(r["class"] for r in rows)
    print(f"{len(rows)} tasks: " + ", ".join(f"{k} {v}" for k, v in c.most_common()))
    for d in sorted({r["difficulty"] for r in rows}):
        sub = [r for r in rows if r["difficulty"] == d]
        print(f"  difficulty {d}: pass {sum(r['class'] == 'pass' for r in sub)}/{len(sub)}")
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.writelines(json.dumps(r) + "\n" for r in rows)


if __name__ == "__main__":
    main()
