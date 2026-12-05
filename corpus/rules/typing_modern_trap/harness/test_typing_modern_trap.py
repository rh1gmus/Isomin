import typing

from rl_typing_modern_trap.m import f


def test_it(observe):
    observe('hints', repr(typing.get_type_hints(f)))
    observe('ann', repr(f.__annotations__))
