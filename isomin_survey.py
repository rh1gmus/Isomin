#!/usr/bin/env python3
"""Isomin survey (Python targets): crawl a directory, analyze every project in it, write plan documents.

Static only. It reads files; it never imports, runs or edits target code and never writes inside DIR.
Every document comes from templates over measured facts (no AI), so a rerun on the same tree gives
byte-identical output (no timestamps, no absolute paths).

Usage:
  isomin_survey.py DIR --out OUTDIR [--exclude NAME_OR_GLOB ...] [--max-files N] [--max-file-kb N]

Writes OUTDIR/index.md, OUTDIR/survey.json and OUTDIR/projects/<slug>.md, and prints a JSON summary.
OUTDIR must be outside DIR.

A project is a directory with pyproject.toml, setup.py, setup.cfg, Pipfile, requirements*.txt or a .git entry; each .py
file belongs to its nearest such ancestor, and files under none form the "(root)" project.
Readiness classes (what the plan says about proving a change):
  has-tests      the project has test functions: validate.py can use them as the harness
  scaffoldable   no tests, no side-effect imports: scaffold_harness.py can draft a harness from the code
  needs-mocks    no tests and network/process/destructive calls: needs mocks or recorded fixtures first
  analysis-only  nothing to prove against (no functions, or most files do not parse): plan only
"""
from __future__ import annotations

import argparse
import ast
import fnmatch
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from iso_common import SKIP_DIRS, aggregate, scan_risks  # noqa: E402
from triage import recommend  # noqa: E402

try:
    import tomllib
except ImportError:  # python < 3.11
    tomllib = None

SCHEMA = "isomin.survey/1"
MARKERS = ("pyproject.toml", "setup.py", "setup.cfg", "Pipfile")
REQ_RX = re.compile(r"^requirements.*\.txt$")
TOOLING_DIRS = SKIP_DIRS | {"site-packages", ".eggs", ".nox", "htmlcov", ".cache", ".idea", ".vscode"}
VENDOR_DIRS = {"vendor", "third_party", "thirdparty", "_vendor"}
HIGH_CC = 15
TOP_N = 10
CLASS_HELP = {
    "has-tests": "the project has its own tests; they can serve as the equivalence harness",
    "scaffoldable": "no tests, no side-effect imports; a harness can be drafted from the code",
    "needs-mocks": "no tests and side effects (network, processes, destructive calls); mocks or recorded fixtures are needed first",
    "analysis-only": "nothing to prove changes against; the plan is advice only",
}
EDITS = {
    "has-tests": "eligible once the project's tests pass on the original code (checked in the apply phase)",
    "scaffoldable": "eligible once a scaffolded harness is reviewed and passes on the original code",
    "needs-mocks": "blocked until mocks or recorded fixtures exist",
    "analysis-only": "blocked: not provable, plan only",
}


# ------------------------------------------------------------------ crawl
def dir_skip_reason(name: str, path: Path, rel: str, excludes: list[str]) -> str | None:
    if name in TOOLING_DIRS or name.endswith(".egg-info"):
        return "cache-build-or-tooling"
    if (path / "pyvenv.cfg").exists():
        return "virtualenv"
    if name in VENDOR_DIRS:
        return "vendored"
    if any(fnmatch.fnmatch(name, e) or fnmatch.fnmatch(rel, e) for e in excludes):
        return "excluded"
    return None


def crawl(root: Path, excludes: list[str], max_files: int, max_kb: int):
    skipped: dict[str, list[str]] = {}
    markers: dict[str, list[str]] = {}
    pyfiles: list[Path] = []

    def skip(reason: str, rel: str) -> None:
        skipped.setdefault(reason, []).append(rel)

    for dirpath, dirs, files in os.walk(root):
        d0 = Path(dirpath)
        rel_dir = d0.relative_to(root).as_posix()
        if ".git" in dirs or ".git" in files:  # a git repository (or worktree) is a project boundary too
            markers.setdefault(rel_dir, []).append(".git")
        keep = []
        for d in sorted(dirs):
            p = d0 / d
            rel = p.relative_to(root).as_posix()
            if p.is_symlink():
                skip("symlink", rel)
                continue
            reason = dir_skip_reason(d, p, rel, excludes)
            if reason:
                skip(reason, rel)
                continue
            keep.append(d)
        dirs[:] = keep
        for f in sorted(files):
            p = d0 / f
            rel = p.relative_to(root).as_posix()
            if f in MARKERS or REQ_RX.match(f):
                markers.setdefault(rel_dir, []).append(f)
            if not f.endswith(".py"):
                continue
            if p.is_symlink():
                skip("symlink", rel)
            elif p.stat().st_size > max_kb * 1024:
                skip("too-large", rel)
            elif len(pyfiles) >= max_files:
                skip("over-max-files", rel)
            else:
                pyfiles.append(p)
    return pyfiles, markers, skipped


