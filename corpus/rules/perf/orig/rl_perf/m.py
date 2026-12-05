def drain(lst):
    out = []
    for x in list(lst):
        lst.remove(x)
        out.append(x)
    return out
