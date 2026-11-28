"""F1: each LFM3 model alone in llama-server on this card: VRAM at load, one greedy answer per modality it takes,
then llama-bench pp512 / tg128 of its text backbone. Starts its own server on port 8898 and stops only that.
python tools/f1_per_model.py <engine bin> <models dir> <out dir>"""
import base64, io, json, math, os, struct, subprocess, sys, time, urllib.request, wave

BIN, MD, OUT = sys.argv[1:4]
os.makedirs(OUT, exist_ok=True)
PORT = 8898
MODELS = [  # name, model file, encoder file, modalities to test
    ("text", "LFM3-1.7B-Q4_K_M.gguf", None, ["text"]),
    ("vl", "LFM3-VL-2B-Q4_K_M.gguf", "mmproj-LFM3-VL-2B-Q8_0.gguf", ["text", "image"]),
    ("audio", "LFM3-Audio-2B-Q4_K_M.gguf", "mmproj-LFM3-Audio-2B-Q8_0.gguf", ["text", "audio"]),
    ("omni", "LFM3-Omni-2B-Q4_K_M.gguf", "mmproj-LFM3-Omni-2B-Q8_0.gguf", ["text", "image", "audio"]),
    ("d1", "d1-2B-Q4_K_M.gguf", "mmproj-d1-2B-Q8_0.gguf", []),
    ("d1omni", "d1-Omni-2B-Q8_0.gguf", "mmproj-d1-Omni-2B-Q8_0.gguf", []),
]
LOG = open(os.path.join(OUT, "f1.log"), "a", encoding="utf-8")
RUNS = open(os.path.join(OUT, "f1_runs.jsonl"), "a", encoding="utf-8", newline="\n")


def say(*a):
    s = time.strftime("%H:%M:%S ") + " ".join(str(x) for x in a)
    print(s, flush=True)
    LOG.write(s + "\n")
    LOG.flush()


def vram_mib():
    out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"], capture_output=True, text=True).stdout
    return int(out.split()[0])


def test_image_b64():
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (448, 448), "white")
    d = ImageDraw.Draw(im)
    d.ellipse((100, 100, 348, 348), fill=(220, 30, 30))
    d.rectangle((20, 20, 90, 90), fill=(30, 60, 220))
    b = io.BytesIO()
    im.save(b, "PNG")
    return base64.b64encode(b.getvalue()).decode()


def test_audio_b64():
    # 1.5 s: a 440 Hz tone, then 0.5 s of silence, then a 880 Hz tone (16 kHz mono 16-bit)
    sr, frames = 16000, []
    for f0, dur in ((440, 1.5), (0, 0.5), (880, 1.5)):
        for i in range(int(sr * dur)):
            frames.append(int(12000 * math.sin(2 * math.pi * f0 * i / sr)) if f0 else 0)
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(struct.pack("<%dh" % len(frames), *frames))
    return base64.b64encode(b.getvalue()).decode()


def chat(content, max_tokens=80):
    body = {"messages": [{"role": "user", "content": content}], "max_tokens": max_tokens, "temperature": 0}
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    t0 = time.time()
    try:
        r = json.loads(urllib.request.urlopen(req, timeout=600).read())
        return r["choices"][0]["message"].get("content", ""), round(time.time() - t0, 2), r.get("timings", {})
    except urllib.error.HTTPError as e:
        return f"HTTP {e.code}: {e.read()[:300]!r}", round(time.time() - t0, 2), {}


PROMPTS = {
    "text": "In two sentences, what does a GPU tensor core do?",
    "image": [{"type": "text", "text": "What shapes and colors are in this image? Answer in one sentence."},
              {"type": "image_url", "image_url": {"url": "data:image/png;base64," + test_image_b64()}}],
    "audio": [{"type": "text", "text": "Describe this audio clip in one sentence."},
              {"type": "input_audio", "input_audio": {"data": test_audio_b64(), "format": "wav"}}],
}

for name, mf, enc, mods in MODELS:
    base = vram_mib()
    cmd = [os.path.join(BIN, "llama-server.exe"), "-m", os.path.join(MD, mf), "--port", str(PORT), "-ngl", "99", "-c", "8192", "-np", "1"]
    if enc:
        cmd += ["--mmproj", os.path.join(MD, enc)]
    slog = os.path.join(OUT, f"f1_{name}.server.log")
    f = open(slog, "w", encoding="utf-8", errors="replace")
    t0 = time.time()
    p = subprocess.Popen(cmd, stdout=f, stderr=subprocess.STDOUT, creationflags=0x08000000)
    ok = False
    for _ in range(240):
        time.sleep(0.5)
        if p.poll() is not None:
            break
        try:
            if json.loads(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=2).read()).get("status") == "ok":
                ok = True
                break
        except Exception:
            pass
    load_s = round(time.time() - t0, 1)
    rec = {"run": "F1", "model": name, "file": mf, "encoder": enc, "health": ok, "load_s": load_s}
    if ok:
        rec["vram_mib"] = vram_mib() - base
        for m in mods:
            ans, s, tm = chat(PROMPTS[m])
            rec[m] = {"answer": ans[:300], "s": s, "prompt_n": tm.get("prompt_n"), "predicted_per_second": tm.get("predicted_per_second")}
    p.terminate()
    try:
        p.wait(30)
    except Exception:
        p.kill()
    f.close()
    txt = open(slog, encoding="utf-8", errors="replace").read()
    rec["cuda_errors"] = txt.count("CUDA error")
    say(json.dumps(rec)[:900])
    RUNS.write(json.dumps(rec) + "\n")
    RUNS.flush()
    time.sleep(2)

for name, mf, _, _ in MODELS:
    out = subprocess.run([os.path.join(BIN, "llama-bench.exe"), "-m", os.path.join(MD, mf), "-ngl", "99", "-fa", "on", "-p", "512", "-n", "128", "-r", "2", "-o", "jsonl"],
                         capture_output=True, text=True, errors="replace")
    for l in out.stdout.splitlines():
        if l.startswith("{"):
            e = json.loads(l)
            rec = {"run": "F1-bench", "model": name, "n_prompt": e["n_prompt"], "n_gen": e["n_gen"], "tok_s": round(e["avg_ts"], 1), "gpu": e["gpu_info"]}
            say(json.dumps(rec))
            RUNS.write(json.dumps(rec) + "\n")
    if not out.stdout.strip():
        say("bench", name, "no output:", out.stderr[-300:])
say("F1 done")
