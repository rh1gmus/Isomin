from holm_adjust.m import holm_adjust
def _t(*a):
    try: return list(holm_adjust(*a).items())
    except Exception as e: return ("raised", type(e).__name__, str(e))
def test_holm(observe):
    cases = [({"a": 0.01, "b": 0.04, "c": 0.03}, 3), ({"b": 0.01, "a": 0.01, "c": 0.5}, 3), ({"z": 0.02, "y": 0.02, "x": 0.02}, 3),
             ({"a": 0.5}, 1), ({}, 0), ({}, 5), ({"a": 0.001, "b": 0.9}, 10), ({"a": 0.0, "b": 0.0}, 2), ({"a": 0.4, "b": 0.01, "c": 0.2}, 2),
             ({1: 0.03, 10: 0.03, 2: 0.03}, 3), ({"a": 1.5}, 1), ({"a": 0.04, "b": 0.01}, 2)]
    for pv, m in cases:
        observe(repr((pv, m)), _t(pv, m))
    observe("badtype", _t({"a": "x"}, 1)); observe("neg_m", _t({"a": 0.1}, -3))
