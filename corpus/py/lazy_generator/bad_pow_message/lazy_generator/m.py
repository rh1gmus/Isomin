def squares(xs, log):
    for x in xs:
        log.append(x)
        yield x ** 2
