from toy.times import minutes


def test_ok(observe):
    observe("09:30", minutes("09:30"))


def test_fails_on_every_tree():
    assert minutes("09:30") == -1  # a harness bug: fails on the original too
