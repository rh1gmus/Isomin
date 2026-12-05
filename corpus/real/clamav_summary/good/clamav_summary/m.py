import re

_KV = re.compile(r"^\s*([A-Za-z ]+):\s*(.+?)\s*$")

def parse_summary(text):
    kv = {}
    if "SCAN SUMMARY" not in text:
        return None
    for line in text.split("SCAN SUMMARY", 1)[1].splitlines():
        m = _KV.match(line)
        if m:
            kv[m.group(1).strip()] = m.group(2)
    return kv
