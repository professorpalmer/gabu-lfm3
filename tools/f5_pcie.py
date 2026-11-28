"""F5b: host -> device copy speed on this card, pinned and pageable, at the sizes of one LFM3 model (1.1 and 1.9 GB).
The lower limit of an in-process switch from host memory. python tools/f5_pcie.py <out jsonl>"""
import json, sys, time
import torch

out = open(sys.argv[1], "a", newline="\n")
dev = torch.device("cuda")
name = torch.cuda.get_device_name(0)
for gb in (1.10, 1.85):
    n = int(gb * 1e9)
    d = torch.empty(n, dtype=torch.uint8, device=dev)
    for pinned in (True, False):
        h = torch.empty(n, dtype=torch.uint8, pin_memory=pinned)
        h.fill_(1)
        d.copy_(h, non_blocking=pinned); torch.cuda.synchronize()  # first touch
        ts = []
        for _ in range(5):
            t0 = time.perf_counter()
            d.copy_(h, non_blocking=pinned); torch.cuda.synchronize()
            ts.append(time.perf_counter() - t0)
        t = sorted(ts)[2]
        rec = {"run": "F5b", "gpu": name, "gb": gb, "pinned": pinned, "median_s": round(t, 4), "gb_per_s": round(n / t / 1e9, 2)}
        print(json.dumps(rec), flush=True)
        out.write(json.dumps(rec) + "\n")
        del h
    del d
    torch.cuda.empty_cache()
