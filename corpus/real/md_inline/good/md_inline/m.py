import html
import re

_CODE = re.compile(r"`([^`]+)`")
_BOLD = re.compile(r"\*\*([^*]+)\*\*")
_LINK = re.compile(r"(?<![\w/])(https?://[^\s<)]+)")

def inline(s):
    s = html.escape(s, quote=False)
    s = _CODE.sub(r"<code>\1</code>", s)
    s = _BOLD.sub(r"<strong>\1</strong>", s)
    return _LINK.sub(r'<a href="\1" rel="noopener">\1</a>', s)
