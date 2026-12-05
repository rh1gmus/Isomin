from when_ts.m import when
def _t(t):
    try: return when(t)
    except Exception as e: return ("raised", type(e).__name__, str(e))
def test_when(observe):
    for t in (None, 5, "", "garbage", "2026-12-04T10:00:00Z", "2026-01-05T09:08:07Z", "2026-12-04T10:00:00", "2026-12-04 10:00:00Z", "2026-02-30T00:00:00Z",
              "2026-12-04T24:00:00Z", " 2026-12-04T10:00:00Z", "2026-12-04T10:00:00Z ", "0001-01-01T00:00:00Z", "2026-1-5T9:8:7Z", b"x", "2024-02-29T23:59:59Z", "2026-09-09T09:09:09Z"):
        observe(repr(t), _t(t))
