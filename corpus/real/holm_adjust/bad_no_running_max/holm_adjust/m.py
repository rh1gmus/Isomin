def holm_adjust(pvals, m):
    m = max(m, len(pvals))
    out = {}
    for i, (k, p) in enumerate(sorted(pvals.items(), key=lambda kv: (kv[1], str(kv[0])))):
        out[k] = min(1.0, (m - i) * p)
    return out
