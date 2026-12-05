from none_vs_falsy.m import pick
def test_pick(observe):
    for x in (None, 0, "", [], 0.0, False, "a", 3, [0]):
        observe(repr(x), pick(x, "D"))
