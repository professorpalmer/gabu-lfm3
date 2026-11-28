"""Hydra proxy: an OpenAI-compatible endpoint in front of the brain (Bonsai, the lease build) that gives it eyes.
A harness points at this proxy. A chat request with images: every image the proxy has not read yet goes to the VL
head, which is dormant (no process, no VRAM) until then: the brain leases VRAM (POST /kv-tier), the lean VL head
starts on the GPU, reads each new image, stops, the lease returns, and the brain gets the request with each image
replaced by the head's reading. Readings are cached by image hash (harnesses send old screenshots again every turn).
Requests without images pass through unchanged (streaming too). docs/research/hydra-20261029.
python tools/hydra_proxy.py --brain http://127.0.0.1:8080 --tier http://127.0.0.1:18080 --key-file <api_key.txt>
                            --port 8090 --log <jsonl>
The brain's key goes in the upstream header only; clients of the proxy send none (it listens on 127.0.0.1)."""
import argparse, base64, hashlib, json, os, subprocess, threading, time, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

G = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
SRV = r"C:\Users\owner\Projects\build-tinnin\bin\llama-server.exe"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
READ_PROMPT = ("You are the eyes of a coding agent that cannot see this image. Write what it shows so the agent can "
               "act on it: first copy every piece of visible text exactly (code, error messages, file names, numbers, "
               "UI labels), keeping lines and indentation; then describe the layout and anything else that matters "
               "(highlighted or selected items, colors that carry meaning, charts and their values). No guessing.")
READ_Q = ("You are the eyes of a coding agent that cannot see this image. The agent's question about it: {q} "
          "Copy exactly the visible text that matters for this question (code, errors, names, numbers, labels), say "
          "what is selected or highlighted if it matters, then answer the question in one line. Be brief. No guessing.")


class Eyes:
    """The VL head, woken per request under a VRAM lease of the brain."""

    def __init__(self, a, key):
        self.a, self.key, self.lock, self.cache = a, key, threading.Lock(), {}

    def _post(self, url, body, key=None, timeout=600):
        h = {"Content-Type": "application/json"}
        if key:
            h["Authorization"] = "Bearer " + key
        return json.load(urllib.request.urlopen(urllib.request.Request(url, json.dumps(body).encode(), h), timeout=timeout))

    def read(self, urls, questions=None):
        """urls: data URLs (questions: the user's text next to each). Returns ({hash: reading}, timings) for all of
        them; wakes the head only for new ones."""
        self.questions = {hashlib.sha1(u.encode()).hexdigest(): q for u, q in zip(urls, questions or [""] * len(urls))}
        keys = {hashlib.sha1(u.encode()).hexdigest(): u for u in urls}
        new = [k for k in keys if k not in self.cache]
        t = {"images": len(keys), "new": len(new)}
        if new:
            with self.lock:
                new = [k for k in new if k not in self.cache]
                if new:
                    t.update(self._wake_and_read({k: keys[k] for k in new}))
        return {k: self.cache.get(k, "(the image could not be read)") for k in keys}, t

    def _wake_and_read(self, todo):
        t = {}
        t0 = time.time()
        leased = False
        try:
            r = self._post(self.a.tier + "/kv-tier", {"lease": True}, self.key)
            leased = r.get("moved_mib", -1) >= 0
        except Exception as e:  # no lease build or no lease env: the head still runs if VRAM allows
            t["lease_error"] = str(e)[:120]
        t["lease_ms"] = round(1000 * (time.time() - t0))
        t1 = time.time()
        p = subprocess.Popen([SRV, "-m", os.path.join(G, "models", "LFM3-VL-2B-Q4_K_M.gguf"), "--mmproj",
                              os.path.join(G, "models", "mmproj-LFM3-VL-2B-Q8_0.gguf"), "--port", str(self.a.head_port),
                              "-c", "8192", "-np", "1", "-ngl", "99", "-fit", "off", "-lm", "none", "-ub", "256", "-b", "256",
                              "--temp", "0.1", "--top-k", "50", "--top-p", "1.0", "--min-p", "0", "--repeat-penalty", "1.1"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NOWIN)
        try:
            up = False
            while time.time() - t1 < 60 and p.poll() is None and not up:
                try:
                    up = b'"ok"' in urllib.request.urlopen(f"http://127.0.0.1:{self.a.head_port}/health", timeout=2).read()
                except Exception:
                    time.sleep(0.05)
            t["head_start_ms"] = round(1000 * (time.time() - t1))
            t2 = time.time()
            for k, url in todo.items():
                if not up:
                    break
                q = self.questions.get(k, "") if self.a.read == "question" else ""
                prompt = READ_Q.format(q=q) if q else READ_PROMPT
                think = self.a.head_think == "on"   # LFM3-VL thinks by default (its template: enable_thinking)
                body = {"messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": url}},
                                                                   {"type": "text", "text": prompt}]}],
                        "temperature": 0.1, "max_tokens": 3000 if think else (800 if q else 1500),
                        "chat_template_kwargs": {"enable_thinking": think}}
                d = self._post(f"http://127.0.0.1:{self.a.head_port}/v1/chat/completions", body)
                m = d["choices"][0]["message"]
                # a reply cut inside its thinking has no content: the thinking still holds what the head read
                self.cache[k] = ((m.get("content") or "").strip() or (m.get("reasoning_content") or "").strip()[-4000:])
                t.setdefault("reading_chars", []).append(len(self.cache[k]))
            t["read_ms"] = round(1000 * (time.time() - t2))
        finally:
            p.kill()
            p.wait()
            if leased:
                t3 = time.time()
                try:
                    self._post(self.a.tier + "/kv-tier", {"lease": False}, self.key)
                except Exception as e:
                    t["return_error"] = str(e)[:120]
                t["return_ms"] = round(1000 * (time.time() - t3))
        t["eyes_ms"] = round(1000 * (time.time() - t0))
        return t


