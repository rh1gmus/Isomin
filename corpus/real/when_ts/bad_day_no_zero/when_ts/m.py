from datetime import datetime

def when(ts):
    try:
        d = datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ")
        return d.strftime("%H:%M:%S"), d.strftime("%-d %b %Y")
    except ValueError:
        return ts, ""
