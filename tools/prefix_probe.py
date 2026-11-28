"""Where does Marionette's request prefix change? GPU-free probe for the D re-prefill finding.

A scripted fake OpenAI server (stdlib, streams SSE) answers Marionette's real send loop: per user turn, one tool call
(read_file) then a final answer, each with reasoning. Every request body is saved; consecutive requests are diffed on
the rendered message list, so a change anywhere but the tail (the cache-killer for hybrid/recurrent models) shows up
with its position and the field that changed.

  <marionette>/.venv/Scripts/python.exe tools/prefix_probe.py --out data/prefix_probe
"""
from __future__ import annotations

import argparse
import http.server
import json
import os
import sys
import threading
import time
from pathlib import Path

GABU = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GABU / "tools"))
REQS: list = []
# --mix real: the action mix of a real D session on more-itertools (search, big read, test run, edit, re-run)
SCRIPTS = {
    "read": [("read_file", {"path": "a.py"})],
    "real": [("search_files", {"query": "def windowed"}),
             ("read_file", {"path": "more_itertools/more.py"}),
             ("run_command", {"command": "python -m pytest -q tests/test_more.py -x"}),
             ("edit_file", {"path": "a.py", "old_str": "x = 1", "new_str": "x = 1  # probe"}),
             ("read_file", {"path": "a.py"}),
             ("run_command", {"command": "python -m pytest -q tests/test_more.py -x"})],
}
SCRIPT: list = SCRIPTS["read"]


def sse(obj) -> bytes:
    return ("data: " + json.dumps(obj) + "\n\n").encode()


class Fake(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def do_GET(self):
        body = json.dumps({"object": "list", "data": [{"id": "fake", "object": "model",
                                                        "meta": {"n_ctx": 262144}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        REQS.append(req)
        msgs = req.get("messages") or []
        # per user turn: the scripted tool calls in order (SCRIPT), then a plain answer
        last_user = max((i for i, m in enumerate(msgs) if m.get("role") == "user"
                         and not str(m.get("content") or "").startswith("[Host control")), default=-1)
        done = sum(1 for m in msgs[last_user + 1:] if m.get("role") == "tool")
        call = done < len(SCRIPT) and bool(req.get("tools"))
        n = len(REQS)
        name, args = SCRIPT[done] if call else (None, None)
        reasoning = f"thinking for request {n}: look at the file first." if call else f"thinking {n}: done."
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Connection", "close")
        self.end_headers()
        base = {"id": f"c{n}", "object": "chat.completion.chunk", "created": int(time.time()), "model": "fake"}
        out = [dict(base, choices=[{"index": 0, "delta": {"role": "assistant", "reasoning_content": reasoning}}])]
        if call:
            out.append(dict(base, choices=[{"index": 0, "delta": {"content": "Reading the file."}}]))
            out.append(dict(base, choices=[{"index": 0, "delta": {"tool_calls": [{
                "index": 0, "id": f"call{n}", "type": "function",
                "function": {"name": name, "arguments": json.dumps(args)}}]}}]))
            out.append(dict(base, choices=[{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]))
        else:
            out.append(dict(base, choices=[{"index": 0, "delta": {"content": f"Done with turn (request {n})."}}]))
            out.append(dict(base, choices=[{"index": 0, "delta": {}, "finish_reason": "stop"}]))
        out.append(dict(base, choices=[], usage={"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120}))
        for o in out:
            self.wfile.write(sse(o))
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()
        self.close_connection = True


def first_diff(a: list, b: list):
    """First message index where b stops extending a, and what differs there."""
    for i, (x, y) in enumerate(zip(a, b)):
        if x != y:
            keys = sorted(k for k in set(x) | set(y) if x.get(k) != y.get(k))
            return i, x.get("role"), keys, {k: (str(x.get(k))[:120], str(y.get(k))[:120]) for k in keys}
    if len(b) < len(a):
        return len(b), "truncated", [], {}
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--turns", type=int, default=3)
    ap.add_argument("--mix", default="read", choices=sorted(SCRIPTS))
    ap.add_argument("--task", default="tz-topk", help="task repo to work in (comma list = chain repo)")
    a = ap.parse_args()
    global SCRIPT
    SCRIPT = SCRIPTS[a.mix]
    out = Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 18999), Fake)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    import mtasks
    import mar_task
    repo = out / "repo"
    mtasks.make(a.task, repo)
    (repo / "a.py").write_text("x = 1\n", encoding="utf-8")
    state = out / "state"
    os.environ["HARNESS_STATE_DIR"] = str(state)
    for k in ("HARNESS_REPO", "HARNESS_SWARM_ADAPTER", "CURSOR_API_KEY", "HARNESS_DRIVER"):
        os.environ.pop(k, None)
    spec, _ = mar_task.register_external(state, "http://127.0.0.1:18999/v1", "fake", "llama.cpp")
    from harness.config import HarnessConfig
    from harness.conversation import ConversationalSession
    from harness.providers import build_pilot
    cfg = HarnessConfig(repo=str(repo), swarm_adapter="demo", driver=spec, state_dir=str(state))
    cfg.max_context_tokens_pinned = False
    s = ConversationalSession(cfg)
    s.pilot = build_pilot(spec)
    os.environ[s.pilot.api_key_env] = "none"
    marks = []
    for t in range(a.turns):
        marks.append(len(REQS))
        for _ in s.send(f"Turn {t + 1}: look at a.py and tell me what it sets."):
            pass
    srv.shutdown()

    (out / "requests.jsonl").write_text("\n".join(json.dumps(r) for r in REQS), encoding="utf-8")
    print(f"{len(REQS)} requests; user turns start at request {[m + 1 for m in marks]}")
    for i in range(1, len(REQS)):
        prev, cur = REQS[i - 1].get("messages") or [], REQS[i].get("messages") or []
        d = first_diff(prev, cur)
        same_tools = REQS[i - 1].get("tools") == REQS[i].get("tools")
        tail = "extends the previous prompt" if d is None else (
            f"CHANGES message {d[0]} of {len(prev)} ({d[1]}), fields {d[2]}: {json.dumps(d[3])[:400]}")
        print(f"request {i + 1}: {len(cur)} msgs, tools same={same_tools}; {tail}")


if __name__ == "__main__":
    main()
