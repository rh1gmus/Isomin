def mean(xs):
    total = 0
    n = 0
    for x in xs:
        total += x
        n += 1
    return total // n
