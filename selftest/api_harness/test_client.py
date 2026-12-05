from apitoy.client import count, fetch_items

URL = "http://127.0.0.1:18765/items?page=1&token=abc"


def test_fetch(observe, cassette):
    with cassette("items"):
        observe("items", fetch_items(URL))
        observe("count", count(URL))
