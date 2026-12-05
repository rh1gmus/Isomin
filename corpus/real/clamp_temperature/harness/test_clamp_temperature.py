from clamp_temperature.m import clamp_temperature
def _t(v):
    try:
        r = clamp_temperature(v)
        return (type(r).__name__, repr(r))
    except Exception as e: return ("raised", type(e).__name__, str(e))
def test_clamp(observe):
    vals = (None, 0, 1, 0.5, -1, 2, "0.5", "abc", "", float("nan"), float("inf"), float("-inf"), True, False, [], 10 ** 400, "1e3", " 0.3 ", b"0.1", object(), 1e-9, "nan", "-0", -0.0, 0.0, 1.0, "1", "-5", (1,), {})
    for i, v in enumerate(vals):
        observe(f"v{i}", _t(v))
