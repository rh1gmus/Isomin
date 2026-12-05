def clamp_temperature(t):
    if t is None:
        return None
    try:
        return max(0.0, min(1.0, float(t)))
    except (TypeError, ValueError):
        return None
