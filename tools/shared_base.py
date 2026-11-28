"""F3: do the LFM3 models share a backbone? For each pair of models: tensors with the same name and shape, the
fraction of byte-identical tensors, and the cosine similarity of the dequantized weights per tensor. Baseline: the
cosine between two different layers of the same tensor kind in one model (what "unrelated" looks like).
python tools/shared_base.py <gguf-py dir> <models dir> <out json>"""
import itertools, json, os, re, sys

sys.path.insert(0, sys.argv[1])
import numpy as np
from gguf import GGUFReader
from gguf.quants import dequantize

MODELS = {
    "text": "LFM3-1.7B-Q4_K_M.gguf",
    "vl": "LFM3-VL-2B-Q4_K_M.gguf",
    "audio": "LFM3-Audio-2B-Q4_K_M.gguf",
    "omni": "LFM3-Omni-2B-Q4_K_M.gguf",
    "d1": "d1-2B-Q4_K_M.gguf",
    "d1omni": "d1-Omni-2B-Q8_0.gguf",
}
D = sys.argv[2]
OUT = sys.argv[3]


def load(path):
    r = GGUFReader(path)
    t = {}
    for x in r.tensors:
        t[x.name] = x
    arch = None
    for f in r.fields.values():
        if f.name == "general.architecture":
            arch = bytes(f.parts[f.data[0]]).decode()
    return arch, t


def deq(x):
    return dequantize(x.data, x.tensor_type).astype(np.float32).ravel()


def cos(a, b):
    na, nb = np.linalg.norm(a), np.linalg.norm(b)
    return float(a @ b / (na * nb)) if na > 0 and nb > 0 else float("nan")


info, tens = {}, {}
for k, f in MODELS.items():
    arch, t = load(os.path.join(D, f))
    tens[k] = t
    info[k] = {"file": f, "arch": arch, "n_tensors": len(t),
               "params_m": round(sum(int(np.prod(x.shape)) for x in t.values()) / 1e6, 1)}
    print(k, info[k], flush=True)

result = {"models": info, "pairs": {}, "baseline": {}}
# baseline: different layers, same tensor kind, inside the text model
blk = re.compile(r"blk\.(\d+)\.(.+)")
kinds = {}
for name, x in tens["text"].items():
    m = blk.match(name)
    if m and len(x.shape) == 2:
        kinds.setdefault((m.group(2), tuple(int(s) for s in x.shape)), []).append(name)
bl = []
for (kind, shape), names in list(kinds.items())[:12]:
    if len(names) >= 2:
        bl.append(cos(deq(tens["text"][names[0]]), deq(tens["text"][names[1]])))
result["baseline"] = {"different_layers_same_kind_cos_mean": float(np.nanmean(bl)) if bl else None, "n": len(bl)}
print("baseline", result["baseline"], flush=True)

for a, b in itertools.combinations(MODELS, 2):
    ta, tb = tens[a], tens[b]
    common = [n for n in ta if n in tb and tuple(ta[n].shape) == tuple(tb[n].shape)]
    same_type = [n for n in common if ta[n].tensor_type == tb[n].tensor_type]
    ident = [n for n in same_type if np.array_equal(np.asarray(ta[n].data), np.asarray(tb[n].data))]
    cs = []
    for n in common:
        if len(ta[n].shape) < 2:
            continue
        cs.append(cos(deq(ta[n]), deq(tb[n])))
    cs = np.array([c for c in cs if c == c])
    r = {"common_tensors": len(common), "only_a": len(ta) - len(common), "only_b": len(tb) - len(common),
         "byte_identical": len(ident),
         "cos_matrices": {"n": int(cs.size), "median": float(np.median(cs)) if cs.size else None,
                          "p10": float(np.percentile(cs, 10)) if cs.size else None,
                          "frac_ge_0.99": float((cs >= 0.99).mean()) if cs.size else None,
                          "frac_ge_0.9": float((cs >= 0.9).mean()) if cs.size else None}}
    result["pairs"][f"{a}-{b}"] = r
    print(a, b, r, flush=True)
json.dump(result, open(OUT, "w"), indent=1)
