"""One harness-style turn with a screenshot: system prompt of a coding agent, a long context filler (optional), the
image and a question; then a second turn that sends the same image again in the history (as harnesses do).
Prints one JSON line per turn: wall seconds, answer, which facts (data/screens/facts.json) the answer contains.
python tools/hydra_ask.py --base http://127.0.0.1:8090 --screen pytest_fail [--key-file f] [--filler-tokens 30000]"""
import argparse, base64, json, os, time, urllib.request

G = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
Q = {"pytest_fail": ("My test run is in the screenshot. Which test failed, in which file and line, and what were the "
                     "actual and expected values? Answer in two short lines.",
                     "Thanks. Is this a real bug or a float-comparison problem? One line, then the one-line fix."),
     "ts_error": ("My build output is in the screenshot. List each error: file, line and TypeScript error code.",
                  "Thanks. Which of the two errors would you fix first, and how? Two lines.")}
SYSTEM = ("You are a coding agent working in the user's repository. Be exact: quote file names, line numbers and "
          "values as they appear.")

ap = argparse.ArgumentParser()
ap.add_argument("--base", required=True); ap.add_argument("--screen", required=True)
ap.add_argument("--key-file", default=""); ap.add_argument("--filler-tokens", type=int, default=0)
ap.add_argument("--max-tokens", type=int, default=4096)
a = ap.parse_args()
key = open(a.key_file).read().strip() if a.key_file else ""
facts = json.load(open(os.path.join(G, "data", "screens", "facts.json")))[a.screen]
if "facts" in facts:  # make_screens_hard.py entries carry their own questions
    Q[a.screen], facts = facts["q"], facts["facts"]
img = base64.b64encode(open(os.path.join(G, "data", "screens", a.screen + ".png"), "rb").read()).decode()
msgs = [{"role": "system", "content": SYSTEM}]
if a.filler_tokens:  # earlier agent work: a long file read into the conversation
    src = open(os.path.join(G, "tools", "vl_bench.py"), encoding="utf-8").read()
    text = (src + "\n") * (a.filler_tokens * 4 // len(src) + 1)
    msgs += [{"role": "user", "content": "Read this file for later:\n" + text[: a.filler_tokens * 4]},
             {"role": "assistant", "content": "Read. Ready for the next step."}]
msgs.append({"role": "user", "content": [{"type": "image_url", "image_url": {"url": "data:image/png;base64," + img}},
                                         {"type": "text", "text": Q[a.screen][0]}]})
for turn in (1, 2):
    h = {"Content-Type": "application/json"}
    if key:
        h["Authorization"] = "Bearer " + key
    body = {"messages": msgs, "max_tokens": a.max_tokens}
    t0 = time.time()
    d = json.load(urllib.request.urlopen(urllib.request.Request(a.base + "/v1/chat/completions", json.dumps(body).encode(), h),
                                         timeout=3600))
    wall = time.time() - t0
    ans = d["choices"][0]["message"].get("content") or ""
    norm = lambda s: s.lower().replace(",", "").replace("_", "")   # 1,947 = 1947; 30_000 = 30000; case
    hit = {k: (norm(v) in norm(ans)) for k, v in facts.items()}
    print(json.dumps({"turn": turn, "screen": a.screen, "wall_s": round(wall, 1), "facts_hit": sum(hit.values()),
                      "facts": len(hit), "missed": [facts[k] for k, v in hit.items() if not v],
                      "prompt_n": d.get("timings", {}).get("prompt_n"), "answer": ans[:400]}), flush=True)
    msgs += [{"role": "assistant", "content": ans}, {"role": "user", "content": Q[a.screen][1]}]
