def clamp(v, lo=0, hi=10):
    return lo if v < lo else hi if v > hi else v
