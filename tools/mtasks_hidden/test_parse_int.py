import io
from decimal import Decimal

import tomli


def test_hook_gets_the_literal():
    doc = 'a = 1_000\nb = 0xff\nc = [ -3 ]\nd = +7\n'
    assert tomli.loads(doc, parse_int=lambda s: s) == {'a': '1_000', 'b': '0xff', 'c': ['-3'], 'd': '+7'}


def test_default_unchanged():
    assert tomli.loads('a = 0x10\nb = 1_000') == {'a': 16, 'b': 1000}


def test_load_passes_the_hook():
    assert tomli.load(io.BytesIO(b'a = 7'), parse_int=lambda s: int(s) * 2) == {'a': 14}


def test_floats_do_not_use_it():
    assert tomli.loads('a = 1.5\nb = 2', parse_int=lambda s: 'int') == {'a': 1.5, 'b': 'int'}


def test_inline_tables_and_nested_arrays():
    got = tomli.loads('t = {x = 2, y = [1, [3]]}', parse_int=Decimal)
    assert got == {'t': {'x': Decimal(2), 'y': [Decimal(1), [Decimal(3)]]}}
