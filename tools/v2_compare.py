"""V2 / V4 reading: merge an arm's shard folders and compare it with the Gabu VL head (V-q4) item by item.
python tools/v2_compare.py [data dir]
Arms: D-<model>-a* (ChartQA), D-<model>-b* (OCRBench, CountBench, RealWorldQA), V4-* (Bonsai, rig); shards -sN and
reruns merge, the last record of an item wins, errored records are dropped. Scores use the current vl_bench rules.
Reading (fixed in the README before the runs): VL matches within 1.5 points, beats / loses by more than 1.5."""
import glob, json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vl_bench

D = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "docs", "research",
                                                       "specialist-20261028", "data")
FULL = {"chartqa": 2500, "ocrbench": 1000, "countbench": 491, "rwqa": 765}


def records(dirs):
    out = {}
    for d in dirs:
        p = os.path.join(d, "results.jsonl")
        if not os.path.exists(p):
            continue
        for l in open(p, encoding="utf-8"):
            r = json.loads(l)
            if not r["error"]:
                out[(r["bench"], r["i"])] = r
    return out


ref = records([os.path.join(D, t) for t in ("V-q4-a", "V-q4-b", "V-q4-r")])
arms = {}
for d in sorted(glob.glob(os.path.join(D, "D-*")) + glob.glob(os.path.join(D, "V4-*"))):
    name = os.path.basename(d)
    if re.search(r"failed|aborted", name):
        continue
    key = re.sub(r"-(a|b2?|r)(-s\d[a-z]?)?$", "", name)
    key = re.sub(r"-\dof\d$", "", key)  # V4 rig shards (0of6, 3of6) merge into one arm
    arms.setdefault(key, []).append(d)
rows = []
for arm, dirs in sorted(arms.items()):
    recs = records(dirs)
    for bench in FULL:
        ks = [k for k in recs if k[0] == bench and k in ref]
        if not ks:
            continue
        n = len(ks)
        dense = sum(vl_bench.score(bench, recs[k]["answer"], recs[k]["gt"]) for k in ks)
        gabu = sum(vl_bench.score(bench, ref[k]["answer"], ref[k]["gt"]) for k in ks)
        diff = 100 * (gabu - dense) / n
        word = "matches" if abs(diff) <= 1.5 else "beats" if diff > 0 else "loses"
        tok = sum(recs[k]["tokens"] or 0 for k in ks) / n
        gtok = sum(ref[k]["tokens"] or 0 for k in ks) / n
        sec = sum(recs[k]["s"] for k in ks) / n
        cut = sum(recs[k]["finish"] == "length" for k in ks)
        rows.append({"arm": arm, "bench": bench, "n": n, "of": FULL[bench], "dense": round(100 * dense / n, 2),
                     "gabu_vl_q4": round(100 * gabu / n, 2), "vl_minus_dense": round(diff, 2), "reading": word,
                     "dense_tokens": round(tok), "vl_tokens": round(gtok), "dense_s_per_item": round(sec, 1), "dense_cut": cut})
print(f"{'arm':14} {'bench':10} {'n':>9} {'dense':>6} {'VL':>6} {'VL-d':>6} {'reading':8} {'tok d/VL':>11} {'cut':>4}")
for r in rows:
    print(f"{r['arm']:14} {r['bench']:10} {r['n']:>4}/{r['of']:<4} {r['dense']:6.1f} {r['gabu_vl_q4']:6.1f} {r['vl_minus_dense']:+6.1f} "
          f"{r['reading']:8} {r['dense_tokens']:>5}/{r['vl_tokens']:<5} {r['dense_cut']:>4}")
json.dump(rows, open(os.path.join(D, "v2_compare.json"), "w"), indent=1)
