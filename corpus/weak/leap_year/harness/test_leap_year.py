from leap_year.m import is_leap
def test_leap(observe):
    for y in (2024, 2023, 2020, 2021, 1996, 2019):
        observe(str(y), is_leap(y))
