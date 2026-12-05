def has_negative(xs, check):
    for x in xs:
        if check(x) < 0:
            return True
    return False
