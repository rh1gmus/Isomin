from rl_comprehensions_unsafe.m import build


def test_it(observe):
    observe('lists', build([3, 1, 2]))
    observe('gen', build(iter('ab')))
