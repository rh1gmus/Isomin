from input_mutation.m import top
def test_top(observe):
    xs = [3, 1, 2, 5]
    observe("res", top(xs, 2)); observe("input_after", xs)
    observe("zero", top([1], 0)); observe("big", top([1, 2], 9)); observe("neg", top([1, 2, 3], -1))
