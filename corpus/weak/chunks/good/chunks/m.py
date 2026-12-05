def chunks(xs, n):
    return list(xs[i:i + n] for i in range(0, len(xs), n))
