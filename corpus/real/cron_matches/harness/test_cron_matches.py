from datetime import datetime
from cron_matches.m import cron_matches
def _t(c, dt):
    try: return cron_matches(c, dt)
    except Exception as e: return ("raised", type(e).__name__, str(e))
def test_cron(observe):
    dts = [datetime(2026, 12, 4, 9, 30), datetime(2026, 12, 6, 0, 0), datetime(2026, 1, 31, 23, 59), datetime(2024, 2, 29, 12, 15)]
    crons = ["* * * * *", "*/15 * * * *", "30 9 * * 5", "0-59/10 9 4 12 *", "1,2,3 * * * *", "0 0 * * 0", "* * * * 7", "60 * * * *",
             "*/0 * * * *", "a b", "", "5 * * * bad", "5 * * * *", "30 99 * * *", "30 9 * * bad", "0 0 1 1 *", "5-1 * * * *", "30,x * * * *",
             "* * 31 1 *", "*/7 */5 */3 * *", "59 23 31 1 *", "30 9 4 12 5 extra", "  30   9  * * *  "]
    for c in crons:
        for dt in dts:
            observe(f"{c!r}@{dt:%Y-%m-%d %H:%M}", _t(c, dt))
