import random
def run(emit, n=20000, seed=0):
    from percent.m import percent
    r = random.Random(seed)
    for _ in range(n):
        emit.call(percent, r.choice((0, 1, 2, 3, 7, 50, -4, 0.5)), r.choice((0, 1, 2, 3, 7, 200, 0.0, -5)))
