#!/usr/bin/env python3
"""Isomin mutants: does the harness notice if the candidate's CHANGES were wrong?

Mutates only the lines the candidate changed (orig vs cand), one small mutation at a time, and runs
validate.py on each mutant. A mutant that validate.py still PASSes is a survivor: either an equivalent
mutation (harmless) or a gap in the harness. A candidate whose changed lines have survivors has not
been proven equivalent there; add a harness case or explain why the mutant is equivalent.

Usage:
  mutants.py --orig DIR --cand DIR --harness DIR [--max 30] [--jobs 1] [--validate-args "..."] [--out FILE]
Pass the same --freeze-time / --project-root / --pytest-args you give validate.py via --validate-args,
e.g.  --validate-args "--project-root /work/orig --freeze-time '2026-11-20 13:30:00' --pytest-args '-x -q'"
(-x makes a killed mutant fail fast). Prints compact JSON; exit 0 unless --strict and there are survivors.

Mutations (Python): comparison and and/or flips, a dropped boolean clause, `not` removal, if/ternary test
forced True/False, +/- swap, int +1, string emptied, True/False swap, a dropped .lower()/.strip()/... call,
`return x` -> `return None`. Logging calls, docstrings, f-strings and annotations are left alone.
"""
from __future__ import annotations

import argparse
import ast
import copy
import difflib
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from iso_common import clean_env  # noqa: E402
SKIP_DIRS = {"__pycache__", ".git", ".isomin_cache", ".venv", "venv", "node_modules"}
LOG_NAMES = {"debug", "info", "warning", "warn", "error", "exception", "critical", "log"}
STR_CALLS = {"lower", "upper", "casefold", "strip", "lstrip", "rstrip", "title", "swapcase"}
CMP_SWAP = {ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.Lt: ast.LtE, ast.LtE: ast.Lt, ast.Gt: ast.GtE,
            ast.GtE: ast.Gt, ast.Is: ast.IsNot, ast.IsNot: ast.Is, ast.In: ast.NotIn, ast.NotIn: ast.In}


def py_files(root: Path) -> dict[str, Path]:
    out = {}
    for p in sorted(root.rglob("*.py")):
        rel = p.relative_to(root)
        if not (set(rel.parts) & SKIP_DIRS):
            out[rel.as_posix()] = p
    return out


def changed_ranges(orig_text: str | None, cand_text: str) -> list[tuple[int, int]]:
    """Line ranges (1-based, inclusive) of the candidate that differ from the original."""
    cand_lines = cand_text.splitlines()
    if orig_text is None:
        return [(1, len(cand_lines))]
    sm = difflib.SequenceMatcher(None, orig_text.splitlines(), cand_lines, autojunk=False)
    return [(j1 + 1, j2) for tag, _, _, j1, j2 in sm.get_opcodes() if tag in ("replace", "insert") and j2 > j1]


def _is_log_stmt(node: ast.AST) -> bool:
    if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
        f = node.value.func
        return isinstance(f, ast.Attribute) and f.attr in LOG_NAMES
    return False


