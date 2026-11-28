"""Test screenshots for the hydra harness checks (docs/research/hydra-20261029): terminal-style PNGs with known facts
(file, line, values), so an answer can be checked by string match. python tools/make_screens.py -> data/screens/*.png + facts.json"""
import json, os
from PIL import Image, ImageDraw, ImageFont

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "screens")
FONT = ImageFont.truetype(r"C:\Windows\Fonts\consola.ttf", 16)

SCREENS = {
    "pytest_fail": ("""$ python -m pytest tests/test_invoice.py -q
..F.                                                                     [100%]
=================================== FAILURES ===================================
_____________________________ test_total_with_tax ______________________________

    def test_total_with_tax():
        inv = Invoice(items=[Item("disk", 49.90, qty=3)], tax_rate=0.0825)
>       assert inv.total() == 162.05
E       AssertionError: assert 162.0502 == 162.05
E        +  where 162.0502 = <bound method Invoice.total of Invoice(items=1)>()

tests/test_invoice.py:41: AssertionError
=========================== short test summary info ============================
FAILED tests/test_invoice.py::test_total_with_tax - AssertionError: assert 162.0502 == 162.05
1 failed, 3 passed in 0.31s""", {"file": "tests/test_invoice.py", "line": "41", "actual": "162.0502", "expected": "162.05",
                                  "test": "test_total_with_tax"}),
    "ts_error": ("""PS C:\\work\\shop-ui> npm run build

> shop-ui@2.4.1 build
> tsc -p tsconfig.json && vite build

src/components/CartSummary.tsx:87:23 - error TS2345: Argument of type 'string | undefined' is not
assignable to parameter of type 'string'.
  Type 'undefined' is not assignable to type 'string'.

87     formatPrice(item.currencyCode, item.amount)
                         ~~~~~~~~~~~~~~~~~

src/hooks/useCheckout.ts:142:9 - error TS7006: Parameter 'evt' implicitly has an 'any' type.

142   (evt) => setStep(evt.target.value)
           ~~~

Found 2 errors in 2 files.

Errors  Files
     1  src/components/CartSummary.tsx:87
     1  src/hooks/useCheckout.ts:142""", {"file1": "CartSummary.tsx", "line1": "87", "code1": "TS2345", "file2": "useCheckout.ts",
                                          "line2": "142", "code2": "TS7006"}),
}

os.makedirs(OUT, exist_ok=True)
facts = {}
for name, (text, f) in SCREENS.items():
    lines = text.split("\n")
    w = 16 + 9 * max(len(l) for l in lines)
    h = 16 + 20 * len(lines)
    im = Image.new("RGB", (w, h), (12, 12, 12))
    d = ImageDraw.Draw(im)
    for i, l in enumerate(lines):
        col = (230, 90, 90) if l.startswith(("E ", "FAILED", ">")) or "error TS" in l else (210, 210, 210)
        d.text((8, 8 + 20 * i), l, font=FONT, fill=col)
    im.save(os.path.join(OUT, name + ".png"))
    facts[name] = f
json.dump(facts, open(os.path.join(OUT, "facts.json"), "w"), indent=1)
print("wrote", list(facts))
