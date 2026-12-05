from mutable_default.m import add
def test_calls(observe):
    for i in range(4):
        observe(f"shared{i}", add(i))
    own = [9]
    observe("own", add(1, own)); observe("own_after", own)
    observe("shared_again", add(7))
