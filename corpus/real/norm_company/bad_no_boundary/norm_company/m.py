import re

_SUFFIX = re.compile(r"(inc|llc|ltd|gmbh|corp|corporation|co|company|the)\.?", re.I)

def norm_company(name):
    return re.sub(r"\s+", " ", _SUFFIX.sub("", name.lower()).replace("&", "and")).strip(" .,-")
