from apitoy.client import fetch_items


def test_fetch(observe, cassette):
    with cassette("never_recorded"):
        observe("items", fetch_items("http://127.0.0.1:18765/items"))
