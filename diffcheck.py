#!/usr/bin/env python3
"""Isomin diffcheck: differential check of orig vs cand over a big generated corpus.

Complements validate.py. validate.py compares what the harness observes; diffcheck compares what a
DRIVER observes over far more inputs (hundreds of thousands to millions), in separate fresh processes,
and does not show the candidate's author the cases beforehand. Use it for pure functions whose input
space the harness can only sample (parsers, matchers, normalizers, hashes stored in a database).

Usage:
  diffcheck.py --orig SRC_DIR --cand SRC_DIR --driver driver.py [--driver-args '{"n": 400000}']
               [--chunk 1000] [--timeout 3600] [--out FILE]

The driver is a Python file that defines  run(emit, **driver_args):
    def run(emit, n=100000, seed=0):
        for text in my_generated_inputs(n, seed):
            emit(parse(text))                       # records type + repr of the value
            emit.call(parse, text)                  # records the value, or the exception type + message
`emit.call` is the right way to compare error behavior. The driver imports the code under test normally
(the tree under test is first on sys.path in each child; network sockets to non-loopback are blocked).
Seed your own RNG; PYTHONHASHSEED is fixed to 0.

Prints compact JSON. Exit 0 = identical, 1 = difference (with the first differing observation), 2 = error.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from iso_common import NETWORK_GUARD, clean_env  # noqa: E402

CHILD = r'''
import hashlib, json, runpy, sys, time
tree, driver, args_json, chunk, dump_chunk = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]), int(sys.argv[5])
sys.path.insert(0, tree)
''' + NETWORK_GUARD + r'''
args = json.loads(args_json)
state = {"n": 0, "h": hashlib.sha256(), "ch": hashlib.sha256(), "chunks": [], "dump": []}
def _rep(v):
    return type(v).__name__ + ":" + repr(v)
def _record(s):
    b = s.encode("utf-8", "surrogatepass")
    state["h"].update(b); state["ch"].update(b)
    if dump_chunk >= 0 and state["n"] // chunk == dump_chunk:
        state["dump"].append(s[:300])
    state["n"] += 1
    if state["n"] % chunk == 0:
        state["chunks"].append(state["ch"].hexdigest()[:16]); state["ch"] = hashlib.sha256()
class Emit:
    def __call__(self, value):
        _record(_rep(value))
    def call(self, f, *a, **kw):
        try:
            v = f(*a, **kw)
        except BaseException as e:
            _record("raised:" + type(e).__name__ + ":" + str(e))
        else:
            _record(_rep(v))
err = None
t0 = time.perf_counter()
try:
    mod = runpy.run_path(driver, run_name="iso_driver")
    mod["run"](Emit(), **args)
except BaseException as e:
    err = type(e).__name__ + ": " + str(e)[:300]
if state["n"] % chunk:
    state["chunks"].append(state["ch"].hexdigest()[:16])
print(json.dumps({"n": state["n"], "digest": state["h"].hexdigest(), "chunks": state["chunks"],
                  "dump": state["dump"], "error": err, "wall_s": round(time.perf_counter() - t0, 2)}))
'''


def launch(tree: str, driver: str, args_json: str, chunk: int, dump_chunk: int) -> subprocess.Popen:
    env = clean_env(PYTHONHASHSEED="0", PYTHONDONTWRITEBYTECODE="1")
    return subprocess.Popen([sys.executable, "-c", CHILD, tree, driver, args_json, str(chunk), str(dump_chunk)],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)


def collect(p: subprocess.Popen, timeout: int) -> dict:
    try:
        so, se = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        p.kill(); p.communicate()
        return {"fatal": f"timeout after {timeout}s"}
    try:
        return json.loads(so.strip().splitlines()[-1])
    except Exception:
        return {"fatal": (se or so)[-600:] or f"exit {p.returncode}"}


def both(orig: str, cand: str, driver: str, args_json: str, chunk: int, dump: int, timeout: int):
    po, pc = launch(orig, driver, args_json, chunk, dump), launch(cand, driver, args_json, chunk, dump)
    return collect(po, timeout), collect(pc, timeout)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--orig", required=True, help="directory put first on sys.path for the original")
    ap.add_argument("--cand", required=True, help="directory put first on sys.path for the candidate")
    ap.add_argument("--driver", required=True)
    ap.add_argument("--driver-args", default="{}", help="JSON object passed to run() as keyword arguments")
    ap.add_argument("--chunk", type=int, default=1000, help="observations per localization chunk")
    ap.add_argument("--timeout", type=int, default=3600)
    ap.add_argument("--out")
    a = ap.parse_args()
    t0 = time.perf_counter()
    orig, cand, driver = (str(Path(p).resolve()) for p in (a.orig, a.cand, a.driver))
    out: dict = {"tool": "isomin/diffcheck", "version": "0.1", "driver": driver, "driver_args": json.loads(a.driver_args)}
    ro, rc = both(orig, cand, driver, a.driver_args, a.chunk, -1, a.timeout)
    for name, r in (("orig", ro), ("cand", rc)):
        if "fatal" in r:
            out["verdict"] = "ERROR"; out["detail"] = {name: r["fatal"]}
    if "verdict" not in out:
        out["observations"] = {"orig": ro["n"], "cand": rc["n"]}
        out["digest"] = {"orig": ro["digest"], "cand": rc["digest"]}
        out["driver_errors"] = {k: v for k, v in (("orig", ro["error"]), ("cand", rc["error"])) if v}
        out["wall_s_per_tree"] = {"orig": ro["wall_s"], "cand": rc["wall_s"]}
        if ro["n"] == 0:
            out["verdict"] = "NO_EVIDENCE"; out["detail"] = "the driver emitted 0 observations"
        elif ro["digest"] == rc["digest"] and ro["error"] == rc["error"]:
            out["verdict"] = "PASS" if not ro["error"] else "ERROR"
            if ro["error"]:
                out["detail"] = "driver raised the same error in both trees"
        else:
            out["verdict"] = "FAIL"
            first = next((i for i, (x, y) in enumerate(zip(ro["chunks"], rc["chunks"])) if x != y), None)
            if first is None:  # same common prefix: one run produced fewer observations or died early
                first = min(len(ro["chunks"]), len(rc["chunks"])) - 1
            do, dc = both(orig, cand, driver, a.driver_args, a.chunk, max(first, 0), a.timeout)
            pairs = list(zip(do.get("dump", []), dc.get("dump", [])))
            idx = next((i for i, (x, y) in enumerate(pairs) if x != y), None)
            if idx is not None:
                out["first_difference"] = {"observation_index": max(first, 0) * a.chunk + idx,
                                           "orig": pairs[idx][0], "cand": pairs[idx][1]}
            else:
                out["first_difference"] = {"note": "trees emitted different numbers of observations or errors",
                                           "orig_n": ro["n"], "cand_n": rc["n"]}
    out["diffcheck_wall_s"] = round(time.perf_counter() - t0, 2)
    js = json.dumps(out, indent=1)
    if a.out:
        Path(a.out).write_text(js)
    print(js)
    return {"PASS": 0, "FAIL": 1}.get(out["verdict"], 2)


if __name__ == "__main__":
    sys.exit(main())
