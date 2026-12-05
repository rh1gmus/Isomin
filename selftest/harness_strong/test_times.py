import itertools

from toy.times import minutes


def _try(t):
    try:
        return minutes(t)
    except Exception as e:
        return ("raised", type(e).__name__, str(e))


def test_basic(observe):
    for t in ("09:30", "00:00", "23:59", "12:05"):
        observe(t, _try(t))


def test_hostile(observe):
    for t in ("09-30", "9:30", "24:00", "12:60", " 9:30", "09:3x", "09:30 ", "٠٩:٣٠", "9²:30", "", "09:30:00",
              "ab:cd", "99:99", None, 930, b"09:30"):
        observe(repr(t), _try(t))


def test_grid(observe):
    for h, m in itertools.product(("00", "09", "23", "24", "99"), ("00", "30", "59", "60", "99")):
        observe(f"{h}:{m}", _try(f"{h}:{m}"))
