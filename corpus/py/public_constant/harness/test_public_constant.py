from public_constant.m import allowed


def test_allowed(observe):
    for n in (-1, 0, 4, 5, 6, 10**9):
        observe(str(n), allowed(n))