def assign(root: Path, pyfiles: list[Path], markers: dict[str, list[str]]) -> dict[str, list[Path]]:
    """Owner of each file = deepest marker directory above it, else '.' (the root, loose scripts)."""
    roots = sorted(markers, key=lambda r: (r == ".", -len(r)))
    out: dict[str, list[Path]] = {}
    for f in pyfiles:
        rel_dir = f.parent.relative_to(root).as_posix()
        owner = "."
        for r in roots:
            if r == "." or rel_dir == r or rel_dir.startswith(r + "/"):
                owner = r
                break
        out.setdefault(owner, []).append(f)
    return out


# ------------------------------------------------------------------ per-project facts
def is_test(rel: str) -> bool:
    parts = [x.lower() for x in rel.split("/")]
    name = parts[-1]
    return (any(x in ("tests", "test", "testing") for x in parts[:-1])
            or name.startswith("test_") or name.endswith("_test.py") or name == "conftest.py")


def count_tests(path: Path) -> int:
    try:
        tree = ast.parse(path.read_text("utf-8", errors="replace"))
    except SyntaxError:
        return 0
    fn = (ast.FunctionDef, ast.AsyncFunctionDef)
    n = 0
    for node in tree.body:
        if isinstance(node, fn) and node.name.startswith("test"):
            n += 1
        elif isinstance(node, ast.ClassDef):
            n += sum(1 for b in node.body if isinstance(b, fn) and b.name.startswith("test"))
    return n


def dep_name(spec: str) -> str | None:
    m = re.match(r"[A-Za-z0-9][A-Za-z0-9._\-]*", spec.strip())
    return m.group(0).lower() if m else None


def read_deps(pdir: Path) -> dict:
    names: set[str] = set()
    sources: list[str] = []
    pp = pdir / "pyproject.toml"
    if pp.is_file():
        sources.append("pyproject.toml")
        if tomllib:
            try:
                d = tomllib.loads(pp.read_text("utf-8"))
            except Exception:
                d = {}
                sources[-1] = "pyproject.toml (unparseable)"
            proj = d.get("project", {})
            names.update(filter(None, (dep_name(s) for s in proj.get("dependencies", []))))
            for lst in proj.get("optional-dependencies", {}).values():
                names.update(filter(None, (dep_name(s) for s in lst)))
            names.update(k.lower() for k in d.get("tool", {}).get("poetry", {}).get("dependencies", {}) if k.lower() != "python")
    for rq in sorted(pdir.glob("requirements*.txt")):
        sources.append(rq.name)
        for line in rq.read_text("utf-8", errors="replace").splitlines():
            line = line.strip()
            if line and not line.startswith(("#", "-")):
                n = dep_name(line)
                if n:
                    names.add(n)
    for f in ("setup.py", "setup.cfg", "Pipfile"):
        if (pdir / f).is_file():
            sources.append(f + " (not parsed)")
    return {"sources": sources, "count": len(names), "names": sorted(names)[:40]}


