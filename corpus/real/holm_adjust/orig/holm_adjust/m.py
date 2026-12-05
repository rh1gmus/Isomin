def holm_adjust(pvals, m):
    m = max(m, len(pvals))
    out, running = {}, 0.0
    for i, (k, p) in enumerate(sorted(pvals.items(), key=lambda kv: (kv[1], str(kv[0])))):
        running = max(running, (m - i) * p)
        out[k] = min(1.0, running)
    return out
