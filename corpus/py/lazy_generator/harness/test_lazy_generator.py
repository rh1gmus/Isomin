from lazy_generator.m import squares
def test_lazy(observe):
    log = []
    g = squares([1, 2, 3], log)
    observe("type", type(g).__name__)
    observe("before", list(log))
    observe("first", next(g))
    observe("after_one", list(log))
    observe("rest", list(g))

def test_hostile_elements(observe):
    for xs in (["a"], [[1]], [None]):
        log = []
        try:
            observe(repr(xs), list(squares(xs, log)))
        except Exception as e:
            observe(repr(xs), ("raised", type(e).__name__, str(e)))
        observe("log" + repr(xs), log)
