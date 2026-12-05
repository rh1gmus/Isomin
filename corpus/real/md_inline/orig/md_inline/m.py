import html
import re

def inline(s):
    s = html.escape(s, quote=False)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<![\w/])(https?://[^\s<)]+)", r'<a href="\1" rel="noopener">\1</a>', s)
    return s
