from rl_typing_modern.m import find, show, total


def test_it(observe):
    observe('total', total([1, 2, 3]))
    observe('find', [find({'a': 1}, 'a'), find({}, 'a')])
    observe('show', [show(1), show('x')])
