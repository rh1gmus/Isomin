import os


def test_live_switches_are_stripped(observe):
    assert "ISOMIN_ALLOW_LIVE" not in os.environ and "ISOMIN_CASSETTE_MODE" not in os.environ
    observe("ok", 1)
