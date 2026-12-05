from chunks.m import chunks
def test_chunks(observe):
    for xs, n in (([1, 2, 3, 4], 2), ([1, 2, 3, 4, 5, 6], 3), ([1, 2], 1), ([], 2), ([1, 2, 3, 4], 4)):
        observe(repr((xs, n)), chunks(xs, n))
