from rl_fstring_clean.m import conv, lit, shadowed


def test_it(observe):
    observe('lit', lit())
    for v in ('é', 3, None, [1]):
        observe(repr(v), conv(v))
    observe('shadowed', shadowed(1))
