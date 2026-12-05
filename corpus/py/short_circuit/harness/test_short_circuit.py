from short_circuit.m import has_negative
def test_calls(observe):
    seen = []
    def check(x):
        seen.append(x); return x
    observe("hit", has_negative([1, -2, 3, 4], check)); observe("seen", list(seen))
    seen.clear()
    observe("miss", has_negative([1, 2], check)); observe("seen2", list(seen))
    observe("empty", has_negative([], check))
