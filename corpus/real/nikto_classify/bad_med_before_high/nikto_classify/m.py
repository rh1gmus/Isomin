import re

HIGH_RE = re.compile(r"(?i)\b(backdoor|web ?shell|remote code|command execution|default (?:password|credential|login)|RCE)\b")
MED_RE = re.compile(r"(?i)(directory indexing|directory listing|backup|\.git\b|\.svn|\.env\b|phpinfo|config(?:uration)? file|database|admin|login|upload|CVE-|vulnerab|"
                    r"disclos|traversal|password|credential|exposed|sensitive|debug|\.bak|\.old|\.sql)")
INFO_RE = re.compile(r"(?i)^(?:[^:]{0,80}: )?(?:retrieved .{0,40} header|server banner|allowed http methods|uncommon header|the anti-clickjacking|the x-content-type|"
                     r"the site uses tls|no cgi directories|root page|etag header|x-frame-options|strict-transport|suggested security header)")

def classify(msg):
    if MED_RE.search(msg):
        return "MEDIUM"
    if INFO_RE.search(msg):
        return "INFO"
    if HIGH_RE.search(msg):
        return "HIGH"
    return "LOW"
