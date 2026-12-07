"""Python adapter for validate.py: the Python-specific checks, moved out of validate.py unchanged.

pytest harness runner, ruff lint, AST public-surface diff, compile() parse check, bench runner.
"""
from __future__ import annotations

import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from iso_common import NETWORK_GUARD, aggregate, clean_env, find_py_files
from iso_lang import Lang, _t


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


class PythonLang(Lang):
    name = "python"
    suffixes = (".py",)
    runtime_tag = sys.version

    def find_files(self, paths):
        return find_py_files(paths)

    def parse_check(self, target):
        return parse_check(target)

    def surface_diff(self, orig, cand):
        return surface_diff(orig, cand)

    def run_harness(self, target, harness, args, timeout, freeze=None, project_root=None, freeze_mode="fixed"):
        return run_harness(target, harness, args, timeout, freeze, project_root, freeze_mode)

    def lint_counts(self, orig, cand):
        cfg = find_ruff_config(orig)
        rel = orig.relative_to(cfg.parent) if cfg else None
        lo, lc = lint(orig, cfg, rel), lint(cand, cfg, rel)
        return None if lo is None else (lo, lc)

    def metrics(self, tree):
        return aggregate(find_py_files([str(tree)]))["totals"]

    def bench(self, target, entry, args_json, runs, warm, timeout):
        return bench(target, entry, args_json, runs, warm, timeout)
