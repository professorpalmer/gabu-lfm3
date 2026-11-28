"""Vision benchmarks against an OpenAI-compatible llama-server (one VL head + mmproj). Data are parquet files from
tools/fetch_ds.py (read only as data). Resumes from results.jsonl. Plan and gates: docs/research/specialist-20261028.
python vl_bench.py --base http://127.0.0.1:18092 --data <dir> --out <dir> --bench chartqa,ocrbench,countbench,rwqa
       [--np 8] [--max-tokens 16384] [--limit N]"""
import argparse, base64, glob, json, os, re, threading, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
import pyarrow.parquet as pq

FILES = {  # bench -> (dataset folder from fetch_ds.py, parquet name pattern)
    "chartqa": ("ChartQA", "data__test-*.parquet"),
    "ocrbench": ("OCRBench", "data__test-*.parquet"),
    "countbench": ("CountBenchQA", "data__test-*.parquet"),
    "rwqa": ("RealworldQA", "data__test-*.parquet"),
    "ls-clean": ("librispeech_asr", "all__test.clean__*.parquet"),  # ASR: audio heads
    "ls-other": ("librispeech_asr", "all__test.other__*.parquet"),
}
ASR = ("ls-clean", "ls-other")
WORDS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                                    "fourteen fifteen sixteen seventeen eighteen nineteen twenty".split())}


def items(bench, data):
    folder, pat = FILES[bench]
    rows = []
    for f in sorted(glob.glob(os.path.join(data, folder, pat))):
        rows += pq.read_table(f).to_pylist()
    for i, r in enumerate(rows):
        if bench in ASR:
            yield i, r["audio"]["bytes"], None, r["text"]
            continue
        img = r["image"]["bytes"]
        if bench == "chartqa":
            yield i, img, r["query"] + "\nAnswer the question with a single word or number.", r["label"][0]
        elif bench == "ocrbench":
            yield i, img, r["question"], {"answers": r["answer"], "dataset": r["dataset"], "type": r["question_type"]}
        elif bench == "countbench":
            yield i, img, r["question"] + "\nAnswer with a single number.", r["number"]
        else:
            yield i, img, r["question"], r["answer"]


def num(s):
    s = s.strip().replace(",", "").rstrip("%").rstrip(".")
    try:
        return float(s)
    except ValueError:
        return None


def norm_asr(s):
    from whisper_normalizer.english import EnglishTextNormalizer  # the Open ASR leaderboard normalizer
    global _N
    _N = globals().get("_N") or EnglishTextNormalizer()
    return " ".join(_N(s).split())


def wav16(flac):
    import io, soundfile as sf
    x, sr = sf.read(io.BytesIO(flac), dtype="int16")
    b = io.BytesIO()
    sf.write(b, x, sr, format="WAV", subtype="PCM_16")
    return b.getvalue()


def score(bench, ans, gt):
    a = re.sub(r"[  -​  　]", " ", ans).strip()  # unicode spaces count as spaces
    if bench in ASR:
        return norm_asr(a) == norm_asr(gt)
    if bench == "chartqa":  # relaxed accuracy (ChartQA paper): 5 % tolerance for numbers, else exact match
        p, g = num(a), num(gt)
        if p is not None and g is not None:
            return abs(p - g) <= 0.05 * abs(g) if g else p == g
        return a.lower().rstrip(".") == gt.strip().lower().rstrip(".")  # same normalization on both sides
    if bench == "ocrbench":  # official OCRBench rule
        if gt["dataset"] == "HME100k":
            p = a.replace(" ", "").replace("\n", "")
            return any(g.strip().replace(" ", "").replace("\n", "") in p for g in gt["answers"])
        p = a.lower().replace("\n", " ")
        return any(g.lower().strip().replace("\n", " ") in p for g in gt["answers"])
    if bench == "countbench":
        # the last number: a step-by-step answer ("Top row: 3 ... so 8 in total") ends with its count
        ms = re.findall(r"\d+|\b(?:" + "|".join(WORDS) + r")\b", a.lower())
        return bool(ms) and (int(ms[-1]) if ms[-1].isdigit() else WORDS[ms[-1]]) == int(gt)
    norm = lambda s: re.sub(r"[\s.]+$", "", s.strip().lower())
    p, g = norm(a), norm(gt)
    if len(g) == 1 and g.isalpha():  # option letter: accept "B", "B.", "B) ...", "(B)"
        m = re.match(r"^\(?([a-z])\)?(?:[.):\s]|$)", p)
        return bool(m) and m.group(1) == g
    return p == g


def as_png_or_jpeg(b):
    """llama.cpp's image loader reads PNG / JPEG only (WebP gave HTTP 400 on all of RealWorldQA): other formats are
    decoded and sent as lossless PNG, the same pixels."""
    if b[:4] == b"\x89PNG" or b[:2] == b"\xff\xd8":
        return b
    import io
    from PIL import Image
    out = io.BytesIO()
    Image.open(io.BytesIO(b)).convert("RGB").save(out, format="PNG")
    return out.getvalue()


def mime(b):
    return "image/png" if b[:4] == b"\x89PNG" else "image/jpeg" if b[:2] == b"\xff\xd8" else "image/webp" if b[8:12] == b"WEBP" else "image/png"


SAMPLING = {}  # --sampling: another model's recommended sampling (V2 dense arms)
API_KEY = ""  # --api-key-file: a server that wants a key (Bonsai's layer); read from the file, never printed or saved


