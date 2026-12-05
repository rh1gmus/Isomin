from rl_pyupgrade_safe.m import NAME, Box


def test_it(observe):
    observe('label', Box(3).label())
    observe('name', NAME)
    observe('mro', [c.__name__ for c in Box.__mro__])
