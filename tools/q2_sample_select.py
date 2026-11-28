"""Q2: N sampled answers per HumanEval task in one batch, then pick one without the hidden tests.
Pick rule: run each candidate on the examples written in the task's own docstring (visible to any user), keep the
candidates with the most passed examples, and among them take the code whose outputs on those examples agree with
the most other candidates; then the lowest index. Hidden tests score the pick, and (for the report only) every
candidate: oracle pass@N and mean sampled pass@1.
python tools/q2_sample_select.py --base URL --n 8 --temp 0.8 --seed S --out DIR [--arm off|medium] [--limit K]"""
import argparse, json, os, re, sys, time, urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from humaneval_run import build_program, extract_code, read_problems, run_program  # noqa: E402

DOCTEST = re.compile(r"^\s*>>>\s*(.+)$")
CALL_EQ = re.compile(r"^\s*(\w+\(.*\))\s*#?\s*(?:==>|==|=>|->|➞|returns?|should return)\s*(.+?)\s*$")


def visible_examples(prompt, entry):
    """(call, expected) pairs from the docstring: doctest form and 'f(x) == y' forms."""
    lines = prompt.splitlines()
    out = []
    for i, line in enumerate(lines):
        m = DOCTEST.match(line)
        if m and entry in m[1] and i + 1 < len(lines) and lines[i + 1].strip() and not DOCTEST.match(lines[i + 1]):
            out.append((m[1].strip(), lines[i + 1].strip()))
            continue
        m = CALL_EQ.match(line)
        if m and m[1].startswith(entry + "("):
            out.append((m[1].strip(), m[2].strip().rstrip(".")))
    return out


def example_program(problem, code, examples):
    """Program that prints one JSON line: per example [passed, repr(output)]."""
    body = build_program({**problem, "test": "def check(c):\n    pass\n"}, code)
    lines = [body, "import json", "_r = []"]
    for call, want in examples:
        lines.append("try:\n    _o = " + call + "\n    try:\n        _w = eval(" + repr(want) + ")\n    except Exception:\n        _w = " + repr(want) +
                     "\n    _r.append([_o == _w or repr(_o) == " + repr(want) + ", repr(_o)[:200]])\nexcept Exception as _e:\n    _r.append([False, 'EXC ' + type(_e).__name__])")
    lines.append("print('@@' + json.dumps(_r))")
    return "\n".join(lines)


def run_examples(problem, code, examples, timeout):
    import shutil, subprocess, tempfile
    work = tempfile.mkdtemp(prefix="q2-")
    try:
        p = os.path.join(work, "ex.py")
        open(p, "w", encoding="utf-8").write(example_program(problem, code, examples))
        try:
            r = subprocess.run([sys.executable, "-I", p], cwd=work, timeout=timeout, capture_output=True, text=True)
        except subprocess.TimeoutExpired:
            return None
        for line in (r.stdout or "").splitlines():
            if line.startswith("@@"):
                return json.loads(line[2:])
        return None
    finally:
        shutil.rmtree(work, ignore_errors=True)


def chat(base, prompt, arm, temp, seed, max_tokens):
    msg = ("Complete the following Python function. Return the full function in one ```python code block.\n\n" + prompt)
    body = {"model": "lfm3", "messages": [{"role": "user", "content": msg}], "temperature": temp, "top_p": 0.95,
            "seed": seed, "max_tokens": max_tokens, "chat_template_kwargs": {"enable_thinking": arm == "medium"}}
    req = urllib.request.Request(base + "/v1/chat/completions", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    r = json.loads(urllib.request.urlopen(req, timeout=1800).read())
    return r["choices"][0]["message"].get("content") or "", r.get("usage", {}).get("completion_tokens", 0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--problems", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "evals", "HumanEval.jsonl.gz"))
    ap.add_argument("--n", type=int, default=8)
    ap.add_argument("--temp", type=float, default=0.8)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--arm", default="off")
    ap.add_argument("--max-tokens", type=int, default=2048)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--timeout", type=float, default=8.0)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    probs = read_problems(a.problems)[: a.limit or None]
    rows, t_all = [], time.time()
    with ThreadPoolExecutor(a.n) as gen, ThreadPoolExecutor(4) as tests:
        for k, pr in enumerate(probs):
            t0 = time.time()
            res = list(gen.map(lambda i: chat(a.base, pr["prompt"], a.arm, a.temp, a.seed * 1000 + i, a.max_tokens), range(a.n)))
            gen_s = time.time() - t0
            codes = [extract_code(t, pr["entry_point"]) for t, _ in res]
            ex = visible_examples(pr["prompt"], pr["entry_point"])
            exr = list(tests.map(lambda c: run_examples(pr, c, ex, a.timeout) if ex else [], codes))
            hidden = list(tests.map(lambda c: run_program(build_program(pr, c), a.timeout) == "passed", codes))
            score = [sum(1 for x in (r or []) if x[0]) for r in exr]
            best = max(score)
            sig = [json.dumps([x[1] for x in (r or [])]) for r in exr]
            pool = [i for i in range(a.n) if score[i] == best]
            votes = Counter(sig[i] for i in pool)
            pick = min(pool, key=lambda i: (-votes[sig[i]], i))
            row = {"task": pr["task_id"], "n_examples": len(ex), "scores": score, "pick": pick, "pick_pass": hidden[pick],
                   "any_pass": any(hidden), "n_pass": sum(hidden), "tokens": sum(t for _, t in res), "gen_s": round(gen_s, 2)}
            rows.append(row)
            print(f"{k + 1:3d}/{len(probs)} {pr['task_id']:15s} ex={len(ex)} pick={'PASS' if hidden[pick] else 'fail'} "
                  f"any={'Y' if any(hidden) else 'n'} {sum(hidden)}/{a.n} tok={row['tokens']} {gen_s:.1f}s", flush=True)
    n = len(rows)
    summ = {"n_tasks": n, "arm": a.arm, "n": a.n, "temp": a.temp, "seed": a.seed,
            "pick_pass@1": sum(r["pick_pass"] for r in rows), "oracle_pass@n": sum(r["any_pass"] for r in rows),
            "mean_sampled_pass@1": round(sum(r["n_pass"] for r in rows) / a.n, 2),
            "tasks_with_examples": sum(1 for r in rows if r["n_examples"]), "tokens": sum(r["tokens"] for r in rows),
            "wall_s": round(time.time() - t_all, 1)}
    print(json.dumps(summ))
    with open(os.path.join(a.out, "rows.jsonl"), "w", encoding="utf-8") as f:
        f.writelines(json.dumps(r) + "\n" for r in rows)
    json.dump(summ, open(os.path.join(a.out, "summary.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
