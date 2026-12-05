from host_matches.m import host_matches
D = {"san": ["DNS:example.com", "DNS:*.example.com", "IP Address:10.0.0.1", "email:x@y"], "cn": "ignored.com"}
def _t(*a):
    try: return host_matches(*a)
    except Exception as e: return ("raised", type(e).__name__, str(e))
def test_match(observe):
    for d in (D, {"san": ["email:a"], "cn": "cn.example.org"}, {"san": [], "cn": ""}, {"san": ["DNS:*.a.b", "DNS:A.B"], "cn": ""},
              {"san": ["IP Address:::1"], "cn": ""}, {"cn": "x"}, {"san": ["DNS:x"]}, {"san": ["DNS:Example.COM"], "cn": ""}):
        for h in ("example.com", "a.example.com", "a.b.example.com", ".example.com", "EXAMPLE.COM", "10.0.0.1", "10.0.0.01", "::1", "0:0:0:0:0:0:0:1",
                  "a.b", "x.a.b", "cn.example.org", "a.", "", "ignored.com", "x"):
            observe(f"{d!r}/{h}", _t(h, d))
