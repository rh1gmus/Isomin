#!/usr/bin/env python3
"""Isomin validate (Python targets).

Runs the same pytest harness against the ORIGINAL and the CANDIDATE trees, diffs every
captured observable, checks parse + lint delta + size delta, and optionally benchmarks.
Prints compact JSON with a verdict: PASS / FAIL / NO_EVIDENCE / HARNESS_UNSTABLE.

Usage:
  validate.py --orig DIR --cand DIR --harness TESTS_DIR
              [--bench pkg.mod:func --bench-args '[...]' --bench-runs 7 --bench-warmup 2]
              [--freeze-time 'YYYY-MM-DD HH:MM:SS' [--freeze-mode fixed|start]] [--project-root DIR]
              [--baseline-repeats 2] [--no-lint] [--no-cache] [--pytest-args "-k foo"] [--allow-surface-change] [--out FILE]

Module surface (static, no execution): a harness that only imports the function under test cannot see a deleted
public constant or a renamed parameter. validate therefore also compares the public surface of orig and cand: top-level
functions, classes (and their public methods), variables and `__init__` re-exports that are public (no leading underscore,
or named in `__all__`), parameter names/kinds/defaults, and literal constant values. A removed or changed item FAILs the
verdict; added names are only reported. `--allow-surface-change` downgrades it to a warning for a deliberate API change.

Run without --bench after each change batch; add --bench for the final validation.
The original's harness results are cached (keyed by a hash of orig + harness + args), so
per-batch runs only execute the candidate. Keep the harness OUTSIDE both trees.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from iso_common import NETWORK_GUARD, aggregate, clean_env, find_py_files

TRUNC = 240


def _t(s, n=TRUNC):
    s = s if isinstance(s, str) else json.dumps(s, default=str)
    return s if len(s) <= n else s[:n] + f"...(+{len(s) - n} chars)"


def tree_hash(*paths: Path, extra: str = "") -> str:
    h = hashlib.sha256(extra.encode())
    for base in paths:
        for p in find_py_files([str(base)]) + sorted(base.rglob("*.json")) + sorted(base.rglob("*.yaml")):
            h.update(str(p.relative_to(base)).encode())
            h.update(p.read_bytes())
    return h.hexdigest()[:16]


def find_faketime() -> str | None:
    """libfaketime shared object, from $ISOMIN_FAKETIME_LIB or the usual distro locations."""
    import glob
    cands = [os.environ.get("ISOMIN_FAKETIME_LIB", "")] + sorted(
        glob.glob("/usr/lib/*/faketime/libfaketime.so.1") + glob.glob("/usr/lib/faketime/libfaketime.so.1"))
    return next((c for c in cands if c and os.path.isfile(c)), None)


def make_sandbox(td: Path, target: Path, harness: Path, project_root: Path) -> tuple[Path, Path]:
    """Project-shaped run root: symlink every project item, copy the harness to tests/, link
    the tree under test as src/. Code that locates src/ or config/ relative to the tests (e.g.
    Path(__file__).parents[1] / 'src') then reaches the tree under test, not the original."""
    root = td / "proj"
    root.mkdir()
    for item in project_root.iterdir():
        if item.name in ("src", "tests", ".git", ".isomin_cache"):
            continue
        os.symlink(item, root / item.name)
    os.symlink(target, root / "src")
    shutil.copytree(harness, root / "tests", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    return root, root / "tests"


def run_harness(target: Path, harness: Path, pytest_args: list[str], timeout: int,
                freeze: str | None = None, project_root: Path | None = None, freeze_mode: str = "fixed") -> dict:
    with tempfile.TemporaryDirectory(prefix="iso_run_") as td:
        td = Path(td)
        obs = td / "obs.json"
        basetemp = td / "bt"
        env = clean_env()
        run_dir, run_harness_dir = td, harness
        norm = [[str(basetemp), "<TMP>"], [str(target), "<TARGET>"], [str(harness), "<HARNESS>"]]
        if project_root:
            run_dir, run_harness_dir = make_sandbox(td, target, harness, project_root)
            norm = [[str(run_dir / "src"), "<TARGET>"], [str(run_harness_dir), "<HARNESS>"],
                    [str(run_dir), "<PROJECT>"]] + norm
        env.update({
            "PYTHONPATH": os.pathsep.join([str(target), str(HERE), env.get("PYTHONPATH", "")]),
            "PYTHONHASHSEED": "0", "PYTHONDONTWRITEBYTECODE": "1",
            "ISOMIN_OBS_OUT": str(obs),
            "ISOMIN_NORMALIZE": json.dumps(norm),
            "ISOMIN_TARGET": str(target),
        })
        if freeze:  # harness subprocess only; benchmarks are never frozen
            lib = find_faketime()
            if not lib:
                return {"error": "--freeze-time needs libfaketime (set ISOMIN_FAKETIME_LIB or install it)"}
            env["LD_PRELOAD"] = lib + (os.pathsep + env["LD_PRELOAD"] if env.get("LD_PRELOAD") else "")
            env["FAKETIME"] = ("@" if freeze_mode == "start" else "") + freeze  # fixed: clock never moves; start: begins here, ticks
            env["FAKETIME_DONT_FAKE_MONOTONIC"] = "1"
        args = [sys.executable, "-m", "pytest", str(run_harness_dir), "-q", "-p", "iso_pytest_plugin",
                "-p", "no:cacheprovider", "--basetemp", str(basetemp), "-o", "console_output_style=classic"]
        try:
            import hypothesis  # noqa: F401
            args += ["--hypothesis-seed=0"]
        except ImportError:
            pass
        args += pytest_args
        t0 = time.perf_counter()
        try:
            cp = subprocess.run(args, cwd=run_dir, env=env, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return {"error": f"harness timeout after {timeout}s"}
        wall = time.perf_counter() - t0
        if not obs.exists():
            return {"error": "harness produced no observations (collection/internal error)",
                    "pytest_exit": cp.returncode, "tail": cp.stdout[-1200:] + cp.stderr[-800:]}
        data = json.loads(obs.read_text())
        data["wall_s"] = round(wall, 3)
        data["pytest_exit"] = cp.returncode
        if cp.returncode in (2, 3, 4):  # interrupted / internal error / usage error
            data["error"] = f"pytest exit {cp.returncode}"
            data["tail"] = cp.stdout[-1200:] + cp.stderr[-800:]
        return data


def diff_obs(a: dict, b: dict, limit: int = 15) -> tuple[list, int]:
    diffs = []
    ta, tb = a["tests"], b["tests"]
    for nid in sorted(set(ta) - set(tb)):
        diffs.append({"test": nid, "what": "missing in candidate run"})
    for nid in sorted(set(tb) - set(ta)):
        diffs.append({"test": nid, "what": "only in candidate run"})
    for nid in sorted(set(ta) & set(tb)):
        x, y = ta[nid], tb[nid]
        for field in ("phases", "stdout", "stderr"):
            if x.get(field) != y.get(field):
                diffs.append({"test": nid, "what": field, "orig": _t(x.get(field)), "cand": _t(y.get(field))})
        ox, oy = x.get("observed", []), y.get("observed", [])
        if ox != oy:
            if len(ox) != len(oy):
                diffs.append({"test": nid, "what": "observe count",
                              "orig": len(ox), "cand": len(oy)})
            for (la, va), (lb, vb) in zip(ox, oy):
                if la != lb or va != vb:
                    diffs.append({"test": nid, "what": f"observed[{la}]", "orig": _t(va), "cand": _t(vb)})
                    break
    return diffs[:limit], len(diffs)


def summarize(run: dict) -> dict:
    outcomes = {}
    for t in run.get("tests", {}).values():
        o = t["phases"].get("call", t["phases"].get("setup", {})).get("outcome", "?")
        outcomes[o] = outcomes.get(o, 0) + 1
    n_obs = sum(len(t.get("observed", [])) for t in run.get("tests", {}).values())
    failing = sorted(k for k, t in run.get("tests", {}).items()
                     if t["phases"].get("call", t["phases"].get("setup", {})).get("outcome") in ("failed", "error"))
    return {"tests": len(run.get("tests", {})), "outcomes": outcomes, "observations": n_obs,
            "wall_s": run.get("wall_s")} | ({"failing": failing[:20]} if failing else {})


def find_ruff_config(start: Path) -> Path | None:
    for d in [start, *start.parents]:
        for n in ("ruff.toml", ".ruff.toml", "pyproject.toml"):
            f = d / n
            if f.is_file() and (n != "pyproject.toml" or "[tool.ruff" in f.read_text("utf-8", errors="ignore")):
                return f
    return None


def lint(target: Path, cfg: Path | None = None, rel: Path | None = None) -> dict | None:
    """Count ruff findings by rule. With a project config, BOTH trees are linted in a scratch copy of the same shape
    (config at the root, the tree at `rel`), so per-file ignores and settings apply equally wherever the candidate lives."""
    ruff = shutil.which("ruff")
    if not ruff:
        return None
    with tempfile.TemporaryDirectory(prefix="iso_lint_") as td:
        if cfg and rel is not None:
            shutil.copy2(cfg, Path(td) / cfg.name)
            shutil.copytree(target, Path(td) / rel, ignore=shutil.ignore_patterns(".isomin_cache", "__pycache__"))
            where, cwd = str(rel), td
        else:
            where, cwd = str(target), None
        cp = subprocess.run([ruff, "check", "--output-format", "json", "--no-cache", "--exit-zero", where],
                            capture_output=True, text=True, cwd=cwd)
    try:
        items = json.loads(cp.stdout or "[]")
    except json.JSONDecodeError:
        return {"error": cp.stderr[-400:]}
    counts: dict[str, int] = {}
    for i in items:
        counts[i.get("code") or "syntax"] = counts.get(i.get("code") or "syntax", 0) + 1
    return counts


def _sig(fn) -> str:
    a = fn.args
    pos = [x.arg for x in a.posonlyargs + a.args]
    defs = [None] * (len(pos) - len(a.defaults)) + [ast.dump(d) for d in a.defaults]
    kw = [(x.arg, ast.dump(d) if d is not None else None) for x, d in zip(a.kwonlyargs, a.kw_defaults)]
    return json.dumps({"pos": list(zip(pos, defs)), "posonly": len(a.posonlyargs), "vararg": a.vararg.arg if a.vararg else None,
                       "kw": kw, "kwarg": a.kwarg.arg if a.kwarg else None, "async": isinstance(fn, ast.AsyncFunctionDef)})


def _flat(body):
    for n in body:
        yield n
        if isinstance(n, (ast.If, ast.Try, ast.With)):
            for blk in (getattr(n, "body", []), getattr(n, "orelse", []), getattr(n, "finalbody", []),
                        *[h.body for h in getattr(n, "handlers", [])]):
                yield from _flat(blk)


def surface(root: Path) -> dict:
    """Public surface by static parse: {'file:name': description}. Nothing is imported or run."""
    out: dict = {}
    for p in find_py_files([str(root)]):
        try:
            tree = ast.parse(p.read_bytes())
        except SyntaxError:
            continue
        rel = p.relative_to(root).as_posix()
        allnames: set = set()
        for n in _flat(tree.body):
            if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__all__" for t in n.targets):
                try:
                    allnames = set(ast.literal_eval(n.value))
                except Exception:
                    pass
        pub = lambda name: (not name.startswith("_")) or (name.startswith("__") and name.endswith("__")) or name in allnames  # noqa: E731
        for n in _flat(tree.body):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and pub(n.name):
                out[f"{rel}:{n.name}"] = "function " + _sig(n)
            elif isinstance(n, ast.ClassDef) and pub(n.name):
                out[f"{rel}:{n.name}"] = "class"
                for m in n.body:
                    if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)) and pub(m.name):
                        out[f"{rel}:{n.name}.{m.name}"] = "method " + _sig(m)
            elif isinstance(n, (ast.Assign, ast.AnnAssign)):
                targets = n.targets if isinstance(n, ast.Assign) else [n.target]
                for t in targets:
                    for x in ast.walk(t):
                        if isinstance(x, ast.Name) and pub(x.id) and x.id != "__all__":
                            if isinstance(n.value, ast.Lambda):
                                out[f"{rel}:{x.id}"] = "function " + _sig(n.value)
                                continue
                            try:
                                val = repr(ast.literal_eval(n.value)) if n.value is not None else "?"
                            except Exception:
                                val = "<computed>"
                            out[f"{rel}:{x.id}"] = "variable " + val
            elif isinstance(n, (ast.Import, ast.ImportFrom)) and p.name == "__init__.py":
                for al in n.names:
                    nm = (al.asname or al.name).split(".")[0]
                    if pub(nm):
                        out[f"{rel}:{nm}"] = "import"
        if allnames:
            out[f"{rel}:__all__"] = "all " + json.dumps(sorted(allnames))
    return out


def _unknown_pair(a: str, b: str) -> bool:
    """A variable whose value is computed on one side (str("x") vs "x") cannot be compared statically: existence is all we check."""
    return a.startswith("variable ") and b.startswith("variable ") and "<computed>" in (a[9:], b[9:])


def surface_diff(orig: Path, cand: Path) -> dict:
    so, sc = surface(orig), surface(cand)
    return {"removed": sorted(set(so) - set(sc)), "added": sorted(set(sc) - set(so)),
            "changed": sorted(k for k in set(so) & set(sc) if so[k] != sc[k] and not _unknown_pair(so[k], sc[k]))}


def parse_check(target: Path) -> list:
    errs = []
    for p in find_py_files([str(target)]):
        try:
            compile(p.read_bytes(), str(p), "exec", dont_inherit=True)
        except SyntaxError as e:
            errs.append(f"{p.relative_to(target)}:{e.lineno}: {e.msg}")
    return errs


BENCH_RUNNER = NETWORK_GUARD + r'''
import importlib, json, statistics, sys, time, tracemalloc, gc
entry, args_json, runs, warm = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
mod, _, fn = entry.partition(":")
f = getattr(importlib.import_module(mod), fn)
a = json.loads(args_json) if args_json else []
def call():
    r = f(**a) if isinstance(a, dict) else f(*a)
    if hasattr(r, "__next__"):
        for _ in r: pass
for _ in range(warm): call()
ts = []
for _ in range(runs):
    gc.collect(); t = time.perf_counter(); call(); ts.append(time.perf_counter() - t)
gc.collect(); tracemalloc.start(); call(); _, peak = tracemalloc.get_traced_memory(); tracemalloc.stop()
print(json.dumps({"median_s": statistics.median(ts), "min_s": min(ts),
                  "stdev_s": statistics.pstdev(ts), "runs": runs, "peak_alloc_bytes": peak}))
'''


def bench(target: Path, entry: str, args_json: str, runs: int, warm: int, timeout: int) -> dict:
    with tempfile.TemporaryDirectory(prefix="iso_bench_") as td:
        r = Path(td, "iso_bench_runner.py")
        r.write_text(BENCH_RUNNER)
        env = clean_env(PYTHONPATH=str(target) + os.pathsep + os.environ.get("PYTHONPATH", ""),
                        PYTHONHASHSEED="0", PYTHONDONTWRITEBYTECODE="1")
        try:
            cp = subprocess.run([sys.executable, str(r), entry, args_json or "", str(runs), str(warm)],
                                cwd=td, env=env, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return {"error": "bench timeout"}
        try:
            return json.loads(cp.stdout.strip().splitlines()[-1])
        except Exception:
            return {"error": _t(cp.stderr[-600:], 600)}


def pct(a, b):
    return round(100 * (b - a) / a, 1) if a else None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--orig", required=True)
    ap.add_argument("--cand", required=True)
    ap.add_argument("--harness", required=True)
    ap.add_argument("--pytest-args", default="")
    ap.add_argument("--freeze-time", metavar="'YYYY-MM-DD HH:MM:SS'",
                    help="start the harness clock here (libfaketime; harness only, never the benchmark)")
    ap.add_argument("--freeze-mode", choices=("fixed", "start"), default="fixed",
                    help="fixed (default): time.time() never moves, so log timestamps are reproducible; "
                         "start: clock begins at --freeze-time and ticks (for code that needs time to pass)")
    ap.add_argument("--project-root", metavar="DIR",
                    help="orig project root; run each tree in a sandbox laid out like it (src/ = the tree "
                         "under test, tests/ = the harness copy, everything else symlinked)")
    ap.add_argument("--baseline-repeats", type=int, default=2,
                    help="run the original N times to detect a nondeterministic harness (cached after)")
    ap.add_argument("--bench")
    ap.add_argument("--bench-args", default="")
    ap.add_argument("--bench-runs", type=int, default=7)
    ap.add_argument("--bench-warmup", type=int, default=2)
    ap.add_argument("--no-lint", action="store_true")
    ap.add_argument("--allow-surface-change", action="store_true",
                    help="a removed or changed public name/signature/constant is a warning, not a FAIL (deliberate API change)")
    ap.add_argument("--no-cache", action="store_true")
    ap.add_argument("--cache-dir", default=".isomin_cache")
    ap.add_argument("--timeout", type=int, default=900)
    ap.add_argument("--out")
    a = ap.parse_args()

    t0 = time.perf_counter()
    orig, cand, harness = (Path(p).resolve() for p in (a.orig, a.cand, a.harness))
    pargs = shlex.split(a.pytest_args)
    proot = Path(a.project_root).resolve() if a.project_root else None
    out: dict = {"tool": "isomin/validate", "version": "0.1", "verdict": None, "reasons": []}
    if a.freeze_time:
        out["freeze_time"] = f"{a.freeze_time} ({a.freeze_mode})"
    if proot:
        out["project_root"] = str(proot)

    # 1. parse
    perr = parse_check(cand)
    out["parse_errors"] = perr
    if perr:
        out["verdict"] = "FAIL"; out["reasons"].append("candidate does not parse")

    # 1b. public surface (static)
    if not perr:
        sd = surface_diff(orig, cand)
        out["surface"] = {k: v[:12] for k, v in sd.items()} | {"counts": {k: len(v) for k, v in sd.items()}}
        if sd["removed"] or sd["changed"]:
            msg = f"public surface changed: {len(sd['removed'])} removed, {len(sd['changed'])} changed ({', '.join((sd['removed'] + sd['changed'])[:4])})"
            if a.allow_surface_change:
                out["reasons"].append("warning: " + msg)
            else:
                out["verdict"] = "FAIL"; out["reasons"].append(msg)

    # 2. harness: original (cached) and candidate
    if not perr:
        key = tree_hash(orig, harness, extra=json.dumps([pargs, a.baseline_repeats, sys.version,
                                                         a.freeze_time, a.freeze_mode, str(proot)]))
        cache = Path(a.cache_dir) / f"orig_{key}.json"
        base, cached = None, False
        if not a.no_cache and cache.exists():
            base, cached = json.loads(cache.read_text()), True
        else:
            runs = [run_harness(orig, harness, pargs, a.timeout, a.freeze_time, proot, a.freeze_mode)
                    for _ in range(max(1, a.baseline_repeats))]
            bad = next((r for r in runs if "error" in r), None)
            if bad:
                out["verdict"] = "FAIL"; out["reasons"].append(f"baseline harness error: {bad['error']}")
                out["baseline_error"] = bad
            else:
                base = runs[0]
                unstable = []
                for r in runs[1:]:
                    d, n = diff_obs(runs[0], r)
                    if n:
                        unstable.extend(d)
                if unstable:
                    out["verdict"] = out["verdict"] or "HARNESS_UNSTABLE"
                    out["reasons"].append("original gives different results run-to-run; "
                                          "seed randomness / freeze time / fix ordering before trusting a PASS")
                    out["unstable_examples"] = unstable[:10]
                    base = None
                elif not a.no_cache:
                    cache.parent.mkdir(parents=True, exist_ok=True)
                    cache.write_text(json.dumps(base))
        if base is not None:
            out["baseline"] = summarize(base) | {"cached": cached}
            bad = sum(v for k, v in out["baseline"]["outcomes"].items() if k in ("failed", "error"))
            if bad:
                out["reasons"].append(
                    f"warning: {bad} test(s) fail on the ORIGINAL itself (the candidate is compared against them, so a "
                    "PASS says nothing about their coverage); with -x the run stops at the first, silently shrinking the harness")
            miss = sorted(n for n, t in base["tests"].items()
                          if any("CassetteMiss" in (ph.get("exc_type") or "") for ph in t["phases"].values()))
            passed = out["baseline"]["outcomes"].get("passed", 0)
            if not base["tests"]:
                out["verdict"] = out["verdict"] or "NO_EVIDENCE"; out["reasons"].append("harness collected 0 tests")
            elif miss:
                out["verdict"] = "FAIL"
                out["reasons"].append(f"baseline harness error: {len(miss)} test(s) hit a missing or stale cassette on the ORIGINAL "
                                      "(record it with record_fixtures.py or write it with make_cassette()); identical failures are not evidence")
                out["baseline_cassette_misses"] = miss[:10]
            elif passed == 0:
                out["verdict"] = out["verdict"] or "NO_EVIDENCE"
                out["reasons"].append("every test fails on the ORIGINAL: the candidate would only be compared against identical failures")
            else:
                cr = run_harness(cand, harness, pargs, a.timeout, a.freeze_time, proot, a.freeze_mode)
                if "error" in cr and "tests" not in cr:
                    out["verdict"] = "FAIL"; out["reasons"].append(f"candidate harness error: {cr['error']}")
                    out["candidate_error"] = {k: cr.get(k) for k in ("error", "pytest_exit", "tail")}
                else:
                    out["candidate"] = summarize(cr)
                    diffs, n = diff_obs(base, cr)
                    out["behavior_diffs_total"] = n
                    out["behavior_diffs"] = diffs
                    if n:
                        out["verdict"] = "FAIL"; out["reasons"].append(f"{n} behavioral difference(s)")
                    if out["baseline"]["observations"] == 0:
                        out["reasons"].append("warning: no observe() calls; only outcomes/stdout/exceptions compared")

    # 3. lint delta
    if not a.no_lint:
        cfg = find_ruff_config(orig)
        rel = orig.relative_to(cfg.parent) if cfg else None
        lo, lc = lint(orig, cfg, rel), lint(cand, cfg, rel)
        if lo is None:
            out["lint"] = "skipped (ruff not found)"
        else:
            new = {k: lc.get(k, 0) - lo.get(k, 0) for k in lc if lc.get(k, 0) > lo.get(k, 0)}
            fixed = {k: lo[k] - lc.get(k, 0) for k in lo if lo[k] > lc.get(k, 0)}
            out["lint"] = {"orig_total": sum(lo.values()), "cand_total": sum(lc.values()),
                           "new_by_rule": new, "resolved_by_rule": fixed}
            if new:
                out["verdict"] = out["verdict"] or "FAIL"
                out["reasons"].append(f"new lint warnings: {new}")

    # 4. size delta
    so, sc = aggregate(find_py_files([str(orig)]))["totals"], aggregate(find_py_files([str(cand)]))["totals"]
    out["size"] = {k: {"orig": so[k], "cand": sc[k], "pct": pct(so[k], sc[k])}
                   for k in ("bytes", "lines", "code_lines", "tokens", "cc_max")}

    # 5. benchmark (final validation only)
    if a.bench and out["verdict"] in (None, "PASS"):
        bo = bench(orig, a.bench, a.bench_args, a.bench_runs, a.bench_warmup, a.timeout)
        bc = bench(cand, a.bench, a.bench_args, a.bench_runs, a.bench_warmup, a.timeout)
        b = {"entry": a.bench, "orig": bo, "cand": bc}
        if "error" not in bo and "error" not in bc:
            b["median_pct"] = pct(bo["median_s"], bc["median_s"])
            b["peak_alloc_pct"] = pct(bo["peak_alloc_bytes"], bc["peak_alloc_bytes"])
            noise = max(bo["stdev_s"], bc["stdev_s"])
            b["within_noise"] = abs(bc["median_s"] - bo["median_s"]) <= 2 * noise
            # The only speed claim the report may make. A gain inside the noise band is "no measurable change".
            b["claim"] = ("no measurable change" if b["within_noise"]
                          else "faster" if bc["median_s"] < bo["median_s"] else "SLOWER")
            if b["claim"] == "SLOWER":
                out["reasons"].append(f"warning: candidate is slower on the benchmark ({b['median_pct']}%)")
            elif b["claim"] == "no measurable change":
                out["reasons"].append("note: benchmark gain is inside noise; do not claim a speedup from this entry")
        out["bench"] = b
    elif a.bench:
        out["bench"] = "skipped (verdict already failing)"

    if out["verdict"] is None:
        out["verdict"] = "PASS"
    out["validate_wall_s"] = round(time.perf_counter() - t0, 3)
    js = json.dumps(out, indent=1)
    if a.out:
        Path(a.out).write_text(js)
    print(js)
    return 0 if out["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
