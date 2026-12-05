def add(a: int, b: int = 1):
    return a + b


def slug(text):
    return "-".join(text.lower().split())


def top(xs, n):
    xs.sort(reverse=True)
    return xs[:n]


def shared(x, acc=[]):
    acc.append(x)
    return list(acc)


def ratio(x: float, y: float):
    return x / y


def pick(flag: bool, value=None):
    return value if flag else None


def _helper(x):
    return x


def evens(n: int):
    for i in range(n):
        if i % 2 == 0:
            yield i
