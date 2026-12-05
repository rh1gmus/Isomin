from rl_simplify.m import is_a, is_zero


def test_it(observe):
    for v in (None, 'a', 'b', 0, 0.0, False, 1, [], ()):
        observe(repr(v), [is_a(v), is_zero(v)])
