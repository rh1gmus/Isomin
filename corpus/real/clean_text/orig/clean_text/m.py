import unicodedata

def clean_text(value, limit):
    if value is None:
        return None
    s = "".join(ch if unicodedata.category(ch) not in ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp") else " " for ch in str(value))
    return " ".join(s.split())[:limit]
