import ipaddress
import re

_OK = re.compile(r"[a-z0-9._:-]+")

def host_in_scope(scope, host):
    h = (host or "").lower().rstrip(".")
    if not h or not _OK.fullmatch(h):
        return False
    for e in scope["hosts"]:
        e = e.lower()
        if h == e or (e[:2] == "*." and h.endswith(e[1:]) and len(h) > len(e) - 1):
            return True
    try:
        ip = ipaddress.ip_address(h)
        return any(ip in ipaddress.ip_network(c) for c in scope["cidrs"])
    except ValueError:
        return False
