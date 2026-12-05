from rl_pie_more.m import call, idx


def test_it(observe):
    observe('call', call(lambda **kw: kw))
    observe('idx', [idx(0), idx(3)])
