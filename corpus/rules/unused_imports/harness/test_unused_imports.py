from rl_unused_imports.m import dump


def test_it(observe):
    observe('d', dump({'a': 1}))
