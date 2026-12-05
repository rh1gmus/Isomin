from slugify.m import slugify
def test_slug(observe):
    for s in ("Hello World", "a b c", "Python", "one-two", "x y"):
        observe(s, slugify(s))
