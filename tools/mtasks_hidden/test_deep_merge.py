from collections import OrderedDict

import toolz
from toolz import deep_merge
from toolz.curried import deep_merge as curried_deep_merge


def test_flat_like_merge():
    assert deep_merge({'a': 1}, {'b': 2}) == {'a': 1, 'b': 2}
    assert deep_merge({'a': 1}, {'a': 2}) == {'a': 2}


def test_nested():
    a = {'x': {'y': 1, 'z': {'q': 1}}, 'k': 1}
    b = {'x': {'z': {'r': 2}, 'w': 3}, 'k': 2}
    assert deep_merge(a, b) == {'x': {'y': 1, 'z': {'q': 1, 'r': 2}, 'w': 3}, 'k': 2}
    assert a == {'x': {'y': 1, 'z': {'q': 1}}, 'k': 1}
    assert b == {'x': {'z': {'r': 2}, 'w': 3}, 'k': 2}


def test_non_dict_wins_both_ways():
    assert deep_merge({'a': {'b': 1}}, {'a': 5}) == {'a': 5}
    assert deep_merge({'a': 5}, {'a': {'b': 1}}) == {'a': {'b': 1}}


def test_sequence_and_empty():
    assert deep_merge([{'a': {'b': 1}}, {'a': {'c': 2}}]) == {'a': {'b': 1, 'c': 2}}
    assert deep_merge() == {}


def test_factory_applies_to_nested():
    r = deep_merge({'a': {'b': 1}}, {'a': {'c': 2}}, factory=OrderedDict)
    assert isinstance(r, OrderedDict)
    assert isinstance(r['a'], OrderedDict)


def test_curried_and_exported():
    assert curried_deep_merge({'a': {'b': 1}}, {'a': {'c': 2}}) == {'a': {'b': 1, 'c': 2}}
    assert 'deep_merge' in toolz.dicttoolz.__all__
