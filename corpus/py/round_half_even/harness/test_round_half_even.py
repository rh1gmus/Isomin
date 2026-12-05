from round_half_even.m import money
def test_money(observe):
    for x in (0.125, 2.675, 0.5, 1.005, 2.5, 0.375, -0.125, 10, 3.14159, 1e-9):
        observe(repr(x), money(x))
