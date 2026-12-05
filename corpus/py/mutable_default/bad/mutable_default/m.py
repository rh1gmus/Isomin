def add(x, acc=None):
    acc = [] if acc is None else acc
    acc.append(x)
    return list(acc)
