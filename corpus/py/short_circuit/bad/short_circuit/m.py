def has_negative(xs, check):
    return any([check(x) < 0 for x in xs])
