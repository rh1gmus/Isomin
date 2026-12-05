def run(cb):
    for step in ("open", "work", "close"):
        cb(step)
    return 3
