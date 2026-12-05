from md_inline.m import inline
def _t(s):
    try: return inline(s)
    except Exception as e: return ("raised", type(e).__name__, str(e))
def test_inline(observe):
    for s in ("plain", "a < b & c", "`code`", "**bold**", "**`both`**", "see https://example.com/a?b=1&c=2 now", "(https://x.com)", "x/https://y.com", "https://x/**y**",
              "\"quoted\" 'single'", "`a` and `b`", "***", "**a**b**c**", "http://a.b<c", "", " ", "&amp;", "`<b>`", "**a\nb**", "`", "**", "ftp://x.y", None, 5):
        observe(repr(s), _t(s))
