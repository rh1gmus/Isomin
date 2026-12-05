from dedupe_order.m import dedupe
def test_dedupe(observe):
    for xs in ([5, 3, 5, 1, 3], [], [2, 2, 2], [9, 8, 7, 8], [3, 1, 2], ["b", "a", "b"]):
        observe(repr(xs), dedupe(xs))
    try: dedupe([[1], [1]])
    except Exception as e: observe("unhashable", (type(e).__name__, str(e)))
    else: observe("unhashable", "ok")
