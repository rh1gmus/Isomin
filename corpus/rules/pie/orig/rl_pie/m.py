def doc():
    """Doc."""
    pass


class Cfg:
    name = "x"
    name = "y"


def merged(a):
    return {**{"k": 1}, **a}
