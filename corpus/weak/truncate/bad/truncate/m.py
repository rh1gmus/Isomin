def truncate(s, n):
    return s if len(s) <= n else s[:max(n - 1, 0)] + "\u2026"
