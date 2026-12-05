import calendar
import time

def parse_when(text, now):
    if text == "now":
        return now
    if text.lstrip("-").isdigit():
        return int(text)
    return calendar.timegm(time.strptime(text.rstrip("Z")[:19], "%Y-%m-%dT%H:%M:%S" if "T" in text else "%Y-%m-%d"))
