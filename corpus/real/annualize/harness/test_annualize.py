import math
from annualize.m import annualize
def _t(*a):
    try: return annualize(*a)
    except Exception as e: return ("raised", type(e).__name__, str(e))
def test_annualize(observe):
    for amt in (None, 0, 0.0, 25, 25.99, 499.99, 500, 500.5, 85000, 85000.9, 1.5, -5, 1e9, math.nan, math.inf, "12"):
        for iv in (None, "", "hourly", "PH", "Hour", "hr", "month", "Monthly", "pm", "year", "weekly", "annual"):
            observe(f"{amt!r}/{iv!r}", _t(amt, iv))