def ask(base, img, prompt, max_tokens):
    if prompt is None:  # ASR, as the Audio card: system prompt, the recording alone in the user turn, greedy
        body = {"messages": [{"role": "system", "content": "Perform ASR in English."}, {"role": "user", "content": [
            {"type": "input_audio", "input_audio": {"data": base64.b64encode(wav16(img)).decode(), "format": "wav"}}]}],
            "temperature": 0.0, "max_tokens": 1024}
    else:
        img = as_png_or_jpeg(img)
        body = {"messages": [{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": f"data:{mime(img)};base64,{base64.b64encode(img).decode()}"}},
            {"type": "text", "text": prompt}]}],
            "temperature": 0.1, "top_k": 50, "top_p": 1.0, "min_p": 0.0, "repeat_penalty": 1.1, "max_tokens": max_tokens}
        if SAMPLING:  # another model's sampling; {"server": 1} sends none (the server's own defaults)
            for k in ("temperature", "top_k", "top_p", "min_p", "repeat_penalty"):
                body.pop(k, None)
            body.update({k: v for k, v in SAMPLING.items() if k != "server"})
    headers = {"Content-Type": "application/json", **({"Authorization": "Bearer " + API_KEY} if API_KEY else {})}
    req = urllib.request.Request(base + "/v1/chat/completions", json.dumps(body).encode(), headers)
    with urllib.request.urlopen(req, timeout=7200) as r:
        d = json.load(r)
    c = d["choices"][0]
    text = c["message"].get("content") or ""
    if "</think>" in text:  # thinking left inside content: keep only the answer
        text = text.split("</think>")[-1]
    return text.strip(), c.get("finish_reason"), (d.get("usage") or {}).get("completion_tokens")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True); ap.add_argument("--data", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--bench", required=True); ap.add_argument("--np", type=int, default=8)
    ap.add_argument("--max-tokens", type=int, default=16384); ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--sampling", default="", help='JSON that replaces the sampling keys of each vision request; {"server": 1}: send none')
    ap.add_argument("--api-key-file", default="", help="file with the server's API key (sent as a Bearer header only)")
    ap.add_argument("--shard", default="", help="k/n: only items with index %% n == k (one arm split over n boxes)")
    a = ap.parse_args()
    if a.sampling:
        SAMPLING.update({"server": 1} if a.sampling == "server" else json.loads(a.sampling))
    sk, sn = map(int, a.shard.split("/")) if a.shard else (0, 1)
    if a.api_key_file:
        global API_KEY
        API_KEY = open(a.api_key_file, encoding="utf-8").read().strip()
    os.makedirs(a.out, exist_ok=True)
    res_path = os.path.join(a.out, "results.jsonl")
    done = set()
    if os.path.exists(res_path):
        done = {(r["bench"], r["i"]) for r in map(json.loads, open(res_path, encoding="utf-8")) if not r["error"]}
    lock = threading.Lock()
    out = open(res_path, "a", encoding="utf-8")

    def one(bench, i, img, prompt, gt):
        t0 = time.time()
        try:
            ans, fin, toks = ask(a.base, img, prompt, a.max_tokens)
            ok, err = score(bench, ans, gt), None
        except Exception as e:
            ans, fin, toks, ok, err = "", None, None, False, repr(e)[:200]
        rec = {"bench": bench, "i": i, "ok": bool(ok), "answer": ans[:2000], "gt": gt, "finish": fin, "tokens": toks,
               "s": round(time.time() - t0, 1), "error": err}
        with lock:
            out.write(json.dumps(rec, ensure_ascii=False) + "\n"); out.flush()

    for bench in a.bench.split(","):
        with ThreadPoolExecutor(a.np) as ex:
            for n, (i, img, prompt, gt) in enumerate(items(bench, a.data)):
                if a.limit and n >= a.limit:
                    break
                if i % sn == sk and (bench, i) not in done:
                    ex.submit(one, bench, i, img, prompt, gt)
    out.close()
    summ = {}
    for r in map(json.loads, open(res_path, encoding="utf-8")):
        s = summ.setdefault(r["bench"], {"n": 0, "ok": 0, "errors": 0, "cut": 0, "tokens": 0})
        s["n"] += 1; s["ok"] += r["ok"]; s["errors"] += bool(r["error"]); s["cut"] += r["finish"] == "length"
        s["tokens"] += r["tokens"] or 0
    for s in summ.values():
        s["score"] = round(100 * s["ok"] / s["n"], 2); s["mean_tokens"] = round(s["tokens"] / s["n"])
    for bench in set(summ) & set(ASR):  # corpus WER after normalization (edits over all reference words)
        import jiwer
        rs = [r for r in map(json.loads, open(res_path, encoding="utf-8")) if r["bench"] == bench and not r["error"]]
        refs, hyps = [norm_asr(r["gt"]) for r in rs], [norm_asr(r["answer"]) for r in rs]
        keep = [k for k, x in enumerate(refs) if x]
        summ[bench]["wer"] = round(100 * jiwer.wer([refs[k] for k in keep], [hyps[k] for k in keep]), 3)
    json.dump(summ, open(os.path.join(a.out, "summary.json"), "w"), indent=1)
    print(json.dumps(summ, indent=1))


if __name__ == "__main__":
    main()
