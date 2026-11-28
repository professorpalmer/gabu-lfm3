"""Q1: HumanEval 164 on LFM3-1.7B files, arms off and medium. One server at a time, stopped by its own PID.
python tools/q1_humaneval.py <engine bin> <models dir> <out dir>"""
import json, os, subprocess, sys, time, urllib.request
BIN, MD, OUT = sys.argv[1:4]
PORT = 18090
HERE = os.path.dirname(os.path.abspath(__file__))
PROBLEMS = os.path.join(HERE, "..", "data", "evals", "HumanEval.jsonl.gz")
for mf in ("LFM3-1.7B-QAD-Q4_0.gguf", "LFM3-1.7B-Q4_K_M.gguf"):
    tag = mf.replace("LFM3-1.7B-", "").replace(".gguf", "")
    log = open(os.path.join(OUT, f"q1_{tag}.server.log"), "w", encoding="utf-8", errors="replace")
    p = subprocess.Popen([os.path.join(BIN, "llama-server.exe"), "-m", os.path.join(MD, mf), "--port", str(PORT), "-c", "32768",
                          "-np", "1", "-ngl", "99", "-fit", "off", "-lm", "none"], stdout=log, stderr=subprocess.STDOUT, creationflags=0x08000000)
    try:
        for _ in range(120):
            time.sleep(0.5)
            try:
                if json.loads(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=2).read()).get("status") == "ok":
                    break
            except Exception:
                pass
        for arm, mt in (("off", 4096), ("medium", 20480)):
            out = os.path.join(OUT, f"q1_{tag}_{arm}")
            t0 = time.time()
            subprocess.run([sys.executable, os.path.join(HERE, "humaneval_run.py"), "--base", f"http://127.0.0.1:{PORT}", "--key-file", "",
                            "--problems", PROBLEMS, "--arm", arm, "--max-tokens", str(mt), "--out", out],
                           stdout=open(out + ".log", "w", encoding="utf-8"), stderr=subprocess.STDOUT)
            print(tag, arm, "done in", round(time.time() - t0), "s", flush=True)
    finally:
        p.terminate()
        try:
            p.wait(20)
        except subprocess.TimeoutExpired:
            p.kill()
        log.close()
        time.sleep(3)
print("Q1 done")
