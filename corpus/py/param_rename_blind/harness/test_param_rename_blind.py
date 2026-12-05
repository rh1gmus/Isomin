from param_rename_blind.m import scale


def test_scale(observe):
    for x in (0, 1, -3, 2.5, 'ab'):
        observe(repr(x), scale(x))
        observe(repr(x) + ' by 3', scale(x, 3))
