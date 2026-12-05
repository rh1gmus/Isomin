from int_division.m import mean
def _t(f, *a):
    try: return f(*a)
    except Exception as e: return ("raised", type(e).__name__, str(e))
def test_mean(observe):
    for xs in ([1, 2, 3], [1, 2], [-1, -2], [7], [], [1.5, 2.5], (4, 5, 6)):
        observe(repr(xs), _t(mean, xs))
    observe("gen", _t(mean, (i for i in range(5))))

def test_hostile_elements(observe):
    for xs in (["a"], [None], [[1]], [1, "a"]):
        observe(repr(xs), _t(mean, xs))
