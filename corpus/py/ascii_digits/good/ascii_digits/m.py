def is_number(s):
    return bool(s) and not set(s) - set("0123456789")
