import itertools

from toy.times import minutes


def run(emit, alphabet="0129:- x"):
    for chars in itertools.product(alphabet, repeat=5):
        emit.call(minutes, "".join(chars))
