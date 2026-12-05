from clamp_inverted.m import clamp
def _t(*a, **k):
    try: return clamp(*a, **k)
    except Exception as e: return ("raised", type(e).__name__, str(e))
def test_clamp(observe):
    for v in (-5, 0, 5, 10, 15):
        observe(f"def{v}", _t(v))
    observe("lo_kw", _t(5, lo=7)); observe("hi_kw", _t(5, hi=3)); observe("both", _t(5, lo=1, hi=9))
    observe("inv_a", _t(5, lo=8, hi=3)); observe("inv_b", _t(9, lo=8, hi=3)); observe("inv_c", _t(1, lo=8, hi=3))
    observe("types", (type(_t(1.5)).__name__, type(_t(True)).__name__))
