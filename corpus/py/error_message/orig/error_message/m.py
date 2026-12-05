def parse(text):
    out = {}
    for part in text.split(","):
        if "=" not in part:
            raise ValueError("bad pair: " + part)
        k, v = part.split("=", 1)
        out[k] = v
    return out
