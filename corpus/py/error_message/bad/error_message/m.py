def parse(text):
    return dict(p.split("=", 1) for p in text.split(","))
