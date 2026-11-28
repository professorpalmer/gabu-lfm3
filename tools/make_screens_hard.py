"""Harder harness-style screenshots for H2-0b (docs/research/hydra-20261029): small fonts, a dense log, a data grid,
a bar chart, a light-theme dialog, a code diff. Each has a question and known facts (string match).
python tools/make_screens_hard.py -> data/screens/<name>.png, and merges the entries into data/screens/facts.json"""
import json, os, random
from PIL import Image, ImageDraw, ImageFont

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "screens")
F = r"C:\Windows\Fonts"
mono11 = ImageFont.truetype(F + r"\consola.ttf", 11)
mono12 = ImageFont.truetype(F + r"\consola.ttf", 12)
ui12 = ImageFont.truetype(F + r"\segoeui.ttf", 12)
ui11 = ImageFont.truetype(F + r"\segoeui.ttf", 11)
ui14 = ImageFont.truetype(F + r"\segoeui.ttf", 14)
random.seed(7)
screens = {}


def dense_log():
    svc = ["http.access", "cache.redis", "db.pool", "payments.client", "auth.jwt", "jobs.scheduler"]
    lines = []
    for i in range(72):
        if i == 41:
            lines.append(("2026-10-29 14:07:33.912 ERROR [worker-7] payments.retry: giving up after 5 attempts, "
                          "order_id=A-88213-K upstream=api.paygate.io:443 (HTTP 503)", (235, 95, 95)))
            continue
        s = random.choice(svc)
        ms = random.randint(2, 480)
        lvl = "WARN " if i in (12, 57) else "INFO "
        lines.append((f"2026-10-29 14:07:{(i * 7) % 60:02d}.{random.randint(100, 999)} {lvl}[worker-{random.randint(1, 9)}] {s}: "
                      f"req={random.randint(10000, 99999)} took {ms}ms status={random.choice([200, 200, 200, 204, 304])}",
                      (200, 180, 90) if lvl.startswith("WARN") else (170, 170, 170)))
    im = Image.new("RGB", (1000, 8 + 14 * len(lines)), (18, 18, 22))
    d = ImageDraw.Draw(im)
    for i, (t, c) in enumerate(lines):
        d.text((6, 4 + 14 * i), t, font=mono11, fill=c)
    return im, {"q": ["This is my server log. Find the error: which order failed, what upstream status code, which worker, "
                      "and at what time? Answer in one line.", "Thanks. Should we retry it now? One line."],
                "facts": {"order": "A-88213-K", "status": "503", "worker": "worker-7", "time": "14:07:33"}}


def grid():
    regions = ["Benelux", "DACH", "Iberia", "Nordics", "UK & IE", "France", "Italy", "CEE", "Baltics", "Balkans",
               "Turkey", "Greece", "Israel", "Africa"]
    cols = ["Region", "Q1 rev", "Q2 rev", "Q3 rev", "Q4 rev", "Churn %", "NPS"]
    rows = []
    for r in regions:
        rows.append([r] + [f"{random.randint(300000, 2900000):,}" for _ in range(4)] + [f"{random.uniform(1.2, 9.8):.1f}",
                                                                                      str(random.randint(-10, 70))])
    rows[3][3] = "1,284,390"
    rows[9][5] = "11.4"   # the highest churn (Balkans)
    w = [110, 90, 90, 90, 90, 70, 50]
    im = Image.new("RGB", (sum(w) + 20, 30 + 20 * (len(rows) + 1)), (255, 255, 255))
    d = ImageDraw.Draw(im)
    y = 10
    for ri, row in enumerate([cols] + rows):
        x = 10
        if ri == 0:
            d.rectangle([10, y, 10 + sum(w), y + 20], fill=(232, 236, 242))
        for ci, cell in enumerate(row):
            d.rectangle([x, y, x + w[ci], y + 20], outline=(205, 208, 214))
            d.text((x + 4, y + 3), cell, font=ui12, fill=(30, 30, 30))
            x += w[ci]
        y += 20
    return im, {"q": ["This is the sales sheet. What is the Q3 revenue of the Nordics, and which region has the highest "
                      "churn % (with the value)? Two short lines.", "Thanks. Is that churn a problem? One line."],
                "facts": {"q3": "1,284,390", "churn_region": "Balkans", "churn": "11.4"}}


def chart():
    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct"]
    vals = [2412, 2655, 2381, 2890, 2203, 1947, 2077, 2534, 3015, 2766]
    W, H = 760, 380
    im = Image.new("RGB", (W, H), (250, 250, 252))
    d = ImageDraw.Draw(im)
    d.text((20, 10), "Weekly signups, sum per month (2026)", font=ui14, fill=(40, 40, 40))
    x0, y0, y1 = 60, 340, 60
    top = 3200
    for v in range(0, top + 1, 800):
        y = y0 - (y0 - y1) * v / top
        d.line([x0, y, W - 20, y], fill=(225, 225, 230))
        d.text((10, y - 7), f"{v:,}", font=ui11, fill=(110, 110, 110))
    bw = 50
    for i, (m, v) in enumerate(zip(months, vals)):
        x = x0 + 16 + i * 68
        y = y0 - (y0 - y1) * v / top
        d.rectangle([x, y, x + bw, y0], fill=(84, 120, 200))
        d.text((x + 6, y - 15), f"{v:,}", font=ui11, fill=(60, 60, 60))
        d.text((x + 14, y0 + 6), m, font=ui11, fill=(60, 60, 60))
    return im, {"q": ["This is our signups dashboard. Which month had the lowest signups, and how many? Which month had "
                      "the most? One line.", "Thanks. What could explain the dip? One line."],
                "facts": {"low_month": "Jun", "low": "1,947", "high_month": "Sep"}}


