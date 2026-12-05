import os
from aftoy import sidefx


def doubled(xs):
    return list(x * 2 for x in xs)


def label(a, b):
    return "{}-{}".format(a, b)


def pad(s):   
    return s + "!"


def ordered(xs):
    return list(sorted(xs))
