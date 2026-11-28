"""VRAM lease cycle (docs/research/hydra-20261029, L): the brain (Bonsai, lease build) gives VRAM back, the lean VL head
starts on the GPU and answers one image, later the head stops and the brain takes the VRAM back. Each step timed.
python tools/lease_cycle.py up   --bonsai http://127.0.0.1:18080 --key-file <api_key.txt> --out <dir>
python tools/lease_cycle.py down --bonsai http://127.0.0.1:18080 --key-file <api_key.txt> --out <dir>
up: lease, start the head, one image (cold: the first request), print one JSON line; the head keeps running (pid in
<out>/head.pid). down: stop the head (that pid), return the lease, print one JSON line. The key goes in a header only."""
import argparse, base64, json, os, subprocess, sys, time, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vl_bench

G = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
SRV = r"C:\Users\owner\Projects\build-tinnin\bin\llama-server.exe"
HEAD_PORT = 18092


def post(url, body, key=None, timeout=600):
    h = {"Content-Type": "application/json"}
    if key:
        h["Authorization"] = "Bearer " + key
    return json.load(urllib.request.urlopen(urllib.request.Request(url, json.dumps(body).encode(), h), timeout=timeout))


def vram_used():
    out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"], capture_output=True,
                         text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    return int(out.split()[0])


def up(a, key):
    r = {"step": "up", "vram_before": vram_used()}
    t0 = time.time()
    r["lease"] = post(a.bonsai + "/kv-tier", {"lease": True}, key)
    r["lease_wall_ms"] = round(1000 * (time.time() - t0))
    r["vram_leased"] = vram_used()
    t1 = time.time()
    log = open(os.path.join(a.out, "head.server.log"), "w")
    p = subprocess.Popen([SRV, "-m", os.path.join(G, "models", "LFM3-VL-2B-Q4_K_M.gguf"), "--mmproj",
                          os.path.join(G, "models", "mmproj-LFM3-VL-2B-Q8_0.gguf"), "--port", str(HEAD_PORT), "-c", "4096",
                          "-np", "1", "-ngl", "99", "-fit", "off", "-lm", "none", "-ub", "256", "-b", "256",
                          "--temp", "0.1", "--top-k", "50", "--top-p", "1.0", "--min-p", "0", "--repeat-penalty", "1.1"],
                         stdout=log, stderr=subprocess.STDOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    open(os.path.join(a.out, "head.pid"), "w").write(str(p.pid))
    ok = False
    while time.time() - t1 < 120 and p.poll() is None:
        try:
            ok = b'"ok"' in urllib.request.urlopen(f"http://127.0.0.1:{HEAD_PORT}/health", timeout=2).read()
        except Exception:
            ok = False
        if ok:
            break
        time.sleep(0.05)
    r["head_start_ms"] = round(1000 * (time.time() - t1))
    r["head_up"] = ok
    r["head_exit"] = p.poll()
    if ok:
        for i, img, prompt, gt in vl_bench.items("chartqa", os.path.join(G, "data", "evals")):
            break
        img = vl_bench.as_png_or_jpeg(img)
        body = {"messages": [{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": f"data:{vl_bench.mime(img)};base64,{base64.b64encode(img).decode()}"}},
            {"type": "text", "text": prompt}]}], "temperature": 0.1, "max_tokens": 2048}
        t2 = time.time()
        d = post(f"http://127.0.0.1:{HEAD_PORT}/v1/chat/completions", body)
        r["image_ms"] = round(1000 * (time.time() - t2))
        r["answer"] = (d["choices"][0]["message"].get("content") or "")[-60:]
        r["gt"] = gt
        r["vram_with_head"] = vram_used()
    r["lease_to_answer_ms"] = round(1000 * (time.time() - t0))
    print(json.dumps(r), flush=True)


def down(a, key):
    r = {"step": "down", "vram_before": vram_used()}
    pid_file = os.path.join(a.out, "head.pid")
    if os.path.exists(pid_file):
        pid = int(open(pid_file).read())
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        os.remove(pid_file)
        time.sleep(1.0)
    r["vram_head_stopped"] = vram_used()
    t0 = time.time()
    r["return"] = post(a.bonsai + "/kv-tier", {"lease": False}, key)
    r["return_wall_ms"] = round(1000 * (time.time() - t0))
    r["vram_after"] = vram_used()
    print(json.dumps(r), flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["up", "down"])
    ap.add_argument("--bonsai", default="http://127.0.0.1:18080")
    ap.add_argument("--key-file", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    key = open(a.key_file).read().strip()
    (up if a.step == "up" else down)(a, key)