class Mutator(ast.NodeTransformer):
    """Enumerate (target=None) or apply (target=k) mutations that fall inside `ranges`."""

    def __init__(self, ranges: list[tuple[int, int]], target: int | None = None) -> None:
        self.ranges, self.target, self.count, self.sites = ranges, target, 0, []

    def _in(self, node: ast.AST) -> bool:
        ln = getattr(node, "lineno", None)
        return ln is not None and any(a <= ln <= b for a, b in self.ranges)

    def options(self, node: ast.AST):
        """Yield (operator, description, factory) for this node. A factory returns the replacement node."""
        if isinstance(node, ast.Compare):
            for i, op in enumerate(node.ops):
                if type(op) in CMP_SWAP:
                    def f(node=node, i=i, op=op):
                        n = copy.deepcopy(node); n.ops[i] = CMP_SWAP[type(op)](); return n
                    yield "cmp", f"{type(op).__name__} -> {CMP_SWAP[type(op)].__name__}", f
        elif isinstance(node, ast.BoolOp):
            other = ast.Or if isinstance(node.op, ast.And) else ast.And
            def flip(node=node, other=other):
                n = copy.deepcopy(node); n.op = other(); return n
            yield "boolop", f"{type(node.op).__name__} -> {other.__name__}", flip
            for i in range(len(node.values)):
                def drop(node=node, i=i):
                    vals = [copy.deepcopy(v) for k, v in enumerate(node.values) if k != i]
                    return vals[0] if len(vals) == 1 else ast.BoolOp(op=copy.deepcopy(node.op), values=vals)
                yield "drop-clause", f"drop operand {i + 1} of {len(node.values)}", drop
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            yield "not", "remove `not`", lambda node=node: copy.deepcopy(node.operand)
        elif isinstance(node, (ast.If, ast.While)):
            for val in (True, False):
                def f(node=node, val=val):
                    n = copy.deepcopy(node); n.test = ast.Constant(value=val); return n
                yield "test", f"condition -> {val}", f
        elif isinstance(node, ast.IfExp):
            for val in (True, False):
                def f(node=node, val=val):
                    n = copy.deepcopy(node); n.test = ast.Constant(value=val); return n
                yield "test", f"ternary condition -> {val}", f
        elif isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub)):
            other = ast.Sub if isinstance(node.op, ast.Add) else ast.Add
            def f(node=node, other=other):
                n = copy.deepcopy(node); n.op = other(); return n
            yield "arith", f"{type(node.op).__name__} -> {other.__name__}", f
        elif isinstance(node, ast.Constant):
            v = node.value
            if isinstance(v, bool):
                yield "const", f"{v} -> {not v}", lambda v=v: ast.Constant(value=not v)
            elif isinstance(v, int):
                yield "const", f"{v} -> {v + 1}", lambda v=v: ast.Constant(value=v + 1)
            elif isinstance(v, str) and v:
                yield "const", f"{v[:20]!r} -> ''", lambda: ast.Constant(value="")
        elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
              and node.func.attr in STR_CALLS and not node.args and not node.keywords):
            yield "drop-call", f"drop .{node.func.attr}()", lambda node=node: copy.deepcopy(node.func.value)
        elif isinstance(node, ast.Return) and node.value is not None and not (
                isinstance(node.value, ast.Constant) and node.value.value is None):
            def f(node=node):
                n = copy.deepcopy(node); n.value = ast.Constant(value=None); return n
            yield "return", "return value -> None", f

    def visit(self, node):  # noqa: N802
        if isinstance(node, (ast.JoinedStr, ast.arg)) or _is_log_stmt(node):
            return node
        if isinstance(node, ast.AnnAssign):
            node.value = self.visit(node.value) if node.value is not None else None
            return node
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            returns, node.returns = node.returns, None
            node = self.generic_visit(node)
            node.returns = returns
            return node
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            return node  # docstring or bare string
        if self._in(node):
            for op, desc, factory in self.options(node):
                if self.target is None:
                    self.sites.append({"line": node.lineno, "op": op, "desc": desc})
                elif self.count == self.target:
                    self.count += 1
                    return factory()
                self.count += 1
        return self.generic_visit(node)


def enumerate_sites(path: Path, ranges) -> list[dict]:
    m = Mutator(ranges)
    m.visit(ast.parse(path.read_text()))
    return m.sites


def mutate_source(path: Path, ranges, k: int) -> str | None:
    tree = Mutator(ranges, k).visit(ast.parse(path.read_text()))
    ast.fix_missing_locations(tree)
    try:
        src = ast.unparse(tree)
        compile(src, str(path), "exec")
    except Exception:
        return None
    return src


def pick(sites: list[dict], n: int) -> list[dict]:
    """Up to n sites, spread evenly over (file, line) so every changed area is sampled."""
    sites = sorted(sites, key=lambda s: (s["file"], s["line"], s["k"]))
    if len(sites) <= n:
        return sites
    return [sites[round(i * (len(sites) - 1) / (n - 1))] for i in range(n)] if n > 1 else sites[:1]


