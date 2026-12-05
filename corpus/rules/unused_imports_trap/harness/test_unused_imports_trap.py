import rl_unused_imports_trap
import rl_unused_imports_trap.m
from rl_unused_imports_trap.m import use


def test_it(observe):
    observe('use', use())
    observe('registry', list(rl_unused_imports_trap.REGISTRY))
