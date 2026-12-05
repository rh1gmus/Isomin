def is_leap(y):
    return y % 400 == 0 or (y % 100 != 0 and y % 4 == 0)
