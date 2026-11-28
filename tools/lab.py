"""Gabu lab: rented GPU boxes on Vast.ai for quality and agent runs (speed runs stay on the rig).
Every rent and destroy is logged in lab/rentals.jsonl with its price. The Vast API key is read by the vastai CLI from
its own config; this tool never reads or prints it.

python tools/lab.py offers                       Ada boxes that fit (sm_89, 12 GB+, 4+ CPU, 16+ GB RAM)
python tools/lab.py up <offer id> <label>        rent one box (on-demand, CUDA devel image, 80 GB disk)
python tools/lab.py ls                           our boxes: state, ssh, $/h
python tools/lab.py push <label>                 copy lab/box + layer + fetch tool, start box_setup.sh
python tools/lab.py sync <label>...                copy the bundle again (no setup restart)
python tools/lab.py sh <label> <command...>      run a command on the box
python tools/lab.py job <label> <model> <config> [slots]   start run_arm.sh (detached)
python tools/lab.py shards <label> <model> <config> <total> <i,j,..> [tag]   run_shards.sh (env SERVER_EXTRA, LAYER_RULES)
python tools/lab.py suite <label> <model> <tag> <bonsai|gabu> [profile json]   Bonsai long-exact-work suite, raw vs layer
python tools/lab.py pull <label> <config> <dest dir>       copy /root/lab/out/<config> back
python tools/lab.py down <label>...              destroy (not stop: stopped boxes still bill for disk)
python tools/lab.py reap [grace s]               pull + destroy boxes idle on two checks grace apart (default 600)
python tools/lab.py hunt                         give lab/worklist.txt items to idle boxes, rent boxes for the rest
python tools/lab.py speed [label...]             per-slot decode tok/s of each box's newest job (a slow host shows here)"""
import io, json, os, re, shlex, subprocess, sys, tarfile, time

if os.name == "nt":  # a detached bringup has no console: without this every ssh / vastai call flashes a new window
    class _NoWindow(subprocess.Popen):
        def __init__(self, *a, **k):
            if not k.get("creationflags", 0) & getattr(subprocess, "DETACHED_PROCESS", 0):
                k["creationflags"] = k.get("creationflags", 0) | subprocess.CREATE_NO_WINDOW
            super().__init__(*a, **k)
    subprocess.Popen = _NoWindow

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG = os.path.join(ROOT, "lab", "rentals.jsonl")
KEY = os.path.expanduser("~/.ssh/gabu_lab")
KNOWN = os.path.join(ROOT, "lab", ".known_hosts")
IMAGE = "nvidia/cuda:12.4.1-devel-ubuntu22.04"
ENGINE = os.environ.get("LAB_ENGINE", os.path.join(ROOT, "lab", "engine-bin-39febd2ad-sm89.tgz"))  # prebuilt llama-server (gitignored)
# Two tiers (The owner 2026-10-28: 12 GB cards only, as on the rig; shared hosts change time-limited results).
# gate: whole machine (no other tenant), 12 GB Ada. Every number we adopt or publish comes from the rig or this tier.
# screen: a 12 GB Ada share on a fast desktop CPU (Ryzen / Core). Explore only; a win there passes again on gate.
# Never: old server Xeons (one slow core caps llama-server: 26-36 tok/s per slot against 45+), hosts in China.
BASE = "compute_cap=890 gpu_ram>=11 gpu_ram<=12.5 rentable=true cuda_vers>=12.4 cpu_ram>=16 disk_space>=80 inet_down>=200 reliability>0.95"
QUERY = {"gate": BASE + " gpu_frac>=0.99", "screen": BASE, "any": BASE}  # any: jobs with no time limit in scoring
FAST_CPU = re.compile(r"Ryzen|Core|Threadripper|EPYC 9|EPYC 7.7.F|Xeon.*w[3579]-", re.I)
# no AVX2 (pre-Haswell Xeons): the prebuilt engine cannot start there (box c, X5660, 2026-10-28: llama-server never ran)
NO_AVX2 = re.compile(r"X5\d{3}|L5\d{3}|X3\d{3}|E5-\d{4}[A-Z]?(?!\s*v[3-9])|E7-\d{4}(?!\s*v[3-9])|Opteron", re.I)


