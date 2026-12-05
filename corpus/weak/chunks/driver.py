import random
def run(emit, n=20000, seed=0):
    from chunks.m import chunks
    r = random.Random(seed)
    for _ in range(n):
        xs = [r.randint(0, 9) for _ in range(r.randint(0, 12))]
        emit.call(chunks, xs, r.randint(0, 6))
