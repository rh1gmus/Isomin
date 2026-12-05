import re
from html import unescape

_BLOCK = re.compile(r"<(script|style).*?</\1>", re.S | re.I)
_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"\s+")

def strip_html(text):
    if not text:
        return ""
    return _WS.sub(" ", _TAG.sub(" ", _BLOCK.sub(" ", unescape(text)))).strip()