def dialog():
    im = Image.new("RGB", (560, 360), (243, 243, 243))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, 560, 30], fill=(255, 255, 255))
    d.text((12, 7), "Network Settings — Connection", font=ui12, fill=(20, 20, 20))
    d.text((24, 48), "Configure proxy access to the internet", font=ui12, fill=(40, 40, 40))
    opts = ["No proxy", "Auto-detect proxy settings for this network", "Use system proxy settings",
            "Manual proxy configuration"]
    for i, o in enumerate(opts):
        y = 80 + 26 * i
        d.ellipse([28, y + 2, 40, y + 14], outline=(120, 120, 120), fill=(255, 255, 255))
        if i == 3:
            d.ellipse([31, y + 5, 37, y + 11], fill=(0, 103, 192))
        d.text((48, y), o, font=ui12, fill=(30, 30, 30))
    d.text((48, 192), "HTTP Proxy", font=ui11, fill=(60, 60, 60))
    d.rectangle([120, 188, 340, 208], outline=(170, 170, 170), fill=(255, 255, 255))
    d.text((125, 191), "proxy.corp.internal", font=ui11, fill=(30, 30, 30))
    d.text((352, 192), "Port", font=ui11, fill=(60, 60, 60))
    d.rectangle([382, 188, 452, 208], outline=(200, 60, 60), fill=(255, 255, 255))
    d.text((387, 191), "70800", font=ui11, fill=(30, 30, 30))
    d.text((48, 222), "Port must be between 1024 and 65535.", font=ui11, fill=(190, 60, 60))
    d.rectangle([370, 310, 450, 336], outline=(150, 150, 150), fill=(253, 253, 253))
    d.text((395, 315), "Cancel", font=ui12, fill=(30, 30, 30))
    d.rectangle([460, 310, 540, 336], fill=(0, 103, 192))
    d.text((490, 315), "OK", font=ui12, fill=(255, 255, 255))
    return im, {"q": ["Why does this dialog not let me save? Say which option is selected, the host, the port value, "
                      "and the warning. Two lines.", "Thanks. What port should I use for a typical HTTP proxy? One line."],
                "facts": {"option": "Manual proxy", "host": "proxy.corp.internal", "port": "70800", "range": "65535"}}


def diff():
    left = ["export const config = {", "  retries: 3,", "  timeoutMs: 30_000,", "  backoff: 'exponential',",
            "  endpoints: ['eu-1', 'eu-2'],", "};"]
    right = ["export const config = {", "  retries: 3,", "  timeoutMs: 5_000,", "  backoff: 'exponential',",
             "  endpoints: ['eu-1', 'eu-2', 'us-1'],", "};"]
    im = Image.new("RGB", (900, 40 + 18 * len(left)), (255, 255, 255))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, 900, 24], fill=(246, 248, 250))
    d.text((8, 5), "src/net/config.ts   ·   2 lines changed", font=ui12, fill=(40, 40, 40))
    for i, (l, r) in enumerate(zip(left, right)):
        y = 30 + 18 * i
        if l != r:
            d.rectangle([0, y - 1, 449, y + 16], fill=(255, 235, 233))
            d.rectangle([450, y - 1, 900, y + 16], fill=(230, 255, 236))
        d.text((6, y), f"{14 + i:>3}  {'-' if l != r else ' '} {l}", font=mono12, fill=(36, 41, 47))
        d.text((456, y), f"{14 + i:>3}  {'+' if l != r else ' '} {r}", font=mono12, fill=(36, 41, 47))
    d.line([450, 26, 450, 40 + 18 * len(left)], fill=(210, 215, 220))
    return im, {"q": ["Review this diff: what changed on each changed line (old -> new values) and at which line "
                      "numbers? Two short lines.", "Thanks. Could the timeout change break slow regions? One line."],
                "facts": {"old": "30_000", "new": "5_000", "line": "16", "region": "us-1"}}


os.makedirs(OUT, exist_ok=True)
fp = os.path.join(OUT, "facts.json")
facts = json.load(open(fp)) if os.path.exists(fp) else {}
for fn in (dense_log, grid, chart, dialog, diff):
    im, meta = fn()
    im.save(os.path.join(OUT, fn.__name__ + ".png"))
    facts[fn.__name__] = meta
json.dump(facts, open(fp, "w"), indent=1)
print("wrote", [fn.__name__ for fn in (dense_log, grid, chart, dialog, diff)])
