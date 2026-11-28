"""Fetch full LiquidAI repos (BF16 safetensors + configs) into <out>/<repo>/, resume cut downloads, check size and
LFS SHA-256. Repo code files are kept as data only; nothing here imports or runs them.
python tools/fetch_hf.py <out dir> <repo>...   (repo may be "Org/name:file" to fetch one file into <out>/)"""
import hashlib, json, os, sys, time, urllib.request

def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as o:
        for b in iter(lambda: o.read(1 << 24), b""):
            h.update(b)
    return h.hexdigest()

def fetch(url, p, size, sha):
    if os.path.exists(p) and os.path.getsize(p) == size and (not sha or sha256(p) == sha):
        return "OK (had it)"
    if os.path.exists(p):
        os.remove(p)
    part = p + ".part"
    t0 = time.time()
    for attempt in range(30):
        have = os.path.getsize(part) if os.path.exists(part) else 0
        if have == size:
            break
        try:
            req = urllib.request.Request(url, headers={"Range": f"bytes={have}-"} if have else {})
            with urllib.request.urlopen(req, timeout=120) as r, open(part, "ab" if have else "wb") as o:
                if have and r.status != 206:
                    o.truncate(0)
                while b := r.read(1 << 22):
                    o.write(b)
        except Exception as e:
            print(f"  retry {attempt + 1} at {have / 1e9:.2f} GB: {type(e).__name__}", flush=True)
            time.sleep(min(30, 2 + attempt * 2))
    if os.path.getsize(part) != size:
        return f"SIZE FAIL {os.path.getsize(part)} != {size}"
    if sha and sha256(part) != sha:
        os.remove(part)
        return "MISMATCH (deleted)"
    os.replace(part, p)
    return f"OK {size / 1e9:.2f} GB in {time.time() - t0:.0f} s" if size > 1e8 else "OK"

OUT = sys.argv[1]
for spec in sys.argv[2:]:
    if ":" in spec:
        repo, name = spec.split(":")
        tree = [f for f in json.load(urllib.request.urlopen(f"https://huggingface.co/api/models/{repo}/tree/main", timeout=60)) if f["path"] == name]
        d = OUT
    else:
        repo = "LiquidAI/" + spec
        tree = [f for f in json.load(urllib.request.urlopen(f"https://huggingface.co/api/models/{repo}/tree/main", timeout=60)) if f["type"] == "file"]
        d = os.path.join(OUT, spec)
    os.makedirs(d, exist_ok=True)
    for f in tree:
        res = fetch(f"https://huggingface.co/{repo}/resolve/main/{f['path']}", os.path.join(d, f["path"]), f["size"], (f.get("lfs") or {}).get("oid"))
        if f["size"] > 1e7 or not res.startswith("OK"):
            print(f"{repo}/{f['path']}: {res}", flush=True)
    print(f"{spec}: done", flush=True)
