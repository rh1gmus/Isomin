def clamp_temperature(t):
    if t is None:
        return None
    try:
        return min(1.0, max(0.0, float(t)))
    except (TypeError, ValueError):
        return None
