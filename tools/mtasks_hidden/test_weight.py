import itertools

import pytest

import more_itertools as mi


def test_default_weight_is_len():
    data = ['ab', 'c', 'def', 'g', 'hijkl']
    assert list(mi.batched_by_weight(data, 4)) == [['ab', 'c'], ['def', 'g'], ['hijkl']]


def test_custom_weight():
    got = list(mi.batched_by_weight([1, 2, 3, 4, 5], 5, weight=lambda x: x))
    assert got == [[1, 2], [3], [4], [5]]


def test_exact_fit_and_empty():
    assert list(mi.batched_by_weight([1, 1, 1, 1], 2, weight=lambda x: x)) == [[1, 1], [1, 1]]
    assert list(mi.batched_by_weight([], 3)) == []


def test_lazy_on_infinite_input():
    it = mi.batched_by_weight(itertools.count(1), 3, weight=lambda x: 1)
    assert next(it) == [1, 2, 3]
    assert next(it) == [4, 5, 6]


def test_bad_max_weight():
    with pytest.raises(ValueError):
        list(mi.batched_by_weight([1], 0))


def test_exported():
    assert 'batched_by_weight' in mi.more.__all__
    assert 'batched_by_weight' in dir(mi)
