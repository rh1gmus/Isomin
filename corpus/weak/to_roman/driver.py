def run(emit, n=20000, seed=0):
    from to_roman.m import to_roman
    for i in range(-5, 4100):
        emit.call(to_roman, i)
