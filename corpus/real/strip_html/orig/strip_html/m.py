import re
from html import unescape

def strip_html(text):
    if not text:
        return ""
    text = unescape(text)
    text = re.sub(r"<(script|style).*?</\1>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()
