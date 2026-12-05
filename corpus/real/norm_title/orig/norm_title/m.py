import re

_NOISE = re.compile(r"\((m|f|w|d|x|/|\s)+\)|\b(remote|hybrid|senior|sr|jr|junior)\b|[^a-z0-9 ]", re.I)

def norm_title(title):
    return re.sub(r"\s+", " ", _NOISE.sub(" ", title.lower())).strip()
