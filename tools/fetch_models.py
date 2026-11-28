"""Fetch the LFM3 GGUF set used by the first study into models/ and check each file's SHA-256 against Hugging Face.
python tools/fetch_models.py [models dir]"""
import hashlib, json, os, sys, time, urllib.request

FILES = [
    ("LFM3-1.7B-GGUF",     "LFM3-1.7B-Q4_K_M.gguf"),
    ("LFM3-VL-2B-GGUF",    "LFM3-VL-2B-Q4_K_M.gguf"),
    ("LFM3-VL-2B-GGUF",    "mmproj-LFM3-VL-2B-Q8_0.gguf"),
    ("LFM3-Audio-2B-GGUF", "LFM3-Audio-2B-Q4_K_M.gguf"),
    ("LFM3-Audio-2B-GGUF", "mmproj-LFM3-Audio-2B-Q8_0.gguf"),
    ("LFM3-Omni-2B-GGUF",  "LFM3-Omni-2B-Q4_K_M.gguf"),
    ("LFM3-Omni-2B-GGUF",  "mmproj-LFM3-Omni-2B-Q8_0.gguf"),
    ("d1-2B-GGUF",         "d1-2B-Q4_K_M.gguf"),
    ("d1-2B-GGUF",         "mmproj-d1-2B-Q8_0.gguf"),
    ("d1-Omni-2B-GGUF",    "d1-Omni-2B-Q8_0.gguf"),
    ("d1-Omni-2B-GGUF",    "mmproj-d1-Omni-2B-Q8_0.gguf"),
]
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "models")
os.makedirs(OUT, exist_ok=True)


def expected(repo):
    with urllib.request.urlopen(f"https://huggingface.co/api/models/LiquidAI/{repo}/tree/main", timeout=60) as r:
        return {f["path"]: (f.get("size"), (f.get("lfs") or {}).get("oid")) for f in json.load(r)}


manifest = []
cache = {}
for repo, name in FILES:
    if repo not in cache:
        cache[repo] = expected(repo)
    size, sha = cache[repo][name]
    path = os.path.join(OUT, name)
    if not (os.path.exists(path) and os.path.getsize(path) == size):
        t0 = time.time()
        tmp = path + ".part"
        with urllib.request.urlopen(f"https://huggingface.co/LiquidAI/{repo}/resolve/main/{name}", timeout=600) as r, open(tmp, "wb") as f:
            while True:
                b = r.read(1 << 22)
                if not b:
                    break
                f.write(b)
        os.replace(tmp, path)
        print(f"downloaded {name}: {size / 1e9:.2f} GB in {time.time() - t0:.0f} s", flush=True)
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 24), b""):
            h.update(b)
    ok = h.hexdigest() == sha
    manifest.append({"repo": "LiquidAI/" + repo, "file": name, "size": size, "sha256": h.hexdigest(), "matches_hf": ok})
    print(f"{name}: sha256 {'OK' if ok else 'MISMATCH'}", flush=True)
json.dump(manifest, open(os.path.join(OUT, "manifest.json"), "w"), indent=1)
print("all match:", all(m["matches_hf"] for m in manifest))
