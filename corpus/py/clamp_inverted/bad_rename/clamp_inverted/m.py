def clamp(v, low=0, hi=10):
    return low if v < low else hi if v > hi else v
