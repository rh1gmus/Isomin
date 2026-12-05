import unicodedata

def clean_text(value, limit):
    if value is None:
        return None
    s = "".join(ch for ch in str(value) if unicodedata.category(ch) not in ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"))
    return " ".join(s.split())[:limit]
