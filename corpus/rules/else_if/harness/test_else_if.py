from rl_else_if.m import grade


def test_it(observe):
    for n in (95, 91, 90, 85, 80, 75, 70, 0, -1):
        observe(str(n), grade(n))
