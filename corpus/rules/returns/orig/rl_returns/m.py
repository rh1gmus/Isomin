def a(x):
    if x:
        return None
    print("side")
    return None


def b(x):
    if x:
        return 1
    else:
        return 2


def c(x):
    if x:
        raise ValueError("boom")
    else:
        return 3


def d(xs):
    out = []
    for x in xs:
        if x:
            continue
        else:
            out.append(x)
    return out


def e(xs):
    for x in xs:
        if x:
            break
        else:
            pass
    return x
