import re

_NON = re.compile(r"[^a-z0-9]+")

def slugify(s):
    return _NON.sub("-", s.lower()).strip("-")
