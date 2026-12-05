import sys


def where(x):
    if x:
        return sys._getframe().f_lineno
    else:
        return sys._getframe().f_lineno
