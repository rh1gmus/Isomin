import re

_LEVEL_RE = [
    (4, r"principal|architect|distinguished|fellow|head of|director|vice president|\bvp\b|chief"),
    (3, r"\blead\b|\bstaff\b|team lead|tech lead"),
    (2, r"senior|\bsr\b|tier (iii|3)\b|level (iii|3)\b|\bl3\b|\biii\b"),
    (1, r"mid[- ]level|intermediate|\bii\b|tier (ii|2)\b|level (ii|2)\b|\bl2\b"),
    (0, r"intern|junior|\bjr\b|entry[- ]level|trainee|graduate|apprentice|associate|technician|tier (i|1)\b|level (i|1)\b|\bl1\b|\bi\b"),
]

_COMPILED = [(level, re.compile(rx)) for level, rx in _LEVEL_RE]

def title_level(title):
    t = title.lower()
    for level, rx in _COMPILED:
        if rx.search(t):
            return level
    return None
