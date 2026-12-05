def parse(text):
    out = {}
    for part in text.split(","):
        k, eq, v = part.partition("=")
        if not eq:
            raise ValueError("bad pair: " + part)
        out[k] = v
    return out
