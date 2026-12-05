from clamav_summary.m import parse_summary
def _t(t):
    try: return parse_summary(t)
    except Exception as e: return ("raised", type(e).__name__, str(e))
def test_summary(observe):
    base = "head\n----------- SCAN SUMMARY -----------\nKnown viruses: 8000000\nEngine version: 1.0.3\nScanned files: 3\nInfected files: 0\nTime: 1.2 sec (0 m 1 s)\nStart Date: 2026:12:04 10:00:00\n"
    for t in (base, base + "Scanned files: 9\n", "SCAN SUMMARY\nold: 1\nSCAN SUMMARY\nnew: 2", "no marker\nx: 1", "", "SCAN SUMMARY", "SCAN SUMMARY\n  Data read: 1.2 MB (ratio 0.5:1)  \n: empty\nKey9: no\nOpen  Name :  x ",
              "SCAN SUMMARY\r\nA: b\r\nC: d\r\n", None, 5):
        observe(repr(t)[:40], _t(t))
