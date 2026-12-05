def squares(xs, log):
    out = []
    for x in xs:
        log.append(x)
        out.append(x * x)
    return out
