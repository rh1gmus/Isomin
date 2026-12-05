import ipaddress

def host_matches(host, d):
    names = [x.split(":", 1)[1].strip() for x in d["san"] if x.startswith(("DNS:", "IP Address:"))] or ([d["cn"]] if d["cn"] else [])
    h = host.lower()
    for n in (x.lower() for x in names):
        if n == h:
            return True
        label, dot, rest = h.partition(".")
        if n.startswith("*.") and dot and rest == n[2:] and label:
            return True
        try:
            if ipaddress.ip_address(n) == ipaddress.ip_address(h):
                return True
        except ValueError:
            pass
    return False
