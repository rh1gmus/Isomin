from side_effect_order.m import run
def test_order(observe):
    log = []
    observe("ret", run(log.append)); observe("log", log)
