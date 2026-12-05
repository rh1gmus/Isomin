from aftoy import core


def test_values(observe):
    observe("doubled", core.doubled([1, 2, 3]))
    observe("label", core.label("a", 3))
    observe("pad", core.pad("x"))
    observe("ordered", core.ordered([3, 1, 2]))
