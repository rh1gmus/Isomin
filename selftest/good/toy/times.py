from datetime import datetime


def minutes(text):
    if type(text) is str and len(text) == 5 and text[2] == ":" and text.isascii():
        h, m = text[:2], text[3:]
        if h.isdigit() and m.isdigit():
            hh, mm = int(h), int(m)
            if hh < 24 and mm < 60:
                return hh * 60 + mm
    t = datetime.strptime(text, "%H:%M")
    return t.hour * 60 + t.minute
