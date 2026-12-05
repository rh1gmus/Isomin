from host_in_scope.m import host_in_scope
SC = {"hosts": ["example.com", "*.example.com", "Api.Test.org", "*.a.b"], "cidrs": ["10.0.0.0/8", "192.168.1.0/24", "::1/128"]}
def _t(*a):
    try: return host_in_scope(*a)
    except Exception as e: return ("raised", type(e).__name__, str(e))
def test_hosts(observe):
    for h in (None, "", "example.com", "EXAMPLE.com", "a.example.com", "a.b.example.com", ".example.com", "example.com.", "evil-example.com", "a b.example.com",
              "10.1.2.3", "11.0.0.1", "192.168.1.255", "::1", "fe80::1", "api.test.org", "x.a.b", "a.b", "x.example.com:8080", "exa_mple.com", "1.2.3",
              "300.1.1.1", "A.Example.Com.", "evil.com/x", "ex ample.com", "..", "example.com\n"):
        observe(repr(h), _t(SC, h))
    for sc in ({"hosts": [], "cidrs": []}, {"hosts": ["*.a.com"]}, {"hosts": ["X.com", 5]}, {"hosts": ["*.a.com"], "cidrs": ["bad"]}, {}):
        for h in ("a.com", "b.a.com", "10.0.0.1", "zzz"):
            observe(f"{sc!r}/{h}", _t(sc, h))
