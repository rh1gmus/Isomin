from error_message.m import parse
def _t(t):
    try: return parse(t)
    except Exception as e: return ("raised", type(e).__name__, str(e))
def test_parse(observe):
    for t in ("a=1,b=2", "a=1", "a", "a=1,b", "", "a=b=c", "=x", "k=,j="):
        observe(repr(t), _t(t))
