"""F2: the upstream router as the baseline for switching. Four phases, each with its own router on port 8899:
  A  all six loaded at startup: total VRAM, then one warm request each
  B  cold start: a request to a model that is not loaded (GGUF in the OS file cache), then a warm one, then unload
  C  sleep: --sleep-idle-seconds 5, wait until the model sleeps, then the time to wake it with a request
  D  --models-max 2 and a sequence that alternates three models (every request is a switch)
Text-generating models get a streamed chat request (thinking off); time to first token (TTFT) is the first delta
with content or reasoning. Decision models (d1, d1-Omni) get POST /models/load and a poll until "loaded".
python tools/f2_router.py <engine bin> <models dir> <out dir>"""
import json, os, subprocess, sys, time, urllib.error, urllib.request
import psutil

BIN, MD, OUT = sys.argv[1:4]
os.makedirs(OUT, exist_ok=True)
PORT = 8899
URL = f"http://127.0.0.1:{PORT}"
MODELS = {  # name: (model file, encoder file, generates text)
    "text": ("LFM3-1.7B-Q4_K_M.gguf", None, True),
    "vl": ("LFM3-VL-2B-Q4_K_M.gguf", "mmproj-LFM3-VL-2B-Q8_0.gguf", True),
    "audio": ("LFM3-Audio-2B-Q4_K_M.gguf", "mmproj-LFM3-Audio-2B-Q8_0.gguf", True),
    "omni": ("LFM3-Omni-2B-Q4_K_M.gguf", "mmproj-LFM3-Omni-2B-Q8_0.gguf", True),
    "d1": ("d1-2B-Q4_K_M.gguf", "mmproj-d1-2B-Q8_0.gguf", False),
    "d1omni": ("d1-Omni-2B-Q8_0.gguf", "mmproj-d1-Omni-2B-Q8_0.gguf", False),
}
LOG = open(os.path.join(OUT, "f2.log"), "a", encoding="utf-8")
RUNS = open(os.path.join(OUT, "f2_runs.jsonl"), "a", encoding="utf-8", newline="\n")


def say(*a):
    s = time.strftime("%H:%M:%S ") + " ".join(str(x) for x in a)
    print(s, flush=True)
    LOG.write(s + "\n")
    LOG.flush()


def record(rec):
    rec["run"] = "F2"
    say(json.dumps(rec)[:600])
    RUNS.write(json.dumps(rec) + "\n")
    RUNS.flush()


def vram_mib():
    out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"], capture_output=True, text=True).stdout
    return int(out.split()[0])


def write_preset(path, startup, extra_global=None):
    lines = ["version = 1", "", "[*]", "c = 8192", "np = 1", "ngl = 99", "reasoning = off", "stop-timeout = 5"]
    for k, v in (extra_global or {}).items():
        lines.append(f"{k} = {v}")
    for name, (mf, enc, _) in MODELS.items():
        lines += ["", f"[{name}]", f"model = {os.path.abspath(os.path.join(MD, mf))}"]
        if enc:
            lines.append(f"mmproj = {os.path.abspath(os.path.join(MD, enc))}")
        lines.append(f"load-on-startup = {'true' if startup else 'false'}")
    open(path, "w", encoding="utf-8").write("\n".join(lines) + "\n")


def get(path, timeout=5):
    return json.loads(urllib.request.urlopen(URL + path, timeout=timeout).read())


