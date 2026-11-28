import json, os, subprocess, sys, time, urllib.request
import psutil
B = r"C:\Users\owner\Projects\build-30254"
M = r"C:\Users\owner\Projects\tinnin\models\LFM3-1.7B-Q4_K_M.gguf"
D = os.path.dirname(os.path.abspath(__file__))
ini = os.path.join(D, "preset.ini")
open(ini, "w").write("version = 1\n\n[*]\nc = 2048\n\n" + "".join(f"[m{i}]\nmodel = {M}\nload-on-startup = true\n\n" for i in (1, 2)))
def case(build, mx):
    log = os.path.join(D, f"{build}_max{mx}.log")
    f = open(log, "w")
    p = subprocess.Popen([os.path.join(B, build, "llama-server.exe"), "--models-preset", ini, "--models-max", str(mx), "--port", "8896"], stdout=f, stderr=subprocess.STDOUT, creationflags=0x08000000)
    t0, res = time.time(), None
    while time.time() - t0 < 90:
        if p.poll() is not None:
            res = f"exited {p.returncode}"; break
        try:
            d = json.loads(urllib.request.urlopen("http://127.0.0.1:8896/models", timeout=2).read())["data"]
            st = {m["id"]: (m["status"]["value"] if isinstance(m["status"], dict) else m["status"]) for m in d}
            if all(v == "loaded" for v in st.values()):
                res = f"running, loaded: {sorted(st)}"; break
        except Exception:
            pass
        time.sleep(0.5)
    kids = psutil.Process(p.pid).children(recursive=True) if p.poll() is None else []
    if p.poll() is None:
        p.terminate()
        try: p.wait(20)
        except subprocess.TimeoutExpired: p.kill()
    for k in kids:
        try: k.kill()
        except psutil.Error: pass
    f.close()
    err = [l.strip() for l in open(log, errors="replace") if "exceeds models_max" in l]
    print(json.dumps({"build": build, "models_max": mx, "result": res, "error_line": err[0][-90:] if err else None}))
    time.sleep(2)
for build, mx in (("base", 0), ("fix", 0), ("base", 1), ("fix", 1), ("fix", 2)):
    case(build, mx)