def offers(tier):
    out = []
    for o in vast("search", "offers", QUERY[tier], "-o", "dph_total"):
        if "CN" in (o.get("geolocation") or "") or "China" in (o.get("geolocation") or ""):
            continue
        if tier == "screen" and not FAST_CPU.search(o.get("cpu_name") or ""):
            continue
        if NO_AVX2.search(o.get("cpu_name") or ""):
            continue
        out.append(o)
    return out


def vast(*args):
    r = subprocess.run(["vastai", *args, "--raw"], capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"vastai {args[0]} failed: {r.stderr.strip() or r.stdout.strip()}")
    try:
        return json.loads(r.stdout)
    except json.JSONDecodeError:
        return {"text": r.stdout.strip()}


def log(rec):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": time.strftime("%Y-%m-%dT%H:%M:%S"), **rec}) + "\n")


def boxes():
    """Never an empty answer on an API error (hunt would requeue the work of live boxes): retry, then raise."""
    for i in range(6):
        r = vast("show", "instances")
        if isinstance(r, list):
            return {x.get("label"): x for x in r if (x.get("label") or "").startswith("gabu-")}
        time.sleep(10 * (i + 1))
    raise RuntimeError(f"vastai show instances: no list after 6 tries: {str(r)[:200]}")


def box(label):
    b = boxes().get("gabu-" + label)
    if not b:
        sys.exit(f"no box gabu-{label}")
    return b


def ssh_args(b):
    port = ((b.get("ports") or {}).get("22/tcp") or [{}])[0].get("HostPort")
    host, port = (b["public_ipaddr"], port) if port else (b["ssh_host"], b["ssh_port"])
    return ["-i", KEY, "-p", str(port), "-o", "StrictHostKeyChecking=accept-new", "-o", f"UserKnownHostsFile={KNOWN}",
            "-o", "ConnectTimeout=20", "-o", "ServerAliveInterval=30", f"root@{host}"]


def sh(b, cmd, stdin=None, check=True, timeout=600):
    r = subprocess.run(["ssh", *ssh_args(b), cmd], input=stdin, stdin=None if stdin is not None else subprocess.DEVNULL,
                       capture_output=True, timeout=timeout)
    if check and r.returncode:
        sys.exit(f"ssh failed ({r.returncode}): {r.stderr.decode(errors='replace')[-800:]}")
    return r.stdout.decode(errors="replace")


def bundle():
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        files = [(os.path.join(dp, f), "bundle/" + os.path.relpath(os.path.join(dp, f), os.path.join(ROOT, "lab", "box")).replace(os.sep, "/"))
                 for dp, _, fs in os.walk(os.path.join(ROOT, "lab", "box")) for f in fs]
        files += [(os.path.join(ROOT, "tools", f), "bundle/" + f) for f in ("gabu_layer.py", "fetch_hf.py", "fetch_ds.py", "vl_bench.py")]
        for src, arc in files:
            data = open(src, "rb").read()
            if arc.endswith((".sh", ".py")):  # Windows edits can leave CRLF; bash on the box breaks on it
                data = data.replace(b"\r\n", b"\n")
            ti = tarfile.TarInfo(arc); ti.size = len(data); ti.mode = 0o755 if arc.endswith(".sh") else 0o644; ti.mtime = time.time()
            t.addfile(ti, io.BytesIO(data))
    return buf.getvalue()


IDLE = os.path.join(ROOT, "lab", ".idle.json")
PULLED = os.path.join(ROOT, "lab", "pulled")
# a box is busy while any of these runs; the brackets keep pgrep from matching its own shell
BUSY = "pgrep -f '[l]lama-server|[r]un_shards.sh|[r]un_suite.sh|[r]un_bench.sh|[r]un_arm.sh|[q]ueue.sh|[b]ox_setup.sh|[a]ppworld.cli' > /dev/null && echo busy || echo idle"


