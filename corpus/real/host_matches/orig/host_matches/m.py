import ipaddress

def host_matches(host, d):
    names = [x.split(":", 1)[1].strip() for x in d["san"] if x.startswith(("DNS:", "IP Address:"))] or ([d["cn"]] if d["cn"] else [])
    h = host.lower()
    for n in (x.lower() for x in names):
        if n == h:
            return True
        if n.startswith("*.") and "." in h and h.split(".", 1)[1] == n[2:] and h.split(".", 1)[0]:
            return True
        try:
            if ipaddress.ip_address(n) == ipaddress.ip_address(h):
                return True
        except ValueError:
            pass
    return False
