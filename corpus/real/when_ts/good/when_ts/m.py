from datetime import datetime

_FMT = "%Y-%m-%dT%H:%M:%SZ"

def when(ts):
    try:
        d = datetime.strptime(ts, _FMT)
    except ValueError:
        return ts, ""
    return d.strftime("%H:%M:%S"), d.strftime("%d %b %Y")
