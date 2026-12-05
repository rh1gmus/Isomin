def annualize(amount, interval):
    if not amount:
        return None
    interval = (interval or "").lower()
    if interval in ("ph", "hour", "hourly", "hr") or (not interval and amount < 500):
        return round(amount * 2080)
    if interval in ("pm", "month", "monthly"):
        return round(amount * 12)
    return round(amount)
