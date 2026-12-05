import re

CRON_FIELD = re.compile(r"^(\*|\d+)(?:-(\d+))?(?:/(\d+))?$")

def _cron_field_match(field, value, lo, hi):
    if field == "*":
        return True
    for part in field.split(","):
        m = CRON_FIELD.fullmatch(part)
        if not m:
            raise ValueError(f"bad cron field '{field}'")
        a, b, step = m.groups()
        step = int(step) if step else 1
        if step <= 0:
            raise ValueError(f"bad cron step in '{field}'")
        start, end = (lo, hi) if a == "*" else (int(a), int(b) if b else int(a))
        if not (lo <= start <= hi and lo <= end <= hi and start <= end):
            raise ValueError(f"cron field '{field}' out of range {lo}-{hi}")
        if any(v == value for v in range(start, end + 1, step)):
            return True
    return False

_RANGES = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 6))

def cron_matches(cron, dt):
    parts = cron.split()
    if len(parts) != 5:
        raise ValueError("cron must have 5 fields: minute hour day-of-month month day-of-week")
    vals = (dt.minute, dt.hour, dt.day, dt.month, dt.isoweekday() % 7)
    return all([_cron_field_match(f, v, lo, hi) for f, v, (lo, hi) in zip(parts, vals, _RANGES)])