def run_mutant(site: dict, a, base_args: list[str], work: Path) -> dict:
    tmp = Path(tempfile.mkdtemp(prefix="mut_", dir=work))
    try:
        tree = tmp / "cand"
        shutil.copytree(a.cand, tree, ignore=shutil.ignore_patterns(*SKIP_DIRS))
        (tree / site["file"]).write_text(site["source"])
        out = tmp / "v.json"
        cmd = [sys.executable, str(HERE / "validate.py"), "--orig", str(a.orig), "--cand", str(tree),
               "--harness", str(a.harness), "--no-lint", "--out", str(out), *base_args]
        try:
            subprocess.run(cmd, capture_output=True, text=True, timeout=a.timeout + 60, cwd=work)
        except subprocess.TimeoutExpired:
            return {"status": "error", "why": "timeout"}
        if not out.exists():
            return {"status": "error", "why": "validate.py produced no result"}
        d = json.loads(out.read_text())
        v = d.get("verdict")
        base = d.get("baseline", {})
        failing = sum(n for k, n in base.get("outcomes", {}).items() if k in ("failed", "error"))
        if v == "PASS" and failing:
            return {"status": "error", "why": f"baseline harness has {failing} failing test(s)",
                    "tests": base.get("tests"), "baseline_failing": failing}
        if v == "PASS":
            if a.property_tests:  # tests of a property of the optimization itself (they fail on the original by design)
                env = clean_env(PYTHONPATH=str(tree), PYTHONDONTWRITEBYTECODE="1")
                pt = subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider",
                                     *shlex.split(a.property_tests)], capture_output=True, text=True,
                                    cwd=a.harness, env=env, timeout=a.timeout + 60)
                if pt.returncode != 0:
                    return {"status": "killed", "why": "property test failed"}
            return {"status": "survived"}
        if v == "FAIL":
            why = (d.get("reasons") or ["?"])[0]
            if "does not parse" in why:
                return {"status": "invalid"}
            if "harness error" in why:  # the tests could not run at all: that proves nothing about the mutant
                return {"status": "error", "why": why[:80]}
            return {"status": "killed", "why": why[:80]}
        return {"status": "error", "why": f"verdict {v}"}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--orig", required=True)
    ap.add_argument("--cand", required=True)
    ap.add_argument("--harness", required=True)
    ap.add_argument("--max", type=int, default=30, help="mutants to test (spread over the changed lines)")
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--validate-args", default="", help="extra arguments for validate.py (quoted string)")
    ap.add_argument("--property-tests", default="",
                    help="pytest arguments (files in --harness) that check a property of the optimization, e.g. "
                         "'test_import_weight.py'. They must pass on the candidate and are run on every mutant "
                         "validate.py passes. Exclude them from validate.py with --pytest-args '--ignore=FILE'.")
    ap.add_argument("--timeout", type=int, default=300, help="per mutant, seconds")
    ap.add_argument("--workdir", default=".isomin_mut")
    ap.add_argument("--strict", action="store_true", help="exit 1 if any mutant survives")
    ap.add_argument("--out")
    a = ap.parse_args()
    a.orig, a.cand, a.harness = (Path(p).resolve() for p in (a.orig, a.cand, a.harness))
    t0 = time.perf_counter()
    work = Path(a.workdir).resolve()
    work.mkdir(parents=True, exist_ok=True)

    of, cf = py_files(a.orig), py_files(a.cand)
    sites: list[dict] = []
    ranges_by_file: dict[str, list] = {}
    for rel, cpath in cf.items():
        otext = of[rel].read_text() if rel in of else None
        ctext = cpath.read_text()
        if otext == ctext:
            continue
        ranges = changed_ranges(otext, ctext)
        ranges_by_file[rel] = ranges
        for k, s in enumerate(enumerate_sites(cpath, ranges)):
            sites.append({**s, "file": rel, "k": k})
    chosen = pick(sites, a.max)
    for s in chosen:
        s["source"] = mutate_source(cf[s["file"]], ranges_by_file[s["file"]], s["k"])
    runnable = [s for s in chosen if s["source"]]
    base_args = shlex.split(a.validate_args) + ["--timeout", str(a.timeout)]
    # Control: the UNMUTATED candidate must PASS with these exact arguments. Otherwise every mutant "fails" for
    # the same unrelated reason (bad pytest args, missing project root) and the score means nothing. This run also
    # warms validate's baseline cache so parallel mutants don't each recompute it.
    results: list[tuple[dict, dict]] = []
    if chosen:
        ctl_file = chosen[0]["file"]
        control = run_mutant({"file": ctl_file, "source": cf[ctl_file].read_text()}, a, base_args, work)
        if control["status"] != "survived":
            out = {"tool": "isomin/mutants", "version": "0.1", "verdict": "ERROR",
                   "error": "control run failed: validate.py does not PASS on the unmutated candidate with these "
                            "arguments (or the baseline harness has failing tests, which with -x truncates the run), "
                            "so no mutant score is meaningful",
                   "control": control, "hint": "run validate.py with the same --validate-args and read its reasons"}
            print(json.dumps(out, indent=1))
            return 2
    if runnable:
        with ThreadPoolExecutor(max_workers=max(1, a.jobs)) as ex:
            results += list(zip(runnable, ex.map(lambda s: run_mutant(s, a, base_args, work), runnable)))
    count = {k: sum(1 for _, r in results if r["status"] == k) for k in ("killed", "survived", "invalid", "error")}
    count["invalid"] += len(chosen) - len(runnable)
    judged = count["killed"] + count["survived"]
    out = {
        "tool": "isomin/mutants", "version": "0.1",
        "changed_files": sorted(ranges_by_file), "sites_total": len(sites), "tested": len(results),
        **count,
        "score_pct": round(100 * count["killed"] / judged, 1) if judged else None,
        "survivors": [{"file": s["file"], "line": s["line"], "op": s["op"], "desc": s["desc"],
                       **({"hint": "turns a branch off; equivalent if that branch is a pure fast path "
                                   "with the original code as its fallback"}
                          if s["op"] == "test" and s["desc"].endswith("False") else {})}
                      for s, r in results if r["status"] == "survived"],
        "errors": [{"file": s["file"], "line": s["line"], "why": r.get("why")}
                   for s, r in results if r["status"] == "error"],
        "note": "a survivor is an equivalent mutation or a harness gap: add a case that kills it, or say why it is "
                "equivalent in the report",
        "wall_s": round(time.perf_counter() - t0, 1),
    }
    js = json.dumps(out, indent=1)
    if a.out:
        Path(a.out).write_text(js)
    print(js)
    return 1 if (a.strict and out["survivors"]) else 0


if __name__ == "__main__":
    sys.exit(main())
