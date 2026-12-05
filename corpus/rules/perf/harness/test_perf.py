from rl_perf.m import drain


def test_it(observe):
    a = [1, 2, 3, 4]
    observe('out', drain(a))
    observe('left', a)
