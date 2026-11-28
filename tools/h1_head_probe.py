"""H1 (docs/research/hydra-20261029): one image request to a head, timed. Prints one JSON line: wall seconds, the
server's prompt (image + text) and decode timings, and the answer's first characters.
python tools/h1_head_probe.py --base http://127.0.0.1:18092 --name vl [--item 0]"""
import argparse, base64, json, os, sys, time, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vl_bench

ap = argparse.ArgumentParser()
ap.add_argument("--base", required=True); ap.add_argument("--name", required=True); ap.add_argument("--item", type=int, default=0)
a = ap.parse_args()
data = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "evals")
for i, img, prompt, gt in vl_bench.items("chartqa", data):
    if i == a.item:
        break
img = vl_bench.as_png_or_jpeg(img)
body = {"messages": [{"role": "user", "content": [
    {"type": "image_url", "image_url": {"url": f"data:{vl_bench.mime(img)};base64,{base64.b64encode(img).decode()}"}},
    {"type": "text", "text": prompt}]}], "temperature": 0.1, "max_tokens": 2048}
for warm in (True, False):  # the first request loads and warms; the second is the one reported
    t0 = time.time()
    req = urllib.request.Request(a.base + "/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"})
    d = json.load(urllib.request.urlopen(req, timeout=600))
    wall = time.time() - t0
t = d.get("timings", {})
print(json.dumps({"head": a.name, "item": a.item, "wall_s": round(wall, 2), "prompt_ms": round(t.get("prompt_ms", 0)),
                  "prompt_n": t.get("prompt_n"), "decode_tok_s": round(t.get("predicted_per_second", 0), 1),
                  "predicted_n": t.get("predicted_n"), "gt": gt,
                  "answer": (d["choices"][0]["message"].get("content") or "")[-80:]}))