def destroy(label, b):
    vast("destroy", "instance", str(b["id"]), "-y")
    hours = (time.time() - (b.get("start_date") or time.time())) / 3600
    cost = hours * (b.get("dph_total") or 0)
    log({"event": "down", "label": label, "instance": b["id"], "gpu": b.get("gpu_name"), "dph": b.get("dph_total"),
         "hours": round(hours, 2), "cost_est": round(cost, 2)})
    print(f"destroyed gabu-{label} after {hours:.2f} h, about ${cost:.2f}")


WORK = os.path.join(ROOT, "lab", "worklist.txt")
PENDING = os.path.join(ROOT, "lab", ".bringup.json")
RETIRE = os.path.join(ROOT, "lab", "retire.txt")  # labels of boxes that get no new work (slow or shared hosts)


def start_work(b, label, item):
    """item: 'queue <queue line>' (lab/box/queue.sh format) or 'suite <model> <tag> <layer> [profile json] [plan]'."""
    mode, *rest = shlex.split(item)
    if mode == "queue":
        sh(b, "cat > /root/lab/out/queue.txt", stdin=(" ".join(rest) + "\n").encode())
        sh(b, "cd /root/lab && mkdir -p out && setsid -f bash bundle/queue.sh - out/queue.txt > out/queue.log 2>&1 < /dev/null")
    elif mode == "suite":
        model, tag, layer = rest[:3]
        profile = rest[3] if len(rest) > 3 else ""
        plan = rest[4] if len(rest) > 4 else ""
        sh(b, f"cd /root/lab && mkdir -p out && setsid -f bash bundle/run_suite.sh {model} {tag} {layer} '{profile}' {plan} "
              f"> out/{tag}.job.log 2>&1 < /dev/null")
    elif mode == "bench":  # bench <HF repo> <model> <mmproj> <tag> <benches> [slots] [sampling json] [server flags] [shard k/n]
        sh(b, f"cd /root/lab && mkdir -p out && setsid -f bash bundle/run_bench.sh {' '.join(shlex.quote(x) for x in rest[:9])} "
              f"> out/{rest[3]}.job.log 2>&1 < /dev/null")
    else:
        raise ValueError(item)
    log({"event": "work", "label": label, "item": item, "gpu": b.get("gpu_name"), "cpu": b.get("cpu_name")})


def tier_of(b):
    return "gate" if (b.get("gpu_frac") or 0) >= 0.99 else "screen"


