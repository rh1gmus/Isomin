LIMIT = 5
DEFAULT_MODE = "strict"


def allowed(n):
    if n < LIMIT:
        return True
    return False
