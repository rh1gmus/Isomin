#!/usr/bin/env python3
"""Isomin autofix: mechanical ruff fixes, one rule group at a time, each validated and reverted on failure.

Usage:
  autofix.py --orig DIR --cand DIR --harness DIR [--groups whitespace,pyupgrade-safe,...] [--validate-args="..."]
             [--target-version py312] [--max-files 20] [--patch FILE] [--out FILE] [--list-groups]

--orig is never touched. --cand is the working copy that gets fixed (created as a copy of --orig if missing).
For each group: snapshot cand, run `ruff check --isolated --select <rules> --fix --no-unsafe-fixes`, and if any file
changed run validate.py (orig vs cand, harness outside both). PASS keeps the group. Anything else restores the
snapshot, then retries the group file by file so one risky file does not cost the rest. Every group, file and
verdict is in the JSON. Exit 0 if the final cand validates PASS, 1 if not, 2 on a usage or tool error.

Default groups are the ones that cannot change behavior in normal code. Opt-in groups (unused-imports, simplify,
perf, comprehensions-unsafe, typing-modern) can: an unused import may run code at import time, `k in d.keys()` differs for non-dict
objects. A harness that does not exercise those would pass them, so they are off unless named. Fixes ruff marks unsafe are
never applied, except in `comprehensions-unsafe`, which is opt-in and validated like every group (in current ruff nearly all
C4 fixes are unsafe). Deliberately excluded: C417 (map -> comprehension changes laziness), C419 (any([..]) -> genexp changes
what is evaluated), SIM103/SIM108-style rewrites (change returned types), and every rule whose fix ruff marks unsafe only
because it may delete a comment (SIM102, SIM105, SIM110, SIM111). Every group has corpus evidence (corpus/rules/): run_corpus.py fails if one does not.
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent

# name: (ruff rules, default on, risk, note[, unsafe fixes allowed])
GROUPS = {
    "whitespace": ("W291,W293", True, "Low", "trailing whitespace (W391 needs ruff preview mode, so it is left out)"),
    "pyupgrade-safe": ("UP004,UP009,UP010,UP015,UP018,UP032,UP034", True, "Low",
                       "object base, utf-8 header, __future__, open mode, str('x'), .format -> f-string, extra parens"),
    "comprehensions": ("C413", True, "Low", "list(sorted(x)) -> sorted(x)"),
    "pie": ("PIE790,PIE794,PIE800,PIE810", True, "Low", "pass in a non-empty body, duplicate class field, spread, startswith tuple"),
    "returns": ("RET501,RET505,RET506,RET507,RET508", True, "Low",
                "return None -> return; drop else after return/raise/continue/break (same control flow, fewer lines)"),
    "fstring-clean": ("F541,RUF010", True, "Low", "f-string without placeholders -> plain string; f'{str(x)}' -> f'{x!s}'"),
    "pie-more": ("PIE804,PIE808", True, "Low", "f(**{'a': 1}) -> f(a=1), range(0, n) -> range(n)"),
    "else-if": ("PLR5501", True, "Low", "else: if ... -> elif"),
    "pyupgrade-aliases": ("UP011,UP019,UP020,UP024,UP025", True, "Low",
                          "lru_cache() -> lru_cache, typing.Text -> str, io.open -> open, IOError/EnvironmentError -> OSError, u'' prefix"),
    "typing-modern": ("UP006,UP007,UP045", False, "Med",
                      "List[int] -> list[int], Union[a, b] -> a | b, Optional[x] -> x | None (annotations differ at runtime: get_type_hints, pydantic, FastAPI)"),
    "unused-imports": ("F401", False, "Med", "unused imports (an import can run code)"),
    "simplify": ("SIM118,SIM300", False, "Med", "k in d.keys(), yoda conditions (custom __eq__ / .keys)"),
    "comprehensions-unsafe": ("C400,C401,C402,C403,C404,C405,C406,C408,C409,C410,C411,C414,C416,C418", False, "Med",
                              "list(genexp) -> comprehension, dict() -> {}: ruff marks these unsafe (scoping, evaluation), so only validate decides", True),
    "perf": ("PERF101,PERF102", False, "Med", "needless list(), items() when only keys or values are used"),
}


def py_files(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("*.py") if ".isomin_cache" not in p.parts and "__pycache__" not in p.parts)


def digest(root: Path) -> dict[str, str]:
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in py_files(root)}


def size(root: Path) -> tuple[int, int]:
    b = l = 0
    for p in py_files(root):
        t = p.read_bytes()
        b += len(t)
        l += t.count(b"\n")
    return b, l


def snapshot(root: Path, dest: Path) -> None:
    shutil.copytree(root, dest, ignore=shutil.ignore_patterns(".isomin_cache", "__pycache__"))


def restore(snap: Path, root: Path) -> None:
    for p in py_files(root):
        p.unlink()
    for p in py_files(snap):
        t = root / p.relative_to(snap)
        t.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, t)


def ruff_fix(rules: str, version: str, paths: list[Path], unsafe: bool = False) -> dict:
    cp = subprocess.run(["ruff", "check", "--isolated", "--select", rules, "--fix", "--unsafe-fixes" if unsafe else "--no-unsafe-fixes", "--target-version", version,
                         "--quiet", "--no-cache", *map(str, paths)], capture_output=True, text=True)
    return {"rc": cp.returncode, "stderr": cp.stderr[-300:]}


def validate(orig: Path, cand: Path, harness: Path, extra: list[str]) -> dict:
    cp = subprocess.run([sys.executable, str(HERE / "validate.py"), "--orig", str(orig), "--cand", str(cand), "--harness", str(harness), *extra],
                        capture_output=True, text=True)
    try:
        j = json.loads(cp.stdout)
        return {"verdict": j.get("verdict"), "reasons": j.get("reasons", [])[:3]}
    except Exception:
        return {"verdict": "ERROR", "reasons": [(cp.stderr or cp.stdout)[-300:]]}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--orig"); ap.add_argument("--cand"); ap.add_argument("--harness")
    ap.add_argument("--groups", help="comma list; default: every group that is on by default")
    ap.add_argument("--validate-args", default="", help="extra validate.py arguments; use the = form so a leading -- is not read as a flag: --validate-args=\"--no-lint --project-root /work/orig\"")
    ap.add_argument("--target-version", default=f"py{sys.version_info.major}{sys.version_info.minor}")
    ap.add_argument("--max-files", type=int, default=20, help="most files to retry one by one after a failed group")
    ap.add_argument("--patch"); ap.add_argument("--out")
    ap.add_argument("--list-groups", action="store_true")
    a = ap.parse_args()
    if a.list_groups:
        print(json.dumps({k: {"rules": v[0], "default": v[1], "risk": v[2], "note": v[3], "unsafe_fixes": bool(len(v) > 4 and v[4])} for k, v in GROUPS.items()}, indent=1))
        return 0
    if not (a.orig and a.cand and a.harness):
        ap.error("--orig, --cand and --harness are required")
    if shutil.which("ruff") is None:
        print(json.dumps({"verdict": "ERROR", "detail": "ruff not found (use the runner image)"}))
        return 2
    orig, cand, harness = Path(a.orig).resolve(), Path(a.cand).resolve(), Path(a.harness).resolve()
    if orig == cand:
        print(json.dumps({"verdict": "ERROR", "detail": "--cand must differ from --orig: autofix edits the candidate in place"}))
        return 2
    names = [g for g in (a.groups.split(",") if a.groups else [k for k, v in GROUPS.items() if v[1]]) if g]
    unknown = [g for g in names if g not in GROUPS]
    if unknown:
        print(json.dumps({"verdict": "ERROR", "detail": f"unknown group(s) {unknown}", "groups": list(GROUPS)}))
        return 2
    if not cand.exists():
        snapshot(orig, cand)
    vextra = shlex.split(a.validate_args)
    t0 = time.perf_counter()
    b0, l0 = size(cand)
    out: dict = {"tool": "isomin/autofix", "version": "0.1", "target_version": a.target_version, "groups": [],
                 "bytes_before": b0, "lines_before": l0}
    base = validate(orig, cand, harness, vextra)
    out["baseline"] = base
    if base["verdict"] != "PASS":
        out["verdict"] = "ERROR"; out["detail"] = "the starting candidate does not validate PASS; fix that before autofix"
        print(json.dumps(out, indent=1))
        return 2
    tmp = Path(tempfile.mkdtemp(prefix="iso_autofix_"))
    try:
        for name in names:
            rules, _, risk, _note, *rest = GROUPS[name]
            unsafe = bool(rest and rest[0])
            row = {"group": name, "rules": rules, "risk": risk}
            snap = tmp / f"snap_{name}"
            snapshot(cand, snap)
            before = digest(cand)
            r = ruff_fix(rules, a.target_version, [cand], unsafe)
            if r["rc"] not in (0, 1):
                restore(snap, cand)
                row.update(status="tool_error", detail=r["stderr"]); out["groups"].append(row); continue
            after = digest(cand)
            changed = sorted(f for f in after if after[f] != before.get(f))
            if not changed:
                row["status"] = "no_change"; out["groups"].append(row); continue
            row["files_changed"] = changed
            v = validate(orig, cand, harness, vextra)
            row["validate"] = v["verdict"]
            if v["verdict"] == "PASS":
                row["status"] = "applied"
            else:
                row["reasons"] = v["reasons"]
                restore(snap, cand)
                kept, dropped = [], []
                for f in changed[: a.max_files]:
                    sub = tmp / f"file_{name}"
                    shutil.rmtree(sub, ignore_errors=True)
                    snapshot(cand, sub)
                    ruff_fix(rules, a.target_version, [cand / f], unsafe)
                    if digest(cand).get(f) == before.get(f):
                        continue
                    vf = validate(orig, cand, harness, vextra)
                    if vf["verdict"] == "PASS":
                        kept.append(f)
                    else:
                        restore(sub, cand); dropped.append({"file": f, "verdict": vf["verdict"], "reasons": vf["reasons"]})
                row.update(status="partial" if kept else "reverted", files_kept=kept, files_reverted=dropped,
                           files_not_retried=changed[a.max_files:])
            out["groups"].append(row)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    final = validate(orig, cand, harness, vextra)
    b1, l1 = size(cand)
    out.update(final=final, bytes_after=b1, lines_after=l1, bytes_saved=b0 - b1, lines_saved=l0 - l1,
               applied=[g["group"] for g in out["groups"] if g["status"] in ("applied", "partial")],
               reverted=[g["group"] for g in out["groups"] if g["status"] in ("reverted", "partial")],
               verdict="PASS" if final["verdict"] == "PASS" else "FAIL", wall_s=round(time.perf_counter() - t0, 1))
    if a.patch:
        d = []
        for f in sorted(set(digest(orig)) | set(digest(cand))):
            x, y = orig / f, cand / f
            d += difflib.unified_diff(x.read_text().splitlines(True) if x.exists() else [], y.read_text().splitlines(True) if y.exists() else [],
                                      f"a/{f}", f"b/{f}")
        Path(a.patch).write_text("".join(d))
        out["patch"] = a.patch
    js = json.dumps(out, indent=1)
    if a.out:
        Path(a.out).write_text(js)
    print(js)
    return 0 if out["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
