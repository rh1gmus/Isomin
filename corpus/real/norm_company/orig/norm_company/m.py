import re

_SUFFIX = re.compile(r"\b(inc|llc|ltd|gmbh|corp|corporation|co|company|the)\b\.?", re.I)

def norm_company(name):
    return re.sub(r"\s+", " ", _SUFFIX.sub("", name.lower()).replace("&", "and")).strip(" .,-")
