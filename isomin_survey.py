#!/usr/bin/env python3
"""Isomin survey (Python targets): crawl a directory, analyze every project in it, write plan documents.

Static only. It reads files; it never imports, runs or edits target code and never writes inside DIR.
Every document comes from templates over measured facts (no AI), so a rerun on the same tree gives
byte-identical output (no timestamps, no absolute paths).

Usage:
  isomin_survey.py DIR --out OUTDIR [--exclude NAME_OR_GLOB ...] [--max-files N] [--max-file-kb N] [--profiles PROFDIR]

--profiles PROFDIR reads isomin_profile.py results named <project id>.json (ids are in index.md). The survey still executes
nothing: has-tests plans always carry the ready-made profile command, and where a result file exists the plan gains a
"Measured priorities" section (hotspots from the project's own tests, and the functions no test reaches).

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
import hashlib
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

SCHEMA = "isomin.survey/2"
MARKERS = ("pyproject.toml", "setup.py", "setup.cfg", "Pipfile")
REQ_RX = re.compile(r"^requirements.*\.txt$")
TOOLING_DIRS = SKIP_DIRS | {"site-packages", ".eggs", ".nox", "htmlcov", ".cache", ".idea", ".vscode"}
VENDOR_DIRS = {"vendor", "third_party", "thirdparty", "_vendor"}
HIGH_CC = 15
SIMILAR_MIN_BYTES = 200   # smaller files (empty __init__.py, tiny stubs) say nothing about similarity
SIMILAR_PCT = 50          # share of distinct non-trivial files two projects have in common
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
    if tst and not tests:
        reasons.append(f"{len(tst)} test-named file(s) contain no test functions (scripts or fixtures?), so they cannot serve as a harness")
    hashes = []
    for f in files:
        b = f.read_bytes()
        hashes.append((rel(f), hashlib.sha256(b).hexdigest(), len(b)))
    content_hash = hashlib.sha256("\n".join(f"{r}:{h}" for r, h, _ in sorted(hashes)).encode()).hexdigest()[:16]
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
            "content_hash": content_hash, "duplicates": {"exact_of": None, "same_as": [], "similar": []},
            "_file_hashes": hashes,
            "totals": totals, "risks": risks, "deps": read_deps(pdir),
            "class": cls, "class_reasons": reasons, "branch_edits": EDITS[cls], "mode": mode,
            "profile_layout": profile_layout([rel(f) for f in src], test_dirs), "profile": None,
            "priority_files": per_file[:TOP_N], "priority_functions": funcs[:TOP_N],
            "high_complexity": sum(1 for x in funcs if x["cc"] >= HIGH_CC)}


def profile_layout(src_rels: list[str], test_dirs: list[str]) -> dict:
    """Where isomin_profile.py should look: a src/ tree, or packages at the project root (then --only names them)."""
    tops = sorted({r.split("/")[0] for r in src_rels if "/" in r})
    if tops == ["src"]:
        src, only = "src", []
    else:
        src, only = ".", tops
    tt = sorted({d.split("/")[0] if d != "." else "." for d in test_dirs})
    tests = "tests" if "tests" in tt else (tt[0] if tt else "tests")
    return {"src": src, "only": only, "tests": tests}


def load_profiles(pdir: Path | None) -> dict[str, dict]:
    """isomin_profile.py outputs by project id. Anything that is not one is ignored, never trusted."""
    out: dict[str, dict] = {}
    for f in sorted(pdir.glob("*.json")) if pdir and pdir.is_dir() else []:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(d, dict) and d.get("tool") == "isomin/profile" and isinstance(d.get("verdict"), str):
            out[f.stem] = {"verdict": d["verdict"], "pytest_tail": str(d.get("pytest_tail", ""))[:160], "runs": d.get("runs"),
                           "suite_wall_s": d.get("suite_wall_s"), "src_functions": d.get("src_functions"),
                           "measured_pct": d.get("measured_pct"), "unmeasured_functions": d.get("unmeasured_functions"),
                           "src_self_time_s": d.get("src_self_time_s"),
                           "hotspots": [{k: h.get(k) for k in ("file", "func", "line", "ncalls", "tottime_s", "pct_of_src")}
                                        for h in (d.get("hotspots") or [])[:10] if isinstance(h, dict)],
                           "unmeasured": [{k: u.get(k) for k in ("file", "func", "line")} for u in (d.get("unmeasured") or [])[:30] if isinstance(u, dict)]}
    return out


def profile_cell(p: dict) -> str:
    pr = p.get("profile")
    if not pr:
        return "-"
    return {"PROFILED": f"{pr['measured_pct']}% measured", "PROFILED_WITH_FAILURES": f"{pr['measured_pct']}% measured, tests failing"}.get(pr["verdict"], pr["verdict"])


def profile_section(p: dict) -> list[str]:
    where = p["path"] if p["path"] != "." else "<DIR>"
    lay = p["profile_layout"]
    base = f"/work/{where}" if where != "<DIR>" else "/work"
    cmd = (f"docker/isomin-docker IMAGE <DIR> isomin_profile.py --src {base}/{lay['src']}".replace("/./", "/").rstrip("/")
           + "".join(f" --only {o}" for o in lay["only"]) + f" --tests {base}/{lay['tests']} --project-root {base}")
    L = ["## Profile through the tests", "",
         "Run this to measure which functions the project's own tests spend time in (it executes the tests, so only in the runner image, "
         "on a `git archive` of the committed tree; deselect tests that need `git`/`docker`):", "", f"    {cmd}", ""]
    pr = p.get("profile")
    if not pr:
        return L + ["No profile result was supplied (`--profiles`).", ""]
    if pr["verdict"] in ("TESTS_DID_NOT_RUN", "NO_TESTS", "ERROR", "timeout"):
        return L + [f"**Profile result: {pr['verdict']}.** The tests did not run, so there are no numbers. Fix the runner image or the test selection and rerun.", ""]
    L += ["## Measured priorities", "",
          f"From the project's own tests (a proxy for real load, not a measurement of it): {pr['pytest_tail']}. "
          f"{pr['measured_pct']}% of {pr['src_functions']} source functions were called by a test; src self-time {pr['src_self_time_s']}s."]
    if pr["verdict"] == "PROFILED_WITH_FAILURES":
        L += ["", "**Some tests fail, so treat these numbers with care and do not start edits: the baseline must pass first.**"]
    L += [""]
    if pr["hotspots"]:
        L += table(["Function", "Where", "Calls", "Self s", "% of src"],
                   [[f"`{h['func']}`", f"`{h['file']}:{h['line']}`", h["ncalls"], h["tottime_s"], h["pct_of_src"]] for h in pr["hotspots"]])
    if pr["unmeasured_functions"]:
        L += ["", f"{pr['unmeasured_functions']} function(s) no test reaches have no timing evidence; a speed claim there is unsupported until a harness covers them"
              + (": " + ", ".join(f"`{u['file']}:{u['func']}`" for u in pr["unmeasured"][:10]) + (", ..." if pr["unmeasured_functions"] > 10 else "")) + "."]
    return L + [""]


def find_duplicates(projects: list[dict]) -> list[list[str]]:
    """Mark exact copies (same relative paths and contents) and similar projects (share many non-trivial files)."""
    by_hash: dict[str, list[dict]] = {}
    for p in projects:
        by_hash.setdefault(p["content_hash"], []).append(p)
    groups, exact_pairs = [], set()
    for ps in by_hash.values():
        if len(ps) > 1:
            ids = sorted(q["id"] for q in ps)
            groups.append(ids)
            exact_pairs.update(frozenset((a, b)) for a in ids for b in ids if a != b)
            for q in ps:
                q["duplicates"]["exact_of"] = ids[0] if q["id"] != ids[0] else None
                q["duplicates"]["same_as"] = [i for i in ids if i != q["id"]]
    sets = {p["id"]: {h for _, h, sz in p["_file_hashes"] if sz >= SIMILAR_MIN_BYTES} for p in projects}
    for i, a in enumerate(projects):
        for b in projects[i + 1:]:
            A, B = sets[a["id"]], sets[b["id"]]
            if frozenset((a["id"], b["id"])) in exact_pairs or not A or not B or not (A & B):
                continue
            pct = round(100 * len(A & B) / len(A | B))
            if pct >= SIMILAR_PCT:
                a["duplicates"]["similar"].append({"id": b["id"], "pct": pct})
                b["duplicates"]["similar"].append({"id": a["id"], "pct": pct})
    for p in projects:
        p["duplicates"]["similar"].sort(key=lambda x: (-x["pct"], x["id"]))
    return sorted(groups)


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
    L += ["", "Why this class: " + "; ".join(p["class_reasons"]) + ".", ""]
    dup = p["duplicates"]
    if dup["same_as"] or dup["similar"]:
        L += ["## Duplicates", ""]
        if dup["exact_of"]:
            L += [f"- **Exact copy of `{dup['exact_of']}`** (same files, same contents). Plan and optimize that one; carry the change over rather than repeating the work."]
        elif dup["same_as"]:
            L += ["- Has exact copies: " + ", ".join(f"`{i}`" for i in dup["same_as"]) + ". This is the one to work on."]
        L += [f"- Similar to `{x['id']}`: {x['pct']}% of non-trivial files are identical. Check whether the shared code should be optimized once." for x in dup["similar"]]
        L += [""]
    L += ["## How to prove changes", ""]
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
    L += [""]
    if p["class"] == "has-tests":
        L += profile_section(p)
    L += ["## Static priorities (unmeasured)", "",
          "Ranked by decision points, not by runtime. Complexity is not cost: a complex function can be cold. "
          + ("Prefer the measured priorities above." if p.get("profile") and p["profile"]["verdict"] in ("PROFILED", "PROFILED_WITH_FAILURES")
             else "Profile through the project's tests before choosing what to change."), ""]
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
          "3. " + ("Take the measured hotspots, one at a time." if p.get("profile") and p["profile"]["verdict"] == "PROFILED"
                   else "Profile through the tests (`isomin_profile.py`), then take the files that cost time, one at a time."),
          "4. Report each change with its verdict; revert anything that is not a clean PASS.", "",
          "## Limits", "",
          "Static analysis" + (" plus a supplied test-suite profile" if p.get("profile") else " only: no profile") + ". The survey installed nothing and ran nothing. "
          "Gains are unknown until measured."]
    return "\n".join(L) + "\n"


def dup_cell(p: dict) -> str:
    d = p["duplicates"]
    if d["exact_of"]:
        return f"copy of {d['exact_of']}"
    bits = (["has copies"] if d["same_as"] else []) + [f"~{x['id']} {x['pct']}%" for x in d["similar"][:2]]
    return ", ".join(bits) or "-"


def render_index(name: str, projects: list[dict], skipped: dict, truncated: bool, groups: list[list[str]]) -> str:
    L = [f"# Isomin survey: {name}", "",
         "Static survey, generated from templates. Nothing was executed or edited, and a rerun on the same tree gives the same files.", "",
         "## Projects", ""]
    L += table(["Project", "Readiness", "Source files", "Code lines", "Tests", "Risk flags", "Mode", "Duplicates", "Profile", "Plan"],
               [[f"`{p['name']}`", p["class"], p["files"]["source"], p["totals"]["code_lines"], p["test_functions"],
                 ", ".join(sorted(p["risks"]["side_effects"]) + (["secrets"] if p["risks"]["secrets_flagged"] else [])) or "-",
                 p["mode"]["mode"], dup_cell(p), profile_cell(p), f"[{p['id']}](projects/{p['id']}.md)"] for p in projects])
    if groups:
        L += ["", "## Exact duplicates", "", "Each group has identical files and contents; work on the first, carry changes to the rest.", ""]
        L += [f"- {', '.join(f'`{i}`' for i in g)}" for g in groups]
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
    ap.add_argument("--profiles", help="directory of isomin_profile.py results named <project id>.json")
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
    groups = find_duplicates(projects)
    profs = load_profiles(Path(a.profiles).resolve() if a.profiles else None)
    for p in projects:
        del p["_file_hashes"]
        p["profile"] = profs.get(p["id"]) if p["class"] == "has-tests" else None
    (out / "projects").mkdir(parents=True, exist_ok=True)
    for p in projects:
        (out / "projects" / f"{p['id']}.md").write_text(render_project(p), encoding="utf-8")
    (out / "index.md").write_text(render_index(root.name, projects, skipped, truncated, groups), encoding="utf-8")
    survey = {"schema": SCHEMA, "root": root.name,
              "settings": {"exclude": sorted(a.exclude), "max_files": a.max_files, "max_file_kb": a.max_file_kb},
              "skipped": {k: sorted(v) for k, v in sorted(skipped.items())}, "truncated": truncated, "duplicate_groups": groups, "projects": projects}
    (out / "survey.json").write_text(json.dumps(survey, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    written = {f"{p['id']}.md" for p in projects}
    stale = sorted(f.name for f in (out / "projects").glob("*.md") if f.name not in written)
    counts: dict[str, int] = {}
    for p in projects:
        counts[p["class"]] = counts.get(p["class"], 0) + 1
    print(json.dumps({"tool": "isomin/survey", "schema": SCHEMA, "projects": len(projects), "classes": counts,
                      "duplicate_groups": len(groups), "profiles_used": sum(bool(p["profile"]) for p in projects), "files_analyzed": len(pyfiles), "skipped": {k: len(v) for k, v in sorted(skipped.items())},
                      "truncated": truncated, "out": str(out), "stale_plan_files": stale}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
