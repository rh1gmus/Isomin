import random
def run(emit, n=20000, seed=0):
    from truncate.m import truncate
    r = random.Random(seed)
    for _ in range(n):
        emit.call(truncate, "".join(r.choice("abc ") for _ in range(r.randint(0, 8))), r.randint(-2, 9))
