"""Bring up one rented box and start its work: wait for running, copy the prebuilt engine, run box_setup.sh, then start
either a shard queue or a suite run. Usage:
  python tools/lab_bringup.py <label> <engine tgz> queue "<queue line>" ["<queue line>" ...]
  python tools/lab_bringup.py <label> <engine tgz> suite <model> <tag> <bonsai|gabu> [profile json] [plan file on box]
Queue line format: see lab/box/queue.sh."""
import os, shlex, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lab

label, eng, mode, rest = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:]
say = lambda *m: print(time.strftime("%H:%M"), *m, flush=True)
first_id = None
for i in range(80):
    b = lab.boxes().get("gabu-" + label, {})
    first_id = first_id or b.get("id")
    if b.get("id") and b.get("id") != first_id:  # our box is gone and a new one took the label: not ours to set up
        sys.exit(f"{label}: instance {first_id} is gone; {b.get('id')} is another box")
    if b.get("actual_status") == "running":
        try:
            if "ok" in lab.sh(b, "echo ok", check=False, timeout=60):
                break
        except subprocess.TimeoutExpired:
            pass
    time.sleep(30)
else:
    sys.exit(f"{label} never came up")
say(label, "running", b.get("gpu_name"), b.get("cpu_name"))
lab.sh(b, "mkdir -p /root/lab/engine && tar xzf - -C /root/lab/engine", stdin=open(eng, "rb").read(), timeout=900)
say("engine:", lab.sh(b, "/root/lab/engine/build/bin/llama-server --version 2>&1 | tail -1", check=False).strip())
subprocess.run([sys.executable, os.path.join(os.path.dirname(__file__), "lab.py"), "push", label], check=True)
for i in range(120):
    time.sleep(60)
    tail = lab.sh(b, "tail -3 /root/lab/setup.log", check=False, timeout=60)
    if "SETUP OK" in tail:
        break
else:
    sys.exit("setup did not finish:\n" + tail)
say("SETUP OK")
lab.start_work(b, label, " ".join(shlex.quote(x) for x in [mode, *rest]))
say("work started:", mode, rest[0] if mode == "queue" else rest[1])
time.sleep(900)  # 15 min of decode, then the first speed read
subprocess.run([sys.executable, os.path.join(os.path.dirname(__file__), "lab.py"), "speed"])