def classify(totals: dict, tests: int, risks: dict) -> tuple[str, list[str]]:
    n, parse_err = totals["files"], len(totals["parse_errors"])
    if n == 0:
        return "analysis-only", ["no source files (tests only)"]
    if parse_err * 2 >= n:
        return "analysis-only", [f"{parse_err} of {n} source files do not parse (Python 2 or broken syntax?)"]
    if totals["functions"] == 0:
        return "analysis-only", ["no functions to optimize"]
    if tests:
        return "has-tests", [f"{tests} test functions found"]
    if risks["needs_mocks"]:
        return "needs-mocks", ["side effects: " + ", ".join(sorted(risks["side_effects"]))]
    reasons = ["no side-effect imports found"]
    if risks["nondeterminism"]:
        reasons.append("nondeterminism (" + ", ".join(risks["nondeterminism"]) + "): freeze clocks and seed randomness in the harness")
    return "scaffoldable", reasons


def analyze(root: Path, owner: str, files: list[Path], used_slugs: set[str]) -> dict:
    pdir = root if owner == "." else root / owner
    rel = lambda f: f.relative_to(pdir).as_posix()  # noqa: E731
    src = [f for f in files if not is_test(rel(f))]
    tst = [f for f in files if is_test(rel(f))]
    agg = aggregate(src) if src else aggregate([])
    totals = agg["totals"]
    totals["parse_errors"] = [{"file": rel(Path(e["file"])), "error": e["error"]} for e in totals["parse_errors"]]
    tests = sum(count_tests(f) for f in tst)
    risks = scan_risks(src, root=pdir) if src else {"side_effects": {}, "needs_mocks": False, "nondeterminism": [],
                                                    "concurrency": [], "secrets_flagged": []}
    cls, reasons = classify(totals, tests, risks)
    per_file, funcs = [], []
    for path, m in agg["per_file"].items():
        r = rel(Path(path))
        cc_sum = sum(x["cc"] for x in m["_funcs"])
        per_file.append({"file": r, "code_lines": m["code_lines"], "functions": m["functions"],
                         "cc_max": m["cc_max"], "cc_sum": cc_sum})
        funcs += [{"file": r, "name": x["name"], "line": x["line"], "cc": x["cc"]} for x in m["_funcs"]]
    per_file.sort(key=lambda x: (-x["cc_sum"], -x["code_lines"], x["file"]))
    funcs.sort(key=lambda x: (-x["cc"], x["file"], x["line"]))
    mode = recommend(totals, None, "regular")
    if cls == "analysis-only":
        mode = {"mode": "analyze-only", "module_at_a_time": False, "reasons": reasons}
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", "root" if owner == "." else owner).strip("-") or "project"
    base, k = slug, 2
    while slug in used_slugs:
        slug, k = f"{base}-{k}", k + 1
    used_slugs.add(slug)
    test_dirs = sorted({Path(rel(f)).parent.as_posix() for f in tst})
    return {"id": slug, "path": owner, "name": "(root)" if owner == "." else owner,
            "files": {"source": len(src), "tests": len(tst)}, "test_functions": tests, "test_dirs": test_dirs[:10],
            "totals": totals, "risks": risks, "deps": read_deps(pdir),
            "class": cls, "class_reasons": reasons, "branch_edits": EDITS[cls], "mode": mode,
            "priority_files": per_file[:TOP_N], "priority_functions": funcs[:TOP_N],
            "high_complexity": sum(1 for x in funcs if x["cc"] >= HIGH_CC)}


# ------------------------------------------------------------------ documents
def cell(s) -> str:
    return str(s).replace("|", "\\|").replace("\n", " ")


def table(head: list[str], rows: list[list]) -> list[str]:
    out = ["| " + " | ".join(head) + " |", "|" + "|".join("---" for _ in head) + "|"]
    out += ["| " + " | ".join(cell(c) for c in r) + " |" for r in rows]
    return out


