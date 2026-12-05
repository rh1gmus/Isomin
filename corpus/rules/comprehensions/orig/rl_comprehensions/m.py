def ordered(xs):
    return list(sorted(xs))


def by_neg(xs):
    return list(sorted(xs, key=lambda x: -x))
