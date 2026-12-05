def run(cb):
    for step in ("close", "open", "work"):
        cb(step)
    return 3
