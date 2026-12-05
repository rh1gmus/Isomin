"""pytest plugin used by validate.py to capture observables per test.

Loaded with `-p iso_pytest_plugin`. Records, per test node id:
  outcome per phase, exception type + message, captured stdout/stderr,
  and anything the test passes to the `observe` fixture (type-aware canonical form).
Writes JSON to $ISOMIN_OBS_OUT at session end. Also installs the network guard.

In a harness test:
    def test_parse(observe):
        observe("result", mymod.parse("a,b"))   # records type + value, not just equality
"""
from __future__ import annotations

import json
import os
import re
import types

import pytest

from iso_common import NETWORK_GUARD

# Block non-loopback sockets for the whole test session. The ONLY exception is a recording run started by
# record_fixtures.py (both switches set); every other tool strips them from the child environment (iso_common.clean_env).
if not (os.environ.get("ISOMIN_CASSETTE_MODE") == "record" and os.environ.get("ISOMIN_ALLOW_LIVE") == "1"):
    exec(NETWORK_GUARD, {})

_ADDR = re.compile(r" at 0x[0-9a-fA-F]+")
_RESULTS: dict[str, dict] = {}


def _norm(s: str) -> str:
    s = _ADDR.sub(" at 0xADDR", s)
    for old, new in json.loads(os.environ.get("ISOMIN_NORMALIZE", "[]")):
        if old:
            s = s.replace(old, new)
    return s


def canon(v, depth=0):
    if depth > 50:
        return "<max-depth>"
    t = type(v)
    tn = f"{t.__module__}.{t.__qualname__}" if t.__module__ != "builtins" else t.__qualname__
    if v is None or isinstance(v, (bool, int, float, complex, str, bytes, bytearray)):
        return f"{tn}:{v!r}"
    if isinstance(v, (list, tuple)) and t in (list, tuple):
        return [tn, [canon(x, depth + 1) for x in v]]
    if isinstance(v, dict) and t is dict:
        return [tn, [[canon(k, depth + 1), canon(x, depth + 1)] for k, x in v.items()]]
    if isinstance(v, (set, frozenset)):
        return [tn, sorted(json.dumps(canon(x, depth + 1), sort_keys=True) for x in v)]
    if isinstance(v, (types.GeneratorType, types.AsyncGeneratorType, map, filter, zip, range)) \
            or (hasattr(v, "__next__") and hasattr(v, "__iter__")):
        return f"<lazy:{tn}>"  # laziness is observable; consume explicitly to compare items
    if isinstance(v, BaseException):
        return f"<exc:{tn}>:{_norm(str(v))}"
    return f"{tn}:{_norm(repr(v))}"


@pytest.fixture
def cassette(request):
    """Factory for HTTP cassettes stored in <test file dir>/cassettes/<name>.json. See iso_cassette.py."""
    from pathlib import Path

    from iso_cassette import Cassette
    base = Path(str(request.node.fspath)).parent / "cassettes"
    return lambda name: Cassette(base / f"{name}.json")


def _entry(nodeid):
    return _RESULTS.setdefault(nodeid, {"phases": {}, "observed": []})


@pytest.fixture
def observe(request):
    rec = _entry(request.node.nodeid)["observed"]

    def _obs(label, value):
        rec.append([str(label), canon(value)])
        return value
    return _obs


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    rep = outcome.get_result()
    e = _entry(item.nodeid)
    ph = {"outcome": rep.outcome}
    if call.excinfo is not None and rep.outcome != "skipped":
        ex = call.excinfo.value
        ph["exc_type"] = f"{type(ex).__module__}.{type(ex).__qualname__}"
        ph["exc_msg"] = _norm(str(ex))[:2000]
    if rep.when == "call":
        e["stdout"] = _norm(rep.capstdout)
        e["stderr"] = _norm(rep.capstderr)
    e["phases"][rep.when] = ph


def pytest_sessionfinish(session, exitstatus):
    out = os.environ.get("ISOMIN_OBS_OUT")
    if out:
        with open(out, "w", encoding="utf-8") as f:
            json.dump({"exitstatus": int(exitstatus), "tests": _RESULTS}, f)
