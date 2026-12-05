def is_number(s):
    if not s:
        return False
    for c in s:
        if c not in "0123456789":
            return False
    return True
