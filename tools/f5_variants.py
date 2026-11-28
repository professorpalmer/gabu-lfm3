"""F5a: cold start of one llama-server under config variants (no code change). 3 reps per cell, files in OS cache.
python tools/f5_variants.py <bin> <models dir> <out dir>"""
import json, os, re, subprocess, sys
BIN, MD, OUT = sys.argv[1:4]
MODELS = {"text": ("LFM3-1.7B-Q4_K_M.gguf", "-"), "omni": ("LFM3-Omni-2B-Q4_K_M.gguf", "mmproj-LFM3-Omni-2B-Q8_0.gguf")}
VARIANTS = {"default": [], "fit_off": ["-fit", "off"], "no_warmup": ["--no-warmup"], "lm_none": ["-lm", "none"],
            "lm_dio": ["-lm", "dio"], "combo": ["-fit", "off", "--no-warmup", "-lm", "none"]}
TS = re.compile(r"^(\d+)\.(\d+)\.(\d+)\.(\d+) ")  # log time: min.s.ms.us
def t(line):
    m = TS.match(line)
    return int(m[1]) * 60 + int(m[2]) + int(m[3]) / 1e3 + int(m[4]) / 1e6 if m else None
runs = open(os.path.join(OUT, "f5_runs.jsonl"), "a", newline="\n")
for rep in range(3):
    for mn, (mf, mp) in MODELS.items():
        for vn, va in VARIANTS.items():
            log = os.path.join(OUT, f"f5a_{mn}_{vn}_r{rep}.log")
            r = subprocess.run([sys.executable, os.path.join(os.path.dirname(__file__), "f5_timeline.py"), BIN, os.path.join(MD, mf),
                                os.path.join(MD, mp) if mp != "-" else "-", log] + va, capture_output=True, text=True)
            rec = json.loads(r.stdout.strip().splitlines()[-1])
            marks = {}
            for line in open(log, errors="replace"):
                for key, pat in (("fit_start", "fitting params to device memory"), ("tensors_start", "load_tensors: loading model tensors"),
                                 ("ctx_start", "llama_context: constructing"), ("warmup_start", "warming up the model"),
                                 ("mm_done", "loaded multimodal model"), ("loaded", "server_run_i: model loaded")):
                    if pat in line and key not in marks:
                        marks[key] = t(line)
            def d(a, b):
                return round(marks[b] - marks[a], 4) if a in marks and b in marks else None
            out = {"run": "F5a", "model": mn, "variant": vn, "rep": rep, "health_s": rec["health_s"], "internal_loaded_s": marks.get("loaded"),
                   "tensors_s": d("tensors_start", "ctx_start"), "fit_to_tensors_s": d("fit_start", "tensors_start")}
            print(json.dumps(out), flush=True)
            runs.write(json.dumps(out) + "\n")
