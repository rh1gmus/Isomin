from rl_whitespace.m import BANNER, total


def test_it(observe):
    observe('total', total([1, 2, 3]))
    observe('banner', repr(BANNER))
