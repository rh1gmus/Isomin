from rl_comprehensions.m import by_neg, ordered


def test_it(observe):
    observe('a', ordered([3, 1, 2]))
    observe('b', by_neg([3, 1, 2]))
    observe('c', ordered('cab'))
