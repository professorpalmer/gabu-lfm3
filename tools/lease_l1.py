"""L1 (docs/research/hydra-20261029): does a VRAM lease keep Bonsai's answers exact? A long prompt (so live KV cells
lie inside the leased band), greedy, prompt cache off, the same request before any lease (twice: the determinism
control), during a lease, after the return, and after a second lease + return. Prints one JSON line per run, then
the verdict. The key goes in a header only.
python tools/lease_l1.py --bonsai http://127.0.0.1:18080 --key-file <api_key.txt> --tokens 60000 --src <text file>"""
import argparse, json, subprocess, sys, time, urllib.request


def post(url, body, key, timeout=1800):
    h = {"Content-Type": "application/json", "Authorization": "Bearer " + key}
    return json.load(urllib.request.urlopen(urllib.request.Request(url, json.dumps(body).encode(), h), timeout=timeout))


ap = argparse.ArgumentParser()
ap.add_argument("--bonsai", default="http://127.0.0.1:18080")
ap.add_argument("--key-file", required=True)
ap.add_argument("--tokens", type=int, default=60000)
ap.add_argument("--src", required=True)
ap.add_argument("--n-predict", type=int, default=256)
a = ap.parse_args()
key = open(a.key_file).read().strip()
text = open(a.src, encoding="utf-8", errors="replace").read()
while len(text) < a.tokens * 6:
    text += "\n" + text
toks = post(a.bonsai + "/tokenize", {"content": text}, key)["tokens"][:a.tokens]
tail = post(a.bonsai + "/tokenize", {"content": "\n\nQuestion: list the names of the first ten functions defined above, one per line.\nAnswer:\n"}, key)["tokens"]
prompt = toks + tail


def run(name):
    t0 = time.time()
    d = post(a.bonsai + "/completion", {"prompt": prompt, "n_predict": a.n_predict, "temperature": 0, "top_k": 1,
                                         "cache_prompt": False, "return_tokens": True, "seed": 1}, key)
    r = {"run": name, "s": round(time.time() - t0, 1), "n_prompt": d.get("timings", {}).get("prompt_n"),
         "n": len(d.get("tokens") or []), "tokens": d.get("tokens"), "text_head": (d.get("content") or "")[:80]}
    print(json.dumps({k: v for k, v in r.items() if k != "tokens"}), flush=True)
    return r


def vram_used():
    out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"], capture_output=True,
                         text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    return int(out.split()[0])


def lease(on):
    before = vram_used()
    t0 = time.time()
    d = post(a.bonsai + "/kv-tier", {"lease": on}, key)
    d["wall_ms"] = round(1000 * (time.time() - t0))
    d["vram_used_before"], d["vram_used_after"] = before, vram_used()
    print(json.dumps({"kv_tier": d}), flush=True)


runs = [run("before1"), run("before2")]
lease(True); runs.append(run("during"))
lease(False); runs.append(run("after"))
lease(True); lease(False); runs.append(run("after2"))
ref = runs[0]["tokens"]
same = {r["run"]: r["tokens"] == ref for r in runs[1:]}
print(json.dumps({"identical_to_before1": same, "control_deterministic": same["before2"],
                  "verdict": "PASS" if all(same.values()) else "FAIL"}), flush=True)
