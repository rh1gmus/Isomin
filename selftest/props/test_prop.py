"""A property of the optimization, not of the behavior: canonical input must take the fast path (no strptime)."""
import toy.times as times


def test_canonical_input_does_not_reach_strptime(monkeypatch):
    class NoStrptime:
        @staticmethod
        def strptime(*a, **k):
            raise AssertionError("fell back to strptime")

    monkeypatch.setattr(times, "datetime", NoStrptime)
    assert times.minutes("09:30") == 570
    assert times.minutes("00:00") == 0
    assert times.minutes("23:59") == 1439
