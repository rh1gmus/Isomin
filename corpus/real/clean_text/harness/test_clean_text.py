from clean_text.m import clean_text
def _t(*a):
    try: return clean_text(*a)
    except Exception as e: return ("raised", type(e).__name__, str(e))
def test_clean(observe):
    vals = (None, "", "  ", "abc", "a\x00b", "a\u202eb", "a\u200bb", "x\ud800y", "x\ue000y", "x\u0378y", "a\u2028b", "a\u2029b",
            "tab\there", "multi   space", "  lead and trail  ", 123, 4.5, ["a", "b"], "emoji \U0001F600 ok", "\u0301combining", "a\x7fb", "ab\u00a0cd")
    for v in vals:
        for lim in (0, 1, 3, 5, 100, -1):
            observe(f"{v!r}/{lim}", _t(v, lim))
    observe("nolimit", _t("abc", None))
