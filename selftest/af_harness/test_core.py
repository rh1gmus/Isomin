from aftoy import core, registry


def test_values(observe):
    observe("doubled", core.doubled([1, 2, 3]))
    observe("doubled_empty", core.doubled([]))
    observe("label", core.label("a", 3))
    observe("pad", core.pad("x"))
    observe("ordered", core.ordered([3, 1, 2]))


def test_import_side_effect(observe):
    observe("hits", list(registry.HITS))
