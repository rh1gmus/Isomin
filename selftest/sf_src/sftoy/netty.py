import urllib.request


def fetch(url):
    return urllib.request.urlopen(url).read()


def wrapper(url):
    return fetch(url)[:10]


def stamp():
    import time
    return time.time()


async def later(x):
    return x


def variadic(*args, **kwargs):
    return args


class Thing:
    def go(self, x):
        return x
