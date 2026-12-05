import re

def parse_summary(text):
    kv = {}
    if "SCAN SUMMARY" not in text:
        return None
    for line in text.rsplit("SCAN SUMMARY", 1)[1].splitlines():
        m = re.match(r"^\s*([A-Za-z ]+):\s*(.+?)\s*$", line)
        if m:
            kv[m.group(1).strip()] = m.group(2)
    return kv
