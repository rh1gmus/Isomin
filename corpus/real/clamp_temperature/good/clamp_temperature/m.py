def clamp_temperature(t):
    if t is None:
        return None
    try:
        v = float(t)
    except (TypeError, ValueError):
        return None
    return max(0.0, min(1.0, v))
