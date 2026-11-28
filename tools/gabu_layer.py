"""Gabu layer: an OpenAI-compatible proxy in front of llama-server. First rule (from the Bonsai layer lesson
"never let a right answer die in the wrong format"):

code-in-text rescue: when the client offers no tools and its conversation already carries ```python blocks (the
client runs code from the text, e.g. AppWorld's ReAct code agent), and the reply has no ```python block but has
LFM3 tool-call syntax, move the code out of the tool call into one ```python block. Nothing else is changed.

thinking_code_rescue (opt-in, --rules): same client test; when the reply still has no ```python block and the
thinking (reasoning_content) has one, the reply becomes the reply text plus the last ```python block of the thinking.

Every rewrite is logged (one JSON line) so a run can count how often each rule fired.
python tools/gabu_layer.py --upstream http://127.0.0.1:18092 --port 18093 --log <jsonl> [--rules a,b]"""
import argparse, json, re, threading, time, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TOOL_CALL = re.compile(r"<tool_call>(.*?)(?:</tool_call>|$)", re.S)
PARAM = re.compile(r"<parameter=[^>]*>\s*(.*?)\s*</parameter>", re.S)
FN_INLINE = re.compile(r"<function=(.*?)(?:\n?</parameter>|\n?</function>|$)", re.S)


def client_runs_code(req):
    if req.get("tools"):
        return False
    for m in req.get("messages") or []:
        c = m.get("content")
        text = c if isinstance(c, str) else " ".join(p.get("text", "") for p in c or [] if isinstance(p, dict))
        if "```python" in text:
            return True
    return False


FENCE = re.compile(r"```python\n(.*?)```", re.S)


def thinking_rescue(content, thinking):
    """Return (new_content, 1) or (None, 0)."""
    if "```python" in (content or "") or not thinking:
        return None, 0
    blocks = [b for b in FENCE.findall(thinking) if b.strip()]
    if not blocks:
        return None, 0
    head = (content or "").split("<tool_call>", 1)[0].rstrip()
    return (head + "\n\n```python\n" + blocks[-1].rstrip() + "\n```").strip(), 1


def rescue(content):
    """Return (new_content, n_blocks) or (None, 0) when the rule does not apply."""
    if not content or "```python" in content or "<tool_call>" not in content:
        return None, 0
    codes = []
    for block in TOOL_CALL.findall(content):
        params = [p for p in PARAM.findall(block) if p.strip()]
        if params:
            codes.append("\n".join(params))
            continue
        m = FN_INLINE.search(block)
        if m and m.group(1).strip():
            codes.append(m.group(1).strip())
    if not codes:
        return None, 0
    head = content.split("<tool_call>", 1)[0].rstrip()
    body = "```python\n" + "\n".join(codes) + "\n```"
    return (head + "\n\n" + body).strip(), len(codes)


class Handler(BaseHTTPRequestHandler):
    upstream = ""
    log = None
    rules = ("code_in_text_rescue",)
    lock = threading.Lock()

    def log_message(self, *a):
        pass

    def _forward(self, body=None):
        req = urllib.request.Request(self.upstream + self.path, data=body, method=self.command,
                                     headers={k: v for k, v in self.headers.items() if k.lower() in ("content-type", "authorization")})
        try:
            with urllib.request.urlopen(req, timeout=3600) as r:
                return r.status, r.read(), r.headers.get("Content-Type", "application/json")
        except urllib.error.HTTPError as e:
            return e.code, e.read(), "application/json"

    def _reply(self, status, data, ctype):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._reply(*self._forward())

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        status, data, ctype = self._forward(raw)
        if self.path.endswith("/chat/completions") and status == 200:
            try:
                req, resp = json.loads(raw), json.loads(data)
                if not req.get("stream") and client_runs_code(req):
                    msg = resp["choices"][0]["message"]
                    for rule in self.rules:
                        before = msg.get("content") or ""
                        if rule == "code_in_text_rescue":
                            new, n = rescue(before)
                        elif rule == "thinking_code_rescue":
                            new, n = thinking_rescue(before, msg.get("reasoning_content"))
                        else:
                            continue
                        if new is None:
                            continue
                        msg["content"] = new
                        data = json.dumps(resp).encode()
                        rec = {"t": round(time.time(), 2), "rule": rule, "blocks": n, "before": before[:400], "after": new[:400]}
                        with self.lock:
                            self.log.write(json.dumps(rec) + "\n")
                            self.log.flush()
            except Exception as e:  # never break a reply because of the layer
                with self.lock:
                    self.log.write(json.dumps({"t": time.time(), "layer_error": repr(e)[:300]}) + "\n")
                    self.log.flush()
        self._reply(status, data, ctype)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--upstream", default="http://127.0.0.1:18092")
    ap.add_argument("--port", type=int, default=18093)
    ap.add_argument("--log", required=True)
    ap.add_argument("--rules", default="code_in_text_rescue")
    a = ap.parse_args()
    Handler.upstream = a.upstream.rstrip("/")
    Handler.log = open(a.log, "a", encoding="utf-8")
    Handler.rules = tuple(r for r in a.rules.split(",") if r)
    ThreadingHTTPServer(("127.0.0.1", a.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
