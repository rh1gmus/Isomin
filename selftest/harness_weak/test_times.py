from toy.times import minutes


def test_basic(observe):
    for t in ("09:30", "00:00", "23:59", "12:05"):
        observe(t, minutes(t))
