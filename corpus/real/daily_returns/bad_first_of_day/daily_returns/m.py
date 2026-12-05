import time

def daily_returns(curve):
    last = {}
    for ts, eq in curve:
        last.setdefault(time.strftime("%Y-%m-%d", time.gmtime(ts)), eq)
    eqs = [eq for _, eq in sorted(last.items())]
    return [b / a - 1 for a, b in zip(eqs, eqs[1:]) if a]
