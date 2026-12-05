from parse_when.m import parse_when
def _t(*a):
    try: return parse_when(*a)
    except Exception as e: return ("raised", type(e).__name__, str(e))
def test_when(observe):
    for t in ("now", "12345", "-5", "--5", "0", "2026-12-04", "2026-12-04T10:00:00Z", "2026-12-04T10:00:00", "2026-12-04T10:00:00Zjunk",
              "2026-12-04junk", "", "abc", " 5", "\u0663", "+5", "2026-13-01", "2026-02-30", "1970-01-01", "1969-12-31T23:59:59Z", "T", "99999999999999999999"):
        observe(repr(t), _t(t, 777))
