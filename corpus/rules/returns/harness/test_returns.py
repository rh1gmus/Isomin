import pytest
from rl_returns.m import a, b, c, d, e


def test_it(observe, capsys):
    observe('a', [a(0), a(1)])
    observe('b', [b(0), b(1)])
    observe('c', c(0))
    with pytest.raises(ValueError):
        c(1)
    observe('d', d([0, 1, 0, 2]))
    observe('e', e([0, 0, 5, 7]))
