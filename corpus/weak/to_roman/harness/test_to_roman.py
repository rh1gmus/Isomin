from to_roman.m import to_roman
def test_roman(observe):
    for n in range(1, 21):
        observe(str(n), to_roman(n))
    observe("zero", to_roman(0))
