"""Fetch single files of Hugging Face datasets into data/evals/<name>/ with resume and size + SHA-256 check.
Files are data only (parquet/tsv); nothing here runs them. python tools/fetch_ds.py <out dir> <org/repo:path>..."""
import hashlib, json, os, sys, time, urllib.request
OUT = sys.argv[1]
for spec in sys.argv[2:]:
    repo, path = spec.split(":", 1)
    meta = {f["path"]: f for f in json.load(urllib.request.urlopen(f"https://huggingface.co/api/datasets/{repo}/tree/main/{os.path.dirname(path)}", timeout=60))}[path]
    size, sha = meta["size"], (meta.get("lfs") or {}).get("oid")
    d = os.path.join(OUT, repo.split("/")[1])
    os.makedirs(d, exist_ok=True)
    dst = os.path.join(d, path.replace("/", "__"))
    part = dst + ".part"
    for attempt in range(20):
        have = os.path.getsize(part) if os.path.exists(part) else 0
        if os.path.exists(dst) or have == size:
            break
        try:
            req = urllib.request.Request(f"https://huggingface.co/datasets/{repo}/resolve/main/{path}", headers={"Range": f"bytes={have}-"} if have else {})
            with urllib.request.urlopen(req, timeout=120) as r, open(part, "ab" if have else "wb") as o:
                while b := r.read(1 << 22):
                    o.write(b)
        except Exception as e:
            print(f"  retry {attempt + 1}: {type(e).__name__}", flush=True)
            time.sleep(3 + attempt * 2)
    if not os.path.exists(dst):
        h = hashlib.sha256(open(part, "rb").read()).hexdigest() if sha else None
        if os.path.getsize(part) != size or (sha and h != sha):
            print(f"{spec}: FAIL size/hash", flush=True)
            continue
        os.replace(part, dst)
    print(f"{spec}: OK {size / 1e6:.1f} MB", flush=True)