def hunt(max_boxes=14, max_dph=1.5):
    """Give lab/worklist.txt items ('<gate|screen> <item>', top first) to idle set-up boxes of that tier, then rent new
    boxes of that tier for what is left (lab_bringup.py runs detached: engine, setup, then the item)."""
    if not os.path.exists(WORK):
        return
    lines = [l.strip() for l in open(WORK, encoding="utf-8") if l.strip() and not l.startswith("#")]
    pending = json.load(open(PENDING)) if os.path.exists(PENDING) else {}
    live = boxes()
    retired = set(open(RETIRE).read().split()) if os.path.exists(RETIRE) else set()  # no new work: the reaper takes them
    keep = {}
    for k, v in pending.items():  # v = [rent time, worklist line]; a box that died before its job started gives the line back
        t0, line = v if isinstance(v, list) else (v, None)
        if "gabu-" + k not in live:
            if line:
                lines.insert(0, line)
                print(f"gabu-{k} is gone before its job started: requeued {line}")
        elif time.time() - t0 < 3600:
            log_path = os.path.join(ROOT, "lab", f"bringup-{k}.log")
            started = os.path.exists(log_path) and "work started" in open(log_path, encoding="utf-8", errors="replace").read()
            if not started:  # once its job runs, the box is an ordinary box: it takes the next item when idle
                keep[k] = [t0, line]
    pending = keep
    for full, b in sorted(live.items()):
        label = full[len("gabu-"):]
        if not lines or label in pending or label in retired or b.get("actual_status") != "running":
            continue
        if (b.get("dph_total") or 0) > 0.6:  # an expensive box ends its job and goes to the reaper; new work rents cheaper
            continue
        tier = tier_of(b)
        mine = [l for l in lines if l.split(None, 1)[0] in (tier, "any")]
        if not mine:
            continue
        try:
            st = sh(b, BUSY + "; grep -c 'SETUP OK' /root/lab/setup.log", check=False, timeout=60).split()
        except subprocess.TimeoutExpired:
            continue
        if st[:2] == ["idle", "1"]:
            start_work(b, label, mine[0].split(None, 1)[1])
            lines.remove(mine[0])
            print(f"gabu-{label}: started {mine[0]}")
    used = {k[len("gabu-"):] for k in live}
    for tier in ("gate", "screen", "any"):
        for l in [l for l in lines if l.split(None, 1)[0] == tier]:
            if len(used) >= max_boxes:
                break
            o = next((o for o in offers(tier) if o["num_gpus"] == 1 and o["dph_total"] <= max_dph), None)
            if not o:
                break
            label = next(c for c in "hijklmnopqrstuvwxyzacdf" if c not in used)
            r = vast("create", "instance", str(o["id"]), "--image", IMAGE, "--disk", "80", "--ssh", "--direct", "--label", "gabu-" + label)
            log({"event": "up", "label": label, "offer": o["id"], "instance": r.get("new_contract"), "tier": tier, "by": "hunt"})
            used.add(label)
            pending[label] = [time.time(), l]
            lines.remove(l)
            subprocess.Popen([sys.executable, os.path.join(ROOT, "tools", "lab_bringup.py"), label, ENGINE, *shlex.split(l.split(None, 1)[1])],
                             stdout=open(os.path.join(ROOT, "lab", f"bringup-{label}.log"), "w"), stderr=subprocess.STDOUT,
                             stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
            print(f"rented gabu-{label} ({tier}, {o['gpu_name']}, {o.get('cpu_name')}, ${o['dph_total']:.3f}/h) for {l}")
    with open(WORK, "w", encoding="utf-8") as f:
        f.write("".join(l + "\n" for l in lines))
    json.dump(pending, open(PENDING, "w"))


def untar(data, dest):
    """Extract a pulled tar; a member whose name Windows cannot hold (a CR from an old CRLF script, 10-29) is skipped."""
    t = tarfile.open(fileobj=io.BytesIO(data), mode="r:gz")
    ok = [m for m in t.getmembers() if not re.search(r'[\x00-\x1f<>:"|?*]', m.name)]
    t.extractall(dest, members=ok, filter="data")
    return len(t.getmembers()) - len(ok)


def reap(grace):
    """Destroy boxes that bill for nothing. Idle (no job, no setup) on two checks `grace` seconds apart: pull all of
    /root/lab/out to lab/pulled/<label>-<time>/ first, destroy only when the pull worked. Stuck in loading or created
    for 40 minutes: destroy (nothing to pull)."""
    state = json.load(open(IDLE)) if os.path.exists(IDLE) else {}
    pending = json.load(open(PENDING)) if os.path.exists(PENDING) else {}
    now = time.time()
    for full, b in sorted(boxes().items()):
        label = full[len("gabu-"):]
        age = (now - (b.get("start_date") or now)) / 60
        if b.get("actual_status") != "running":
            if age > 40:
                print(f"gabu-{label}: {b.get('actual_status')} for {age:.0f} min")
                destroy(label, b)
            continue
        if label in pending:  # in bringup (engine, setup): idle before its job starts is not idle
            continue
        try:
            st = sh(b, BUSY, check=False, timeout=60).strip()
        except subprocess.TimeoutExpired:
            st = ""
        key = f"{label}:{b['id']}"  # the idle clock is per instance: a new box that reuses a label starts a new one
        if st != "idle":  # busy, or no answer: keep it
            state.pop(key, None)
            continue
        first = state.setdefault(key, now)
        if now - first < grace:
            print(f"gabu-{label}: idle {now - first:.0f} s")
            continue
        dest = os.path.join(PULLED, f"{label}-{time.strftime('%m%d-%H%M')}")
        r = subprocess.run(["ssh", *ssh_args(b), "tar czf - -C /root/lab out setup.log"], capture_output=True,
                           stdin=subprocess.DEVNULL, timeout=1800)
        try:
            os.makedirs(dest, exist_ok=True)
            untar(r.stdout, dest)
        except Exception as e:
            print(f"gabu-{label}: pull failed ({type(e).__name__}), not destroyed")
            continue
        print(f"gabu-{label}: idle, pulled {len(r.stdout) / 1e6:.1f} MB to {dest}")
        out = os.path.join(dest, "out")
        partial = [d for d in (os.listdir(out) if os.path.isdir(out) else []) if os.path.isdir(os.path.join(out, d))
                   and re.match(r"(D|V|S|V4)-", d) and not os.path.exists(os.path.join(out, d, "DONE"))]
        if partial:  # the job died before its end (box z, 10-29): requeue the rest by hand
            print(f"gabu-{label}: PARTIAL (no DONE): {' '.join(partial)}")
        destroy(label, b)
        state.pop(key, None)
    live = {f"{k[len('gabu-'):]}:{v['id']}" for k, v in boxes().items()}
    json.dump({k: v for k, v in state.items() if k in live}, open(IDLE, "w"))


def main():
    cmd, a = sys.argv[1], sys.argv[2:]
    if cmd == "offers":
        for tier in ("gate", "screen"):
            for o in offers(tier)[:15]:
                print(tier, o["id"], f"{o['num_gpus']}x {o['gpu_name']:12s} ${o['dph_total']:.3f}/h frac {o.get('gpu_frac', 0):.2f}",
                      (o.get("cpu_name") or "")[:28], f"ram {o['cpu_ram'] / 1024:.0f}G", o.get("geolocation"))
    elif cmd == "up":
        offer, label = a
        r = vast("create", "instance", offer, "--image", IMAGE, "--disk", "80", "--ssh", "--direct", "--label", "gabu-" + label)
        log({"event": "up", "label": label, "offer": int(offer), "instance": r.get("new_contract"), "image": IMAGE})
        print("rented instance", r.get("new_contract"))
    elif cmd == "ls":
        for label, b in sorted(boxes().items()):
            print(label, b["id"], b.get("actual_status"), b.get("gpu_name"), f"${b.get('dph_total', 0):.3f}/h",
                  " ".join(ssh_args(b)[2:3] + ssh_args(b)[-1:]) if b.get("actual_status") == "running" else "")
    elif cmd == "push":
        b = box(a[0])
        sh(b, "pkill -f '[b]ox_setup.sh'; mkdir -p /root/lab && rm -rf /root/lab/bundle && tar xzf - -C /root/lab", stdin=bundle())
        sh(b, "cd /root/lab && setsid -f bash bundle/box_setup.sh > setup.log 2>&1 < /dev/null")
        print("setup started; log /root/lab/setup.log")
    elif cmd == "sync":  # new bundle files only; a running setup or job is not touched
        for label in a:
            sh(box(label), "mkdir -p /root/lab && tar xzf - -C /root/lab", stdin=bundle())
            print(f"synced gabu-{label}")
    elif cmd == "sh":
        print(sh(box(a[0]), " ".join(a[1:]), check=False), end="")
    elif cmd == "job":
        label, model, config = a[:3]
        slots = a[3] if len(a) > 3 else "4"
        b = box(label)
        sh(b, f"cd /root/lab && setsid -f bash bundle/run_arm.sh {model} {config} {slots} > out/{config}.job.log 2>&1 < /dev/null")
        log({"event": "job", "label": label, "model": model, "config": config, "slots": int(slots), "gpu": b.get("gpu_name")})
        print("job started")
    elif cmd == "shards":
        label, model, config, total, shards = a[:5]
        tag = a[5] if len(a) > 5 else config
        b = box(label)
        sh(b, f"cd /root/lab && mkdir -p out && SERVER_EXTRA='{os.environ.get('SERVER_EXTRA', '')}' LAYER_RULES='{os.environ.get('LAYER_RULES', 'code_in_text_rescue')}' setsid -f bash bundle/run_shards.sh "
              f"{model} {config} {total} {shards} {tag} > out/{tag}.job.log 2>&1 < /dev/null")
        log({"event": "shards", "label": label, "model": model, "config": config, "total": int(total), "shards": shards,
             "tag": tag, "server_extra": os.environ.get("SERVER_EXTRA", ""), "layer_rules": os.environ.get("LAYER_RULES", "code_in_text_rescue"), "gpu": b.get("gpu_name")})
        print("shards started")
    elif cmd == "suite":
        label, model, tag, layer = a[:4]
        profile = a[4] if len(a) > 4 else ""
        b = box(label)
        sh(b, f"cd /root/lab && mkdir -p out && setsid -f bash bundle/run_suite.sh {model} {tag} {layer} '{profile}' "
              f"> out/{tag}.job.log 2>&1 < /dev/null")
        log({"event": "suite", "label": label, "model": model, "tag": tag, "layer": layer, "profile": profile, "gpu": b.get("gpu_name")})
        print("suite started")
    elif cmd == "pull":
        label, config, dest = a
        os.makedirs(dest, exist_ok=True)
        data = subprocess.run(["ssh", *ssh_args(box(label)), f"tar czf - -C /root/lab/out {config}"], capture_output=True, check=True).stdout
        tarfile.open(fileobj=io.BytesIO(data), mode="r:gz").extractall(dest, filter="data")
        print(f"pulled {len(data) / 1e6:.1f} MB to {dest}")
    elif cmd == "down":
        for label in a:
            destroy(label, box(label))
    elif cmd == "reap":
        reap(float(a[0]) if a else 600)
    elif cmd == "hunt":
        hunt(int(os.environ.get("LAB_MAX_BOXES", "26")))
    elif cmd == "speed":
        # median of the last 40 decode timings in the newest server.log; on 2026-10-28 a shared host (box b) ran at 27
        # tok/s per slot against 45 on the other boxes: replace a box that is below 80 % of the median of the lab
        rows = {}
        for label, b in sorted(boxes().items()):
            if (a and label not in a) or b.get("actual_status") != "running":
                continue
            out = sh(b, "f=$(ls -t /root/lab/out/*/server.log 2>/dev/null | head -1); [ -n \"$f\" ] && echo $f && "
                        "grep -E ' eval time = ' $f | grep -v prompt | tail -40 | sed -E 's/.*, *([0-9.]+) tokens per second.*/\\1/'",
                     check=False, timeout=60).split()
            v = sorted(float(x) for x in out[1:] if x.replace(".", "", 1).isdigit())
            if v:
                rows[label] = (v[len(v) // 2], len(v), out[0].split("/")[-2])
        # compare only boxes on the same kind of job (L0-a with L0-e, not 8-slot shards with a 2-slot suite)
        kind = lambda job: job.split("-")[0]
        for label, (m, n, job) in rows.items():
            peers = sorted(r[0] for r in rows.values() if kind(r[2]) == kind(job))
            med = peers[len(peers) // 2]
            slow = len(peers) > 2 and m < 0.8 * med
            print(f"{label} {job:12s} {m:5.1f} tok/s per slot (n={n}, peers {len(peers)})" + ("  SLOW: replace" if slow else ""))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
