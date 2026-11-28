"""F5a: where does a cold start go? Start llama-server alone with debug logs and timestamps, wait for /health, stop
it (by its own PID). Writes the full log; the caller reads the timeline. python tools/f5_timeline.py <bin> <model>
<mmproj or -> <log> [extra args...]"""
import json, subprocess, sys, time, urllib.request
BIN, M, MP, LOGF = sys.argv[1:5]
extra = sys.argv[5:]
cmd = [BIN + "/llama-server.exe", "-m", M, "--port", "8897", "-ngl", "99", "-c", "8192", "-np", "1", "-lv", "4", "--log-timestamps"] + extra
if MP != "-":
    cmd += ["--mmproj", MP]
f = open(LOGF, "w", encoding="utf-8", errors="replace")
t0 = time.time()
p = subprocess.Popen(cmd, stdout=f, stderr=subprocess.STDOUT, creationflags=0x08000000)
ok = None
while time.time() - t0 < 60 and p.poll() is None:
    try:
        if json.loads(urllib.request.urlopen("http://127.0.0.1:8897/health", timeout=1).read()).get("status") == "ok":
            ok = round(time.time() - t0, 3)
            break
    except Exception:
        time.sleep(0.01)
p.terminate()
try:
    p.wait(20)
except subprocess.TimeoutExpired:
    p.kill()
f.close()
print(json.dumps({"health_s": ok, "args": extra}))