def post(path, body, timeout=600):
    req = urllib.request.Request(URL + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    return urllib.request.urlopen(req, timeout=timeout)


def statuses():
    try:
        d = get("/models")
    except Exception:
        return {}
    out = {}
    for m in d.get("data", []):
        st = m.get("status")
        out[m.get("id")] = st.get("value") if isinstance(st, dict) else st
    return out


def start_router(tag, preset, args):
    slog = open(os.path.join(OUT, f"f2_{tag}.router.log"), "w", encoding="utf-8", errors="replace")
    cmd = [os.path.join(BIN, "llama-server.exe"), "--models-preset", preset, "--port", str(PORT)] + args
    p = subprocess.Popen(cmd, stdout=slog, stderr=subprocess.STDOUT, creationflags=0x08000000)
    for _ in range(120):
        time.sleep(0.5)
        if p.poll() is not None:
            raise RuntimeError(f"router exited {p.returncode}")
        if statuses():
            return p, slog
    raise RuntimeError("router did not answer /models")


def stop_router(p, slog):
    kids = []
    try:
        kids = psutil.Process(p.pid).children(recursive=True)
    except psutil.Error:
        pass
    p.terminate()
    try:
        p.wait(20)
    except subprocess.TimeoutExpired:
        p.kill()
    for k in kids:  # kill only this router's own children, by PID
        try:
            k.kill()
        except psutil.Error:
            pass
    slog.close()
    time.sleep(3)


def chat_ttft(model, prompt="Say hello in five words.", max_tokens=16):
    body = {"model": model, "messages": [{"role": "user", "content": prompt}], "max_tokens": max_tokens,
            "temperature": 0, "stream": True}
    t0 = time.time()
    ttft, text = None, ""
    try:
        r = post("/v1/chat/completions", body)
        for raw in r:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:") or line == "data: [DONE]":
                continue
            ch = json.loads(line[5:]).get("choices") or [{}]
            d = ch[0].get("delta", {})
            piece = (d.get("content") or "") + (d.get("reasoning_content") or "")
            if piece and ttft is None:
                ttft = time.time() - t0
            text += d.get("content") or ""
        return {"ttft_s": round(ttft, 3) if ttft else None, "total_s": round(time.time() - t0, 3), "answer": text[:120]}
    except urllib.error.HTTPError as e:
        return {"error": f"HTTP {e.code}: {e.read()[:200]!r}", "total_s": round(time.time() - t0, 3)}


def load_wait(model):
    t0 = time.time()
    try:
        post("/models/load", {"model": model}, timeout=60).read()
    except urllib.error.HTTPError as e:
        return {"error": f"HTTP {e.code}: {e.read()[:200]!r}"}
    while time.time() - t0 < 120:
        if statuses().get(model) == "loaded":
            return {"load_s": round(time.time() - t0, 3)}
        time.sleep(0.05)
    return {"error": "timeout", "load_s": round(time.time() - t0, 3)}


def unload_wait(model):
    t0 = time.time()
    try:
        post("/models/unload", {"model": model}, timeout=60).read()
    except urllib.error.HTTPError as e:
        return {"error": f"HTTP {e.code}"}
    while time.time() - t0 < 60:
        if statuses().get(model) not in ("loaded", "loading", "unloading"):
            return {"unload_s": round(time.time() - t0, 3)}
        time.sleep(0.05)
    return {"error": "timeout"}


def request(model):
    return chat_ttft(model) if MODELS[model][2] else load_wait(model)


preset = os.path.join(OUT, "f2_preset.ini")
phases = sys.argv[4].split(",") if len(sys.argv) > 4 else ["A", "B", "C", "D"]

if "A" in phases:
    base = vram_mib()
    write_preset(preset, startup=True)
    t0 = time.time()
    p, slog = start_router("A", preset, ["--models-max", "6"])
    while time.time() - t0 < 180 and sum(v == "loaded" for v in statuses().values()) < len(MODELS):
        time.sleep(0.25)
    st = statuses()
    record({"phase": "A", "what": "all six at startup", "loaded": sum(v == "loaded" for v in st.values()),
            "statuses": st, "all_loaded_s": round(time.time() - t0, 2), "vram_mib": vram_mib() - base, "vram_base_mib": base})
    for m in MODELS:
        if MODELS[m][2]:
            record({"phase": "A", "what": "warm request", "model": m, **chat_ttft(m)})
    stop_router(p, slog)

if "B" in phases:
    write_preset(preset, startup=False)
    p, slog = start_router("B", preset, ["--models-max", "6"])
    for rep in range(3):
        for m in MODELS:
            cold = request(m)
            warm = chat_ttft(m) if MODELS[m][2] else {}
            un = unload_wait(m)
            record({"phase": "B", "what": "cold then warm", "rep": rep, "model": m, "cold": cold, "warm": warm, **un})
    stop_router(p, slog)

if "C" in phases:
    write_preset(preset, startup=False, extra_global={"sleep-idle-seconds": 5})
    p, slog = start_router("C", preset, ["--models-max", "6"])
    for rep in range(3):
        for m in ("text", "omni", "d1"):
            first = request(m)
            t0 = time.time()
            asleep = False
            while time.time() - t0 < 30:
                try:
                    if get(f"/props?model={m}").get("is_sleeping"):
                        asleep = True
                        break
                except Exception:
                    pass
                time.sleep(0.25)
            vr = vram_mib()
            if MODELS[m][2]:
                wake = chat_ttft(m)
            else:  # a decision model wakes on a task; use one plain completion request
                t1 = time.time()
                try:
                    post("/v1/completions", {"model": m, "prompt": "Hi", "max_tokens": 1}).read()
                    wake = {"total_s": round(time.time() - t1, 3)}
                except urllib.error.HTTPError as e:
                    wake = {"error": f"HTTP {e.code}: {e.read()[:200]!r}", "total_s": round(time.time() - t1, 3)}
            record({"phase": "C", "what": "wake from sleep", "rep": rep, "model": m, "first": first,
                    "slept": asleep, "sleep_wait_s": round(time.time() - t0, 2), "vram_mib_while_asleep": vr, "wake": wake})
            unload_wait(m)
    stop_router(p, slog)

if "D" in phases:
    write_preset(preset, startup=False)
    p, slog = start_router("D", preset, ["--models-max", "2"])
    seq = ["text", "vl", "omni"] * 5
    for i, m in enumerate(seq):
        r = chat_ttft(m)
        st = statuses()
        record({"phase": "D", "what": "max 2, rotate 3", "i": i, "model": m, **r,
                "loaded_after": sorted(k for k, v in st.items() if v == "loaded"), "vram_mib": vram_mib()})
    # control: two models only, same max 2, so no switch after the first two
    for i, m in enumerate(["text", "vl"] * 4):
        r = chat_ttft(m)
        record({"phase": "D", "what": "max 2, rotate 2 (control)", "i": i, "model": m, **r})
    stop_router(p, slog)

say("F2 done")
