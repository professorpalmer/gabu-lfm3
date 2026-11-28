"""Final teardown: pull /root/lab/out of every box to lab/pulled/<label>-final-<time>/, then destroy it. A box whose pull
fails is still destroyed when --force is given (teardown must leave nothing billing). Ends with the instance count.
python tools/lab_final.py [--force]"""
import io, os, subprocess, sys, tarfile, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lab

force = "--force" in sys.argv
DEADLINE = "06:30"  # a box still running its job waits until then (the reaper takes finished ones meanwhile)
while time.strftime("%H:%M") < DEADLINE:
    busy = []
    for full, b in lab.boxes().items():
        if b.get("actual_status") == "running":
            try:
                if lab.sh(b, lab.BUSY, check=False, timeout=60).strip() == "busy":
                    busy.append(full)
            except Exception:
                pass
    if not busy:
        break
    print(time.strftime("%H:%M"), "waiting for", " ".join(sorted(busy)), flush=True)
    time.sleep(300)
for full, b in sorted(lab.boxes().items()):
    label = full[len("gabu-"):]
    ok = False
    if b.get("actual_status") == "running":
        dest = os.path.join(lab.PULLED, f"{label}-final-{time.strftime('%m%d-%H%M')}")
        try:
            r = subprocess.run(["ssh", *lab.ssh_args(b), "tar czf - -C /root/lab out"], capture_output=True,
                               stdin=subprocess.DEVNULL, timeout=1800)
            os.makedirs(dest, exist_ok=True)
            lab.untar(r.stdout, dest)
            ok = True
            print(f"gabu-{label}: pulled {len(r.stdout) / 1e6:.1f} MB to {dest}")
        except Exception as e:
            print(f"gabu-{label}: pull failed ({type(e).__name__})")
    if ok or force or b.get("actual_status") != "running":
        lab.destroy(label, b)
left = lab.boxes()
print(f"instances left: {len(left)} {sorted(left)}")
