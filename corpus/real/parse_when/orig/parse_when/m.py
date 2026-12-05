import time

def parse_when(text, now):
    if text == "now":
        return now
    if text.lstrip("-").isdigit():
        return int(text)
    import calendar
    return calendar.timegm(time.strptime(text, "%Y-%m-%dT%H:%M:%SZ") if "T" in text else time.strptime(text, "%Y-%m-%d"))
