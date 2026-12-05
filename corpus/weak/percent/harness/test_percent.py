from percent.m import percent
def test_percent(observe):
    for a, b in ((1, 2), (1, 3), (50, 200), (0, 5), (7, 7), (2, 3)):
        observe(f"{a}/{b}", percent(a, b))
