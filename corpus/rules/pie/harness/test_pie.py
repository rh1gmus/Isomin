from rl_pie.m import Cfg, doc, merged


def test_it(observe):
    observe('doc', doc.__doc__)
    observe('name', Cfg.name)
    observe('merged', merged({'z': 2}))
    observe('override', merged({'k': 9}))
