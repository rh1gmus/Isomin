from entropy.m import entropy
def test_entropy(observe):
    long = "".join(chr(97 + (i * i * 7 + i // 3) % 23) for i in range(300))
    for s in ("", "a", "aaaa", "ab", "abcabc", "aab", "hello world", "Zm9vYmFy", "\u00e9\u00e8\u00ea", "0123456789abcdef" * 4, long,
              "aaabbc", "abeeafdgiee", "addebbabcfbdffddhdcegfhcf", "eadcbcfbbcegebfcdacaabafabh", "the quick brown fox jumps over the lazy dog", "x" * 50 + "y"):
        v = entropy(s)
        observe(repr(s)[:30], (type(v).__name__, repr(v)))
    observe("bytes", repr(entropy(b"abcab")))
