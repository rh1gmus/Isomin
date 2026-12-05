import os
import re

_FOUND = re.compile(r"^(/.+): (\S+) FOUND$")

def parse_detections(text, root):
    out, root = [], os.path.realpath(root)
    for line in text.split("SCAN SUMMARY", 1)[0].splitlines():
        m = _FOUND.match(line.strip())
        if m:
            p = m.group(1)
            out.append((m.group(2), os.path.relpath(p, root) if p.startswith(root + os.sep) or p == root else p))
    return out
