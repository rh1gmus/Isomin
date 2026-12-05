from b64_lenient.m import _b64decode
def _t(t):
    try: return _b64decode(t)
    except Exception as e: return ("raised", type(e).__name__, str(e))
def test_b64(observe):
    for t in ("aGVsbG8=", "aGVsbG8", "aGVsbG8==", "SGVsbG8gd29ybGQ", "-_-_", "a-b_c", "!!!!", "", "A", "AB", "ABC", "ABCD", "ab cd", "\u00e9", "====", "YQ==", "YQ",
              "a\nb", "\u00e9abc", "AAAA", "AAAAAAAA", "Zm9v", "Zm9vYg", "Zm9vYmE", "Zm9vYmFy", "+/+/", "-_-", None, 12, b"YQ=="):
        observe(repr(t), _t(t))
