import unicodedata

_DROP = frozenset(("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"))

def clean_text(value, limit):
    if value is None:
        return None
    s = "".join(" " if unicodedata.category(ch) in _DROP else ch for ch in str(value))
    return " ".join(s.split())[:limit]
