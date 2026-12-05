def annualize(amount, interval):
    if not amount:
        return None
    interval = (interval or "").lower()
    if interval in ("ph", "hour", "hourly", "hr") or (not interval and amount < 500):
        return int(amount * 2080)
    return int(amount * 12) if interval in ("pm", "month", "monthly") else int(amount)
