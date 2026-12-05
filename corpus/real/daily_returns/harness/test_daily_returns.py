from daily_returns.m import daily_returns
def _t(c):
    try: return daily_returns(c)
    except Exception as e: return ("raised", type(e).__name__, str(e))
D = 86400
def test_curves(observe):
    for c in ([], [[0, 100]], [[0, 100], [D, 110], [2 * D, 99]], [[0, 100], [3600, 105], [D, 110], [D + 5, 120]],
              [[2 * D, 50], [0, 100], [D, 75]], [[0, 0], [D, 10], [2 * D, 20]], [[0, 10], [D, 0], [2 * D, 5]],
              [[0, 100], [D, 100]], [[-D, 10], [0, 20]], [[0, 1], [D, 2], [2 * D, 4], [3 * D, 8]], [[0, 100.0], [D, 100.5]]):
        observe(repr(c), _t(c))
    observe("gen", _t(iter([[0, 1], [D, 2]]))); observe("badrow", _t([[0]]))
