from rl_returns_trap.m import where


def test_it(observe):
    observe('a', where(1))
    observe('b', where(0))
