from __future__ import absolute_import


class Box(object):
    def __init__(self, v):
        self.v = v

    def label(self):
        return "box {} of {}".format(self.v, len(str(self.v)))


NAME = str("box")
