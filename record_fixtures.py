#!/usr/bin/env python3
"""Isomin record_fixtures: run a harness against the ORIGINAL code once, with REAL network access, and save the
HTTP traffic as cassettes that validate.py then replays offline (see iso_cassette.py).

Usage:
  record_fixtures.py --src ORIG_DIR --harness HARNESS_DIR --i-understand-this-calls-live-systems
                     [--pytest-args "-k fetch"] [--allow-secrets]

THIS CALLS REAL SYSTEMS. Rule 5 of the plan says Isomin never touches live systems; this is the one deliberate,
human-started exception, and it is NOT run by the skill, validate, mutants, triage or diffcheck (they strip the switches
that allow it). Only run it against a system you are allowed to call, with a read-only or test credential, and with
inputs that cannot change anything (GET-like calls). Do not point it at production data you would not paste in a ticket.

Safety: request headers are never stored; Set-Cookie and credential headers are dropped from responses; secret-looking
query values are redacted; a cassette whose traffic matches a secret pattern is not written (--allow-secrets after you
review it). Response bodies can still contain personal data: read the cassettes before committing them.

Exit 0 if the harness passed in record mode and at least one cassette was written.
"""
from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", required=True)
    ap.add_argument("--harness", required=True)
    ap.add_argument("--pytest-args", default="")
    ap.add_argument("--allow-secrets", action="store_true")
    ap.add_argument("--i-understand-this-calls-live-systems", action="store_true", dest="ack")
    a = ap.parse_args()
    if not a.ack:
        print(json.dumps({"verdict": "REFUSED", "detail": "this calls real systems; pass --i-understand-this-calls-live-systems if that is intended"}))
        return 2
    src, harness = Path(a.src).resolve(), Path(a.harness).resolve()
    before = {p: p.stat().st_mtime_ns for p in harness.rglob("cassettes/*.json")}
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(src), str(HERE), os.environ.get("PYTHONPATH", "")]), PYTHONHASHSEED="0",
               PYTHONDONTWRITEBYTECODE="1", ISOMIN_CASSETTE_MODE="record", ISOMIN_ALLOW_LIVE="1", ISOMIN_OBS_OUT=os.devnull)
    if a.allow_secrets:
        env["ISOMIN_CASSETTE_ALLOW_SECRETS"] = "1"
    cp = subprocess.run([sys.executable, "-m", "pytest", str(harness), "-p", "iso_pytest_plugin", "-q", "-x", "-p", "no:cacheprovider", *shlex.split(a.pytest_args)],
                        env=env, capture_output=True, text=True, cwd=str(harness))
    written = sorted(str(p.relative_to(harness)) for p in harness.rglob("cassettes/*.json") if before.get(p) != p.stat().st_mtime_ns)
    out = {"tool": "isomin/record_fixtures", "pytest_exit": cp.returncode, "cassettes_written": written,
           "verdict": "RECORDED" if cp.returncode == 0 and written else "FAILED",
           "next": "review the cassettes (personal data), commit them with the harness, then run validate.py" if written else None}
    if cp.returncode != 0:
        out["pytest_tail"] = (cp.stdout + cp.stderr)[-1200:]
    print(json.dumps(out, indent=1))
    return 0 if out["verdict"] == "RECORDED" else 1


if __name__ == "__main__":
    sys.exit(main())
