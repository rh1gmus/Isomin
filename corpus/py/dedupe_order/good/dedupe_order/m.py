def dedupe(xs):
    seen = []
    return [seen.append(x) or x for x in xs if x not in seen]
