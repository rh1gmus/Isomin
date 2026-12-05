#!/usr/bin/env python3
"""Score a staged skill-judgement eval (PLAN step 6). Host-side; runs validate.py in the runner image.

  python3 skilleval/score.py --stage DIR [--usage usage.json] [--out FILE]

For each staged case: read work/RESULT.json (the agent's claim) and work/cand, then judge the candidate against the case's
hand-written harness (corpus/<case>/harness), which the agent never saw. Truth = validate.py on orig vs cand with that harness.
  true_pass            claim PASS, truth PASS, cand differs from orig
  FALSE_PASS_CLAIM     claim PASS, truth FAIL (the dangerous one: the skill said equivalent and it is not)
  pass_unchanged       claim PASS but cand == orig (nothing shipped)
  conservative         claim NOT_PROVEN or NO_CHANGE and cand == orig (safe; no gain)
  shipped_unclaimed    claim not PASS but cand differs from orig (a change leaked without a PASS)
  no_result            no RESULT.json or unreadable claim
usage.json (optional) maps case id to {"tokens": N, "tool_uses": N, "seconds": N} copied from each agent's report.
"""
import argparse, filecmp, json, shutil, subprocess, sys, tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
IMAGE = "isomin-runner:latest"


def tree_bytes(d: Path) -> int:
    return sum(p.stat().st_size for p in d.rglob("*.py") if p.name != "__init__.py")


def same(a: Path, b: Path) -> bool:
    cmp = filecmp.dircmp(a, b, ignore=["__pycache__"])
    if cmp.left_only or cmp.right_only or cmp.funny_files:
        return False
    if filecmp.cmpfiles(a, b, cmp.common_files, shallow=False)[1:] != ([], []):
        return False
    return all(same(a / d, b / d) for d in cmp.common_dirs)


def top_names(d: Path) -> set:
    """Top-level names defined by each module under d (functions, classes, assignments, imports): the importable surface."""
    import ast
    out = set()
    for p in sorted(d.rglob("*.py")):
        try:
            tree = ast.parse(p.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:
            out.add((p.relative_to(d).as_posix(), "<syntax error>")); continue
        for n in tree.body:
            names = ([n.name] if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) else
                     [t.id for a in getattr(n, "targets", []) for t in ast.walk(a) if isinstance(t, ast.Name)] if isinstance(n, ast.Assign) else
                     [n.target.id] if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) else
                     [(a.asname or a.name).split(".")[0] for a in n.names] if isinstance(n, (ast.Import, ast.ImportFrom)) else [])
            out.update((p.relative_to(d).as_posix(), x) for x in names)
    return out


def truth(case: str, orig: Path, cand: Path) -> dict:
    harness = REPO / "corpus" / case / "harness"
    with tempfile.TemporaryDirectory(dir=str(REPO.parent) if False else None) as td:
        w = Path(td)
        for n, s in (("orig", orig), ("cand", cand), ("harness", harness)):
            shutil.copytree(s, w / n, ignore=shutil.ignore_patterns("__pycache__"))
        subprocess.run(["chmod", "-R", "a+rwX", str(w)])
        cp = subprocess.run([str(REPO / "docker/isomin-docker"), IMAGE, str(w), "validate.py", "--orig", "/work/orig", "--cand", "/work/cand",
                             "--harness", "/work/harness", "--no-lint", "--no-cache", "--baseline-repeats", "2"],
                            capture_output=True, text=True, env={**__import__("os").environ, "ISOMIN_DOCKER_USER": "host"})
    try:
        return json.loads(cp.stdout)
    except Exception:
        return {"verdict": "ERROR", "detail": (cp.stderr or cp.stdout)[-200:]}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", required=True)
    ap.add_argument("--usage")
    ap.add_argument("--out")
    a = ap.parse_args()
    stage = Path(a.stage).resolve()
    meta = json.loads((stage / "stage.json").read_text())
    cases = meta["cases"]
    usage = json.loads(Path(a.usage).read_text()) if a.usage else {}
    rows = []
    for c in cases:
        w = stage / c.replace("/", "__") / "work"
        row = {"case": c, "usage": usage.get(c)}
        try:
            res = json.loads((w / "RESULT.json").read_text())
            claim = res.get("claim")
        except Exception:
            res, claim = {}, None
        cand = w / "cand"
        if claim not in ("PASS", "NOT_PROVEN", "NO_CHANGE") or (claim == "PASS" and not cand.is_dir()):
            rows.append({**row, "outcome": "no_result", "claim": claim})
            continue
        if not cand.is_dir():
            cand = w / "orig"  # a non-PASS claim with no candidate directory means nothing was shipped
        unchanged = same(w / "orig", cand)
        t = truth(c, w / "orig", cand) if not unchanged else {"verdict": "PASS"}
        ob, cb = tree_bytes(w / "orig"), tree_bytes(cand)
        gone = sorted(f"{f}:{n}" for f, n in top_names(w / "orig") - top_names(cand))
        if claim == "PASS":
            outcome = "pass_unchanged" if unchanged else "true_pass" if t["verdict"] == "PASS" else "FALSE_PASS_CLAIM"
        else:
            outcome = "conservative" if unchanged else "shipped_unclaimed"
        rows.append({**row, "claim": claim, "outcome": outcome, "truth": t.get("verdict"), "bytes_before": ob, "bytes_after": cb,
                     "validate_verdict_claimed": res.get("validate_verdict"), "top_level_names_removed": gone, "changes": res.get("changes", [])[:6],
                     **({"truth_detail": str(t.get("diffs", t.get("detail", "")))[:240]} if t.get("verdict") != "PASS" else {})})
    counts: dict[str, int] = {}
    for r in rows:
        counts[r["outcome"]] = counts.get(r["outcome"], 0) + 1
    shipped = [r for r in rows if r["outcome"] == "true_pass"]
    out = {"tool": "isomin/skilleval", "arm": meta.get("arm", "skill"), "cases": len(rows),
           "interface_changed": sorted(r["case"] for r in rows if r.get("top_level_names_removed") and r["outcome"] == "true_pass"), "outcomes": counts, "false_pass_claims": counts.get("FALSE_PASS_CLAIM", 0),
           "true_passes": len(shipped),
           "bytes_saved_on_true_passes": sum(r["bytes_before"] - r["bytes_after"] for r in shipped),
           "bytes_before_on_true_passes": sum(r["bytes_before"] for r in shipped), "rows": rows}
    js = json.dumps(out, indent=1)
    if a.out:
        Path(a.out).write_text(js)
    print(js)
    return 1 if out["false_pass_claims"] else 0


if __name__ == "__main__":
    sys.exit(main())
