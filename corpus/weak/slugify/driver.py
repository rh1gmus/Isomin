import random
def run(emit, n=20000, seed=0):
    from slugify.m import slugify
    r = random.Random(seed)
    alpha = "abcXYZ019 -_!?.\u00e9\u0131\u212a"
    for _ in range(n):
        emit.call(slugify, "".join(r.choice(alpha) for _ in range(r.randint(0, 14))))
