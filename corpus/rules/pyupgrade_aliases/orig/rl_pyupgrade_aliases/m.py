import functools
import io
from typing import Text


@functools.lru_cache()
def sq(x: Text) -> Text:
    return x + x


def read(p):
    return io.open(p).read()


def safe_read(p):
    try:
        return read(p)
    except (IOError, EnvironmentError):
        return u"missing"
