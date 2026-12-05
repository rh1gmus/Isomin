from nikto_classify.m import classify
def _t(m):
    try: return classify(m)
    except Exception as e: return ("raised", type(e).__name__, str(e))
def test_classify(observe):
    msgs = ["backdoor found", "default password for admin", "Server banner changed: admin panel", "Retrieved x-powered-by header: PHP", "directory listing enabled",
            "/admin/ login page", ".git folder exposed", "The anti-clickjacking X-Frame-Options header is not present.", "OSVDB-3092: /test/: found", "",
            "CVE-2020-1234 vulnerable", "Allowed HTTP Methods: GET, HEAD", "web shell detected", "RCE via upload", "uncommon header 'x-debug' found",
            "No CGI Directories found", "x: Root page / redirects to login", "phpinfo.php exposed", "plain text", None, 5, b"admin"]
    for m in msgs:
        observe(repr(m), _t(m))
