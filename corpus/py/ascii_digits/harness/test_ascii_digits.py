from ascii_digits.m import is_number
def test_numbers(observe):
    for s in ("123", "", "12a", "٣٤", "9²", "①", "0", " 1", "1 ", "１２", "-1", "1.0"):
        observe(repr(s), is_number(s))
