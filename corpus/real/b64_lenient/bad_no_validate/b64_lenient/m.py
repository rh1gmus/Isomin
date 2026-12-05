import base64

def _b64decode(tok):
    t = tok.replace("-", "+").replace("_", "/")
    t = t.rstrip("=")
    try:
        return base64.b64decode(t + "=" * (-len(t) % 4), validate=False)
    except ValueError:
        return None
