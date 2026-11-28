"""F7: is each fine-tune a low-rank change of its parent? BF16 safetensors, backbone 2D matrices of sampled layers.
Per matrix: relative delta norm |dW|/|W_parent|, share of delta energy in the top-r singular values (r = 16, 64,
256), and the rank for 90 % / 99 % of the energy. Baseline: a Gaussian matrix of the same shape (what full-rank
looks like). CPU only, 8 threads. python tools/f7_delta_rank.py <hf dir> <out jsonl>"""
import json, os, re, sys, time
import torch
from safetensors import safe_open

torch.set_num_threads(8)
HF, OUT = sys.argv[1:3]
PAIRS = [("LFM3-1.7B", "LFM3-1.7B-Base"), ("LFM3-VL-2B", "LFM3-1.7B-Base"), ("LFM3-Audio-2B", "LFM3-1.7B-Base"),
         ("LFM3-Omni-2B", "LFM3-1.7B-Base"), ("LFM3-Omni-2B", "LFM3-Audio-2B"), ("d1-2B", "LFM3-VL-2B"), ("d1-Omni-2B", "LFM3-Omni-2B")]
LAYERS = (0, 6, 12, 18, 23)
RANKS = (16, 64, 256)


def backbone(path):
    f = safe_open(path, "pt")
    out = {}
    for k in f.keys():
        m = re.match(r"model\.(?:language_model\.)?layers\.(\d+)\.(.+)$", k)
        if m and int(m[1]) in LAYERS:
            out[f"{m[1]}.{m[2]}"] = (f, k)
    return out


def stats(d):
    s = torch.linalg.svdvals(d)
    e = (s * s).cumsum(0) / (s * s).sum()
    return {f"e{r}": round(float(e[min(r, len(e)) - 1]), 4) for r in RANKS} | {
        "r90": int((e < 0.90).sum()) + 1, "r99": int((e < 0.99).sum()) + 1, "full": len(s)}


out = open(OUT, "a", newline="\n")
cache = {}
for child, parent in PAIRS:
    for n in (child, parent):
        if n not in cache:
            cache[n] = backbone(os.path.join(HF, n, "model.safetensors"))
    c, p = cache[child], cache[parent]
    for name in sorted(set(c) & set(p)):
        fc, kc = c[name]
        fp, kp = p[name]
        wc, wp = fc.get_tensor(kc).float(), fp.get_tensor(kp).float()
        if wc.dim() != 2 or wc.shape != wp.shape or min(wc.shape) < 256:
            continue
        t0 = time.time()
        d = wc - wp
        rec = {"run": "F7", "child": child, "parent": parent, "tensor": name, "shape": list(wc.shape),
               "rel_delta": round(float(d.norm() / wp.norm()), 4), **stats(d)}
        g = torch.randn_like(d)
        rec["gauss"] = {k: v for k, v in stats(g).items() if k.startswith("e")}
        rec["s"] = round(time.time() - t0, 1)
        print(json.dumps(rec), flush=True)
        out.write(json.dumps(rec) + "\n")
print("F7 done")