def image_urls(req, with_questions=False):
    out, qs = [], []
    for m in req.get("messages") or []:
        if isinstance(m.get("content"), list):
            text = " ".join(p.get("text", "") for p in m["content"] if isinstance(p, dict) and p.get("type") == "text")
            for part in m["content"]:
                if isinstance(part, dict) and part.get("type") == "image_url":
                    u = part.get("image_url")
                    u = u.get("url") if isinstance(u, dict) else u
                    if isinstance(u, str) and u.startswith("data:"):
                        out.append(u)
                        qs.append(text.strip())
    return (out, qs) if with_questions else out


def replace_images(req, readings):
    for m in req.get("messages") or []:
        if isinstance(m.get("content"), list):
            parts = []
            for part in m["content"]:
                if isinstance(part, dict) and part.get("type") == "image_url":
                    u = part.get("image_url")
                    u = u.get("url") if isinstance(u, dict) else u
                    k = hashlib.sha1(u.encode()).hexdigest() if isinstance(u, str) else None
                    if k in readings:
                        part = {"type": "text", "text": "[image, as read by the vision head]\n" + readings[k] + "\n[end of image]"}
                parts.append(part)
            m["content"] = parts


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    a = eyes = None
    log_lock = threading.Lock()

    def log_message(self, *x):
        pass

    def _log(self, rec):
        if self.a.log:
            with self.log_lock, open(self.a.log, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec) + "\n")

    def _upstream(self, method, body=None):
        h = {"Authorization": "Bearer " + self.eyes.key}
        if body is not None:
            h["Content-Type"] = "application/json"
        return urllib.request.urlopen(urllib.request.Request(self.a.brain + self.path, body, h, method=method), timeout=3600)

    def _relay(self, r):
        self.send_response(r.status)
        ctype = r.headers.get("Content-Type", "application/json")
        self.send_header("Content-Type", ctype)
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        while True:
            chunk = r.read1(65536) if hasattr(r, "read1") else r.read(65536)
            if not chunk:
                break
            self.wfile.write(b"%x\r\n%s\r\n" % (len(chunk), chunk))
            self.wfile.flush()
        self.wfile.write(b"0\r\n\r\n")

    def _error(self, e):
        if isinstance(e, urllib.error.HTTPError):
            data = e.read()
            self.send_response(e.code)
        else:
            data = json.dumps({"error": {"message": str(e), "type": "proxy_error"}}).encode()
            self.send_response(502)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        try:
            self._relay(self._upstream("GET"))
        except Exception as e:
            self._error(e)

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        rec = {"t": time.strftime("%H:%M:%S"), "path": self.path}
        if self.path.rstrip("/").endswith("/chat/completions"):
            try:
                req = json.loads(body)
                urls, qs = image_urls(req, True)
                if urls:
                    readings, rec["eyes"] = self.eyes.read(urls, qs)
                    replace_images(req, readings)
                    body = json.dumps(req).encode()
            except Exception as e:
                rec["eyes_error"] = str(e)[:200]
        self._log(rec)
        try:
            self._relay(self._upstream("POST", body))
        except Exception as e:
            self._error(e)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--brain", default="http://127.0.0.1:8080", help="the brain's OpenAI endpoint (the Bonsai layer)")
    ap.add_argument("--tier", default="http://127.0.0.1:18080", help="the brain's llama-server (POST /kv-tier)")
    ap.add_argument("--key-file", required=True)
    ap.add_argument("--port", type=int, default=8090)
    ap.add_argument("--head-port", type=int, default=18092)
    ap.add_argument("--log", default="")
    ap.add_argument("--read", choices=["full", "question"], default="full",
                    help="full: copy all text of the image; question: the user's question goes to the head too (shorter)")
    ap.add_argument("--head-think", choices=["on", "off"], default="off", help="the VL head's thinking (H2-0b)")
    a = ap.parse_args()
    Handler.a = a
    Handler.eyes = Eyes(a, open(a.key_file).read().strip())
    print(f"hydra proxy on http://127.0.0.1:{a.port} -> brain {a.brain}, eyes: LFM3-VL-2B (dormant)", flush=True)
    ThreadingHTTPServer(("127.0.0.1", a.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
