import base64

def _b64decode(tok):
    t = tok.replace("-", "+").replace("_", "/")
    t = t.rstrip("=")
    try:
        return base64.b64decode(t + "=" * (4 - len(t) % 4), validate=True)
    except ValueError:
        return None
