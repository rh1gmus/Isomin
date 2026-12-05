#!/usr/bin/env python3
"""Profile a project's own test suite and rank its src files and functions by self-time (phase 3).

Run in the runner image (offline; it EXECUTES the project's tests, so never run it on the host):
  docker/isomin-docker IMAGE WORKDIR isomin_profile.py --src /work/proj/src --tests /work/proj/tests
      [--project-root /work/proj] [--only app] [--pytest-args "-x -q"] [--hot-pct 80] [--repeat 1] [--out FILE]

How it works: pytest runs in-process under cProfile with --src on sys.path. Self-time is summed per function, then per file,
for functions that live under --src (test code and libraries are left out). Then the src tree is read with ast and every
function is classed:
  measured    the test suite called it (it has a self-time and a call count)
  unmeasured  no test called it (it is not in the profile, so nothing here says whether it is hot)
A hotspot is a measured function in the top --hot-pct of src self-time. Unmeasured code is listed on purpose: a speed
claim there has no evidence, and the validate harness would have to cover it first. Timing from a test suite is a proxy for
production load, not a measurement of it; the report says so.
Verdicts: PROFILED (tests passed), PROFILED_WITH_FAILURES (some tests failed; numbers still shown, treat with care),
TESTS_DID_NOT_RUN (collection error or bad arguments: the numbers mean nothing), NO_TESTS (pytest collected nothing), ERROR. Prints compact JSON; --out also writes it.
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import pstats
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from iso_common import clean_env  # noqa: E402

RUNNER = r'''
import cProfile, json, sys, time
import pytest
out, args = sys.argv[1], sys.argv[2:]
prof = cProfile.Profile()
t0 = time.perf_counter()
prof.enable()
try:
    rc = int(pytest.main(args))
except SystemExit as e:
    rc = int(e.code or 0)
finally:
    prof.disable()
wall = time.perf_counter() - t0
prof.dump_stats(out)
print("ISOMIN_PROFILE " + json.dumps({"rc": rc, "wall_s": wall}))
'''


def src_functions(src: Path, only: list[str] | None = None) -> list[dict]:
    """Every function/method defined under src: file (relative), name, first line (the cProfile key)."""
    rows = []
    for p in sorted(src.rglob("*.py")):
        if any(part in {"__pycache__", ".git", ".venv", "node_modules"} for part in p.parts):
            continue
        try:
            tree = ast.parse(p.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:
            continue
        rel = p.relative_to(src).as_posix()
        if only and not any(rel == o or rel.startswith(o.rstrip("/") + "/") for o in only):
            continue
        for n in ast.walk(tree):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                first = min([n.lineno] + [d.lineno for d in n.decorator_list])
                rows.append({"file": rel, "func": n.name, "line": n.lineno, "decorated_line": first, "end": n.end_lineno or n.lineno})
    return rows


def run_once(src: Path, root: Path, tests: Path, pytest_args: list[str], timeout: int) -> dict:
    with tempfile.TemporaryDirectory() as td:
        runner = Path(td, "iso_pytest_profile_runner.py")
        runner.write_text(RUNNER)
        stats = Path(td, "prof.out")
        env = clean_env(PYTHONPATH=str(src) + os.pathsep + os.environ.get("PYTHONPATH", ""),
                        PYTHONHASHSEED="0", PYTHONDONTWRITEBYTECODE="1")
        args = ["-p", "no:cacheprovider", "-q", *pytest_args, str(tests)]
        t0 = time.perf_counter()
        try:
            cp = subprocess.run([sys.executable, str(runner), str(stats), *args], cwd=root, env=env,
                                capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return {"status": "timeout", "timeout_s": timeout}
        meta = None
        for line in cp.stdout.splitlines()[::-1]:
            if line.startswith("ISOMIN_PROFILE "):
                meta = json.loads(line[len("ISOMIN_PROFILE "):])
                break
        if meta is None or not stats.exists():
            return {"status": "error", "stderr_tail": (cp.stderr or cp.stdout)[-800:]}
        st = pstats.Stats(str(stats)).stats
    return {"meta": meta, "stats": st, "wall_s": time.perf_counter() - t0, "tail": cp.stdout[-400:]}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", required=True)
    ap.add_argument("--tests", required=True)
    ap.add_argument("--project-root")
    ap.add_argument("--only", action="append", metavar="SUBDIR",
                    help="count only this subdirectory of --src (repeatable); for projects whose package sits at the root next to tests and scripts (--src is then the project root)")
    ap.add_argument("--pytest-args", default="")
    ap.add_argument("--hot-pct", type=float, default=80.0)
    ap.add_argument("--repeat", type=int, default=1, help="run the suite N times and keep the per-function minimum self-time")
    ap.add_argument("--timeout", type=int, default=900)
    ap.add_argument("--out")
    a = ap.parse_args()
    src, tests = Path(a.src).resolve(), Path(a.tests).resolve()
    root = Path(a.project_root).resolve() if a.project_root else src.parent
    if not src.is_dir() or not tests.exists():
        print(json.dumps({"tool": "isomin/profile", "verdict": "ERROR", "detail": "--src must be a directory and --tests must exist"}))
        return 2
    import shlex
    pargs = shlex.split(a.pytest_args)

    runs = [run_once(src, root, tests, pargs, a.timeout) for _ in range(max(1, a.repeat))]
    bad = [r for r in runs if "stats" not in r]
    if bad:
        out = {"tool": "isomin/profile", "verdict": "ERROR", **bad[0]}
        print(json.dumps(out, indent=1))
        return 1

    by_key: dict[tuple, dict] = {}
    for r in runs:
        for (fname, line, func), (cc, nc, tt, ct, _) in r["stats"].items():
            try:
                fp = Path(fname).resolve()
                rel = fp.relative_to(src).as_posix()
            except Exception:
                continue
            if not (rel.endswith(".py") and fp.is_file()):
                continue  # code compiled from templates or strings carries a fake filename: not source we can inventory
            if a.only and not any(rel == o or rel.startswith(o.rstrip("/") + "/") for o in a.only):
                continue
            cur = by_key.get((rel, line, func))
            if cur is None or tt < cur["tottime_s"]:
                by_key[(rel, line, func)] = {"file": rel, "line": line, "func": func, "ncalls": nc,
                                             "tottime_s": tt, "cumtime_s": ct}
    defs = src_functions(src, a.only)
    spans: dict[str, list[dict]] = {}
    for d in defs:
        spans.setdefault(d["file"], []).append(d)
    # Generator expressions, comprehensions and lambdas are separate code objects: credit their time (and calls) to the def
    # that contains them, so `sum(x for x in ...)` counts as its function, not as a stray "<genexpr>".
    merged: dict[tuple, dict] = {}
    for (rel, line, func), r in by_key.items():
        if func.startswith("<") and func != "<module>":
            inner = [d for d in spans.get(rel, []) if d["decorated_line"] <= line <= d["end"]]
            if inner:
                d = min(inner, key=lambda d: d["end"] - d["decorated_line"])
                k = (rel, d["line"], d["func"])
                m = merged.setdefault(k, {"file": rel, "line": d["line"], "func": d["func"], "ncalls": 0, "tottime_s": 0.0, "cumtime_s": 0.0})
                m["tottime_s"] += r["tottime_s"]
                continue
        k = (rel, line, func)
        m = merged.setdefault(k, {**r, "ncalls": 0, "tottime_s": 0.0, "cumtime_s": 0.0})
        m["ncalls"] += r["ncalls"]; m["tottime_s"] += r["tottime_s"]; m["cumtime_s"] = max(m["cumtime_s"], r["cumtime_s"])
    measured = sorted((r for r in merged.values() if r["func"] != "<module>"), key=lambda r: r["tottime_s"], reverse=True)
    total = sum(r["tottime_s"] for r in measured) or 1e-12
    acc, hot = 0.0, []
    for r in measured:
        r["pct_of_src"] = round(100 * r["tottime_s"] / total, 1)
        if acc < a.hot_pct / 100:
            hot.append(r)
        acc += r["tottime_s"] / total

    seen = {(r["file"], r["line"]) for r in measured}
    # cProfile keys a function by the line of its `def` (or of its first decorator on older Pythons): accept either.
    unmeasured = [d for d in defs if (d["file"], d["line"]) not in seen and (d["file"], d["decorated_line"]) not in seen]
    files: dict[str, dict] = {}
    for d in defs:
        files.setdefault(d["file"], {"functions": 0, "unmeasured": 0, "tottime_s": 0.0})["functions"] += 1
    for d in unmeasured:
        files[d["file"]]["unmeasured"] += 1
    for r in merged.values():
        files.setdefault(r["file"], {"functions": 0, "unmeasured": 0, "tottime_s": 0.0})["tottime_s"] += r["tottime_s"]
    file_rows = [{"file": f, **v, "tottime_s": round(v["tottime_s"], 6), "pct_of_src": round(100 * v["tottime_s"] / total, 1),
                  "measured_pct": round(100 * (v["functions"] - v["unmeasured"]) / v["functions"]) if v["functions"] else None}
                 for f, v in files.items()]
    file_rows.sort(key=lambda r: r["tottime_s"], reverse=True)

    meta, tail = runs[0]["meta"], runs[0]["tail"]
    share = round(100 * (total if measured else 0.0) / min(r["meta"]["wall_s"] for r in runs), 1) if meta["wall_s"] > 0 else None
    rc = meta["rc"]
    verdict = {0: "PROFILED", 1: "PROFILED_WITH_FAILURES", 5: "NO_TESTS"}.get(rc, "TESTS_DID_NOT_RUN")  # 2 interrupted/collection error, 3 internal, 4 usage
    walls = [round(r["meta"]["wall_s"], 3) for r in runs]
    out = {
        "tool": "isomin/profile", "verdict": verdict, "pytest_rc": rc, "runs": len(runs), "suite_wall_s": walls,
        "src_functions": len(defs), "measured_functions": len(defs) - len(unmeasured), "unmeasured_functions": len(unmeasured),
        "measured_pct": round(100 * (len(defs) - len(unmeasured)) / len(defs)) if defs else None,
        "src_self_time_s": round(total, 4) if measured else 0.0,
        "src_share_of_suite_wall_pct": share,
        "warning": ("The src code is under 5% of the suite's wall time: the tests mostly wait or drive subprocesses/servers that this in-process profile cannot see. "
                    "The ranking below is real but covers only a sliver of the runtime." if share is not None and share < 5 else None),
        "files": file_rows[:40],
        "hotspots": [{k: (round(v, 6) if isinstance(v, float) else v) for k, v in r.items()} for r in hot[:20]],
        "unmeasured": [{"file": d["file"], "func": d["func"], "line": d["line"]} for d in unmeasured[:200]],
        "note": "Self-time comes from running the project's own tests, a proxy for real load. Unmeasured functions have no timing evidence at all.",
        "pytest_tail": next((l for l in reversed(tail.strip().splitlines()) if not l.startswith("ISOMIN_PROFILE")), ""),
    }
    js = json.dumps(out, indent=1)
    if a.out:
        Path(a.out).write_text(js)
    print(js)
    return 0 if verdict in ("PROFILED", "PROFILED_WITH_FAILURES") else 1  # TESTS_DID_NOT_RUN, NO_TESTS: 1


if __name__ == "__main__":
    sys.exit(main())
