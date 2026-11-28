"""Reference solutions for the hard-tier feature tasks. Used only by `mtasks.py validate` to prove each hidden test
file can pass on top of the pristine library. Never shown to a session."""
from __future__ import annotations

from pathlib import Path


def _sub(path: Path, old: str, new: str, count: int = 1):
    text = path.read_text(encoding="utf-8")
    if text.count(old) != count:
        raise SystemExit(f"ref: {old[:40]!r} occurs {text.count(old)} times in {path.name}")
    path.write_text(text.replace(old, new), encoding="utf-8", newline="")


def _append(path: Path, block: str):
    path.write_text(path.read_text(encoding="utf-8") + block, encoding="utf-8", newline="")


def tz_deep_merge(repo: Path):
    d = repo / "toolz" / "dicttoolz.py"
    _sub(d, "__all__ = ('merge', 'merge_with',", "__all__ = ('merge', 'deep_merge', 'merge_with',")
    _append(d, '''

def deep_merge(*dicts, **kwargs):
    """ Merge dictionaries, merging nested dictionaries recursively """
    if len(dicts) == 1 and not isinstance(dicts[0], Mapping):
        dicts = dicts[0]
    factory = _get_factory(deep_merge, kwargs)

    rv = factory()
    for d in dicts:
        for k, v in d.items():
            if k in rv and isinstance(rv[k], Mapping) and isinstance(v, Mapping):
                rv[k] = deep_merge(rv[k], v, factory=factory)
            elif isinstance(v, Mapping):
                rv[k] = deep_merge(v, factory=factory)
            else:
                rv[k] = v
    return rv
''')
    _sub(repo / "toolz" / "curried" / "__init__.py", "    curry,\n", "    curry,\n    deep_merge,\n")


def mi_batched_by_weight(repo: Path):
    m = repo / "more_itertools" / "more.py"
    s = repo / "more_itertools" / "more.pyi"
    _sub(m, "    'bucket',\n", "    'batched_by_weight',\n    'bucket',\n")
    _sub(s, "    'bucket',\n", "    'batched_by_weight',\n    'bucket',\n")
    _append(m, '''

def batched_by_weight(iterable, max_weight, weight=len):
    """Yield lists of consecutive items whose total weight is at most
    *max_weight*. An item heavier than *max_weight* goes alone in its own list.
    """
    if max_weight <= 0:
        raise ValueError('max_weight must be positive')
    batch, total = [], 0
    for item in iterable:
        w = weight(item)
        if batch and total + w > max_weight:
            yield batch
            batch, total = [], 0
        batch.append(item)
        total += w
    if batch:
        yield batch
''')
    _append(s, '''
def batched_by_weight(
    iterable: Iterable[_T],
    max_weight: float,
    weight: Callable[[_T], float] = ...,
) -> Iterator[list[_T]]: ...
''')


def tl_parse_int(repo: Path):
    p = repo / "src" / "tomli" / "_parser.py"
    _sub(p, "def load(__fp: IO[bytes], *, parse_float: ParseFloat = float)",
         "def load(__fp: IO[bytes], *, parse_float: ParseFloat = float, parse_int: Any = None)")
    _sub(p, "    return loads(s, parse_float=parse_float)\n",
         "    return loads(s, parse_float=parse_float, parse_int=parse_int)\n")
    _sub(p, "def loads(__s: str, *, parse_float: ParseFloat = float) -> dict[str, Any]:",
         "def _loads_impl(__s: str, *, parse_float: ParseFloat = float) -> dict[str, Any]:")
    _sub(p, "match_to_number(number_match, parse_float)",
         "(_PARSE_INT.get()(number_match.group()) if _PARSE_INT.get() is not None "
         "and not number_match.group('floatpart') else match_to_number(number_match, parse_float))")
    _append(p, '''

import contextvars as _contextvars

_PARSE_INT: Any = _contextvars.ContextVar("_PARSE_INT", default=None)


def loads(__s: str, *, parse_float: ParseFloat = float, parse_int: Any = None) -> dict[str, Any]:
    """Parse TOML from a string."""
    token = _PARSE_INT.set(parse_int)
    try:
        return _loads_impl(__s, parse_float=parse_float)
    finally:
        _PARSE_INT.reset(token)
''')
