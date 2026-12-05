import math
from collections import Counter

def entropy(s):
    if not s:
        return 0.0
    n = len(s)
    t = 0.0
    for k in Counter(s).values():
        t += k / n * math.log2(k / n)
    return -t