def proof_steps(p: dict) -> list[str]:
    where = p["path"] if p["path"] != "." else "<DIR>"
    cls = p["class"]
    if cls == "has-tests":
        td = ", ".join(f"`{d}`" for d in p["test_dirs"]) or "the test files"
        return [f"Use the project's tests ({td}) as the harness. Build a runner image with the project's dependencies:",
                "   `docker/isomin-build IMAGE " + (f"{where}/pyproject.toml" if "pyproject.toml" in p["deps"]["sources"] else "PKG ...") + "`",
                "Run `validate.py --orig <orig src> --cand <cand src> --harness <tests>` through `docker/isomin-docker`; the tests must pass on the original first.",
                "Check the harness is strong enough with `mutants.py`, and run `diffcheck.py` on pure functions."]
    if cls == "scaffoldable":
        return ["Draft a harness from the code: `scaffold_harness.py --src <source dir> --out <harness dir>`; read `SCAFFOLD.json` for what it did not cover.",
                "Treat the draft as a first pass: it has no domain knowledge. Add real cases where `inferred_review` says values were guessed.",
                "Run `validate.py` and `diffcheck.py` through `docker/isomin-docker`; see `corpus/EVAL.md` for how much a blind harness catches."]
    if cls == "needs-mocks":
        return ["Side effects must be isolated before anything can be proven: write mocks by hand, or record fixtures with `record_fixtures.py` (live calls need an explicit flag and are never done by the survey).",
                "Once a harness replays offline, treat the project as `has-tests`."]
    return ["Nothing to prove against. Read the findings as advice; no change would pass the gate."]


def render_project(p: dict) -> str:
    t, r = p["totals"], p["risks"]
    L = [f"# Plan: {p['name']}", "",
         "Static survey, generated from templates. Nothing was executed or edited.", "",
         "## Summary", ""]
    L += table(["Measure", "Value"], [
        ["Path", f"`{p['path']}`"], ["Readiness", f"**{p['class']}**: {CLASS_HELP[p['class']]}"],
        ["Branch edits", p["branch_edits"]],
        ["Source files / test files", f"{p['files']['source']} / {p['files']['tests']}"],
        ["Test functions", p["test_functions"]],
        ["Code lines / bytes / tokens", f"{t['code_lines']} / {t['bytes']} / {t['tokens']}"],
        ["Functions / max complexity / avg complexity", f"{t['functions']} / {t['cc_max']} / {t['cc_avg']}"],
        [f"Functions with complexity >= {HIGH_CC}", p["high_complexity"]],
        ["Declared dependencies", f"{p['deps']['count']} ({', '.join(p['deps']['sources']) or 'none found'})"],
        ["Recommended mode", f"{p['mode']['mode']}" + (" (one module at a time)" if p["mode"]["module_at_a_time"] else "")]])
    L += ["", "Why this class: " + "; ".join(p["class_reasons"]) + ".", "", "## How to prove changes", ""]
    n = 0
    for s in proof_steps(p):
        if s.startswith("   "):
            L.append(s)
        else:
            n += 1
            L.append(f"{n}. {s}")
    L += ["", "## Risk scan", ""]
    side = r["side_effects"]
    L += ["- Side effects: " + ("; ".join(f"{k}: {', '.join(v[:6])}" for k, v in sorted(side.items())) if side else "none found"),
          "- Nondeterminism: " + (", ".join(r["nondeterminism"]) or "none found"),
          "- Concurrency: " + (", ".join(r["concurrency"]) or "none found")]
    if r["secrets_flagged"]:
        L += ["- **Possible secrets** (values are never copied here; do not send this code to an external service until reviewed): "
              + ", ".join(f"`{s['where']}` ({s['kind']})" for s in r["secrets_flagged"][:10])]
    if t["parse_errors"]:
        L += ["- Files that do not parse: " + ", ".join(f"`{e['file']}`" for e in t["parse_errors"][:10])]
    L += ["", "## Static priorities (unmeasured)", "",
          "Ranked by decision points, not by runtime. Complexity is not cost: a complex function can be cold. "
          "Profile through the project's tests before choosing what to change.", ""]
    if p["priority_files"]:
        L += table(["File", "Code lines", "Functions", "Max cc", "Total cc"],
                   [[f"`{x['file']}`", x["code_lines"], x["functions"], x["cc_max"], x["cc_sum"]] for x in p["priority_files"]])
        L += ["", "Most complex functions:", ""]
        L += table(["Function", "Where", "cc"], [[f"`{x['name']}`", f"`{x['file']}:{x['line']}`", x["cc"]] for x in p["priority_functions"]])
    else:
        L += ["No source functions found."]
    L += ["", "## Mode", ""] + [f"- {x}" for x in p["mode"]["reasons"]]
    L += ["", "## Suggested order", "",
          "1. Establish the proof (section above). Without it, stop here.",
          "2. Run mechanical fixes first (`autofix.py`), one rule group at a time, on a branch.",
          "3. Profile through the tests, then take the files that cost time, one at a time.",
          "4. Report each change with its verdict; revert anything that is not a clean PASS.", "",
          "## Limits", "",
          "Static analysis only: no profile, no dependency install, and the tests were not run, so they may fail or need services. "
          "Gains are unknown until measured."]
    return "\n".join(L) + "\n"


