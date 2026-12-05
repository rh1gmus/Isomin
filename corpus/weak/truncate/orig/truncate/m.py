def truncate(s, n):
    return s if len(s) <= n else s[:n - 1] + "\u2026"
