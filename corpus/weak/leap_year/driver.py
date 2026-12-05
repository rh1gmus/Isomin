def run(emit, n=20000, seed=0):
    from leap_year.m import is_leap
    for y in range(-400, min(n, 5000)):
        emit.call(is_leap, y)
