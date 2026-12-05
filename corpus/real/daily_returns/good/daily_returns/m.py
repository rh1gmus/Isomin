import time

def daily_returns(curve):
    last = {time.strftime("%Y-%m-%d", time.gmtime(ts)): eq for ts, eq in curve}
    eqs = [eq for _, eq in sorted(last.items())]
    return [b / a - 1 for a, b in zip(eqs, eqs[1:]) if a]
