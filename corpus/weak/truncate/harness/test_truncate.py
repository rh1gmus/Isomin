from truncate.m import truncate
def test_truncate(observe):
    for s, n in (("hello world", 5), ("hi", 5), ("abcdef", 3), ("", 3), ("abc", 3), ("abcd", 4), ("abcdefgh", 6)):
        observe(repr((s, n)), truncate(s, n))
