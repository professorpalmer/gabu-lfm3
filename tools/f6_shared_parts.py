"""F6: which parts are byte-identical between models? Encoders (mmproj files) pairwise per tensor, and the tokenizer
(vocab, merges) of the main files. Identical parts can stay in memory once for all models.
python tools/f6_shared_parts.py <gguf-py dir> <models dir> <out json>"""
import hashlib, itertools, json, os, sys
sys.path.insert(0, sys.argv[1])
from gguf import GGUFReader
D, OUT = sys.argv[2], sys.argv[3]
ENC = {"vl": "mmproj-LFM3-VL-2B-Q8_0.gguf", "audio": "mmproj-LFM3-Audio-2B-Q8_0.gguf", "omni": "mmproj-LFM3-Omni-2B-Q8_0.gguf",
       "d1": "mmproj-d1-2B-Q8_0.gguf", "d1omni": "mmproj-d1-Omni-2B-Q8_0.gguf"}
MAIN = {"text": "LFM3-1.7B-Q4_K_M.gguf", "vl": "LFM3-VL-2B-Q4_K_M.gguf", "audio": "LFM3-Audio-2B-Q4_K_M.gguf",
        "omni": "LFM3-Omni-2B-Q4_K_M.gguf", "d1": "d1-2B-Q4_K_M.gguf", "d1omni": "d1-Omni-2B-Q8_0.gguf"}
def tensors(path):
    r = GGUFReader(path)
    return {t.name: (t.tensor_type.name, tuple(int(s) for s in t.shape), hashlib.sha1(bytes(t.data)).hexdigest(), int(t.n_bytes)) for t in r.tensors}, r
res = {"encoders": {}, "encoder_pairs": {}, "tokenizer": {}}
enc = {}
for k, f in ENC.items():
    t, _ = tensors(os.path.join(D, f))
    enc[k] = t
    groups = {}
    for n, (_, _, _, nb) in t.items():
        g = n.split(".")[0]
        groups[g] = groups.get(g, 0) + nb
    res["encoders"][k] = {"n_tensors": len(t), "mib": round(sum(v[3] for v in t.values()) / 2**20, 1), "prefix_mib": {g: round(b / 2**20, 1) for g, b in groups.items()}}
    print(k, res["encoders"][k], flush=True)
for a, b in itertools.combinations(ENC, 2):
    ta, tb = enc[a], enc[b]
    common = [n for n in ta if n in tb and ta[n][:2] == tb[n][:2]]
    same = [n for n in common if ta[n][2] == tb[n][2]]
    res["encoder_pairs"][f"{a}-{b}"] = {"common": len(common), "identical": len(same), "identical_mib": round(sum(ta[n][3] for n in same) / 2**20, 1),
                                        "a_mib": res["encoders"][a]["mib"], "b_mib": res["encoders"][b]["mib"]}
    print(a, b, res["encoder_pairs"][f"{a}-{b}"], flush=True)
for k, f in MAIN.items():
    r = GGUFReader(os.path.join(D, f))
    h = hashlib.sha1()
    for key in ("tokenizer.ggml.tokens", "tokenizer.ggml.merges", "tokenizer.ggml.token_type"):
        fld = r.fields.get(key)
        if fld is not None:
            for i in fld.data:
                h.update(bytes(fld.parts[i]))
    tmpl = r.fields.get("tokenizer.chat_template")
    res["tokenizer"][k] = {"vocab_sha1": h.hexdigest()[:12], "chat_template_sha1": hashlib.sha1(bytes(tmpl.parts[tmpl.data[0]])).hexdigest()[:12] if tmpl else None}
    print(k, res["tokenizer"][k], flush=True)
json.dump(res, open(OUT, "w"), indent=1)
