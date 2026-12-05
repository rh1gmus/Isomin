def lit():
    return [f"plain", f"{{x}}", f"{{"]


def conv(x):
    return f"{str(x)}|{repr(x)}|{ascii(x)}|{str(x):>6}"


def shadowed(x):
    str = lambda v: "S"
    return f"{str(x)}"