def render_index(name: str, projects: list[dict], skipped: dict, truncated: bool) -> str:
    L = [f"# Isomin survey: {name}", "",
         "Static survey, generated from templates. Nothing was executed or edited, and a rerun on the same tree gives the same files.", "",
         "## Projects", ""]
    L += table(["Project", "Readiness", "Source files", "Code lines", "Tests", "Risk flags", "Mode", "Plan"],
               [[f"`{p['name']}`", p["class"], p["files"]["source"], p["totals"]["code_lines"], p["test_functions"],
                 ", ".join(sorted(p["risks"]["side_effects"]) + (["secrets"] if p["risks"]["secrets_flagged"] else [])) or "-",
                 p["mode"]["mode"], f"[{p['id']}](projects/{p['id']}.md)"] for p in projects])
    L += ["", "## Readiness classes", ""] + [f"- **{k}**: {v}" for k, v in CLASS_HELP.items()]
    L += ["", "## Skipped", ""]
    if skipped:
        for reason in sorted(skipped):
            items = skipped[reason]
            L.append(f"- {reason}: {len(items)}" + (" (" + ", ".join(f"`{i}`" for i in items[:5]) + (", ..." if len(items) > 5 else "") + ")"))
    else:
        L.append("- nothing")
    if truncated:
        L += ["", "**The file cap was reached; some files were not analyzed. Raise `--max-files`.**"]
    return "\n".join(L) + "\n"


# ------------------------------------------------------------------ main
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dir")
    ap.add_argument("--out", required=True)
    ap.add_argument("--exclude", action="append", default=[], help="directory name, relative path or glob to skip (repeatable)")
    ap.add_argument("--max-files", type=int, default=5000)
    ap.add_argument("--max-file-kb", type=int, default=1024)
    a = ap.parse_args()
    root, out = Path(a.dir).resolve(), Path(a.out).resolve()
    if not root.is_dir():
        print(json.dumps({"error": f"not a directory: {a.dir}"}))
        return 2
    if out == root or root in out.parents:
        print(json.dumps({"error": "--out must be outside the surveyed directory (the survey never writes there)"}))
        return 2
    pyfiles, markers, skipped = crawl(root, a.exclude, a.max_files, a.max_file_kb)
    truncated = bool(skipped.get("over-max-files"))
    used: set[str] = set()
    owned = assign(root, pyfiles, markers)
    projects = [analyze(root, owner, owned[owner], used) for owner in sorted(owned)]
    (out / "projects").mkdir(parents=True, exist_ok=True)
    for p in projects:
        (out / "projects" / f"{p['id']}.md").write_text(render_project(p), encoding="utf-8")
    (out / "index.md").write_text(render_index(root.name, projects, skipped, truncated), encoding="utf-8")
    survey = {"schema": SCHEMA, "root": root.name,
              "settings": {"exclude": sorted(a.exclude), "max_files": a.max_files, "max_file_kb": a.max_file_kb},
              "skipped": {k: sorted(v) for k, v in sorted(skipped.items())}, "truncated": truncated, "projects": projects}
    (out / "survey.json").write_text(json.dumps(survey, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    written = {f"{p['id']}.md" for p in projects}
    stale = sorted(f.name for f in (out / "projects").glob("*.md") if f.name not in written)
    counts: dict[str, int] = {}
    for p in projects:
        counts[p["class"]] = counts.get(p["class"], 0) + 1
    print(json.dumps({"tool": "isomin/survey", "schema": SCHEMA, "projects": len(projects), "classes": counts,
                      "files_analyzed": len(pyfiles), "skipped": {k: len(v) for k, v in sorted(skipped.items())},
                      "truncated": truncated, "out": str(out), "stale_plan_files": stale}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
