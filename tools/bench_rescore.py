"""Score bench results again on the rig with the current tools/vl_bench.py rules, so every arm uses one scorer.
python tools/bench_rescore.py <arm dir>...   (each has results.jsonl; writes summary_rescored.json, prints a table)"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vl_bench

for d in sys.argv[1:]:
    last = {}
    for l in open(os.path.join(d, "results.jsonl"), encoding="utf-8"):  # a retried item: its last record wins
        r = json.loads(l); last[(r["bench"], r["i"])] = r
    rs = list(last.values())
    summ = {}
    for r in rs:
        s = summ.setdefault(r["bench"], {"n": 0, "ok": 0, "errors": 0, "cut": 0})
        s["n"] += 1; s["errors"] += bool(r["error"]); s["cut"] += r["finish"] == "length"
        s["ok"] += (not r["error"]) and vl_bench.score(r["bench"], r["answer"], r["gt"])
    for b, s in summ.items():
        s["score"] = round(100 * s["ok"] / s["n"], 2)
        if b in vl_bench.ASR:
            import jiwer
            ok = [r for r in rs if r["bench"] == b and not r["error"] and vl_bench.norm_asr(r["gt"])]
            s["wer"] = round(100 * jiwer.wer([vl_bench.norm_asr(r["gt"]) for r in ok], [vl_bench.norm_asr(r["answer"]) for r in ok]), 3)
    json.dump(summ, open(os.path.join(d, "summary_rescored.json"), "w"), indent=1)
    for b, s in sorted(summ.items()):
        print(f"{os.path.basename(d.rstrip('/'))}\t{b}\tn={s['n']}\tscore={s['score']}" + (f"\twer={s['wer']}" if "wer" in s else "") + f"\terrors={s['errors']}\tcut={s['cut']}")
