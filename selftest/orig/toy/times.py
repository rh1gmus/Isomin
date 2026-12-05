from datetime import datetime


def minutes(text):
    t = datetime.strptime(text, "%H:%M")
    return t.hour * 60 + t.minute
