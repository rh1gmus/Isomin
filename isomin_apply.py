#!/usr/bin/env python3
"""Isomin apply (Python targets): mechanical fixes on a BRANCH of the target repo, each proven by validate.py.

Host-side orchestrator (stdlib; needs git, docker and a runner image with ruff and the project's dependencies).
The fixing and validating run inside the no-network runner image through docker/isomin-docker.

  isomin_apply.py --repo REPO --project REL --image IMAGE --out DIR
                  [--src REL] [--tests REL] [--base REF] [--groups a,b] [--validate-args "..."]

What it does:
  1. Creates a git worktree on a new branch isomin/<base commit> from --base (default HEAD). Your checked-out
     branch and working tree are never touched; uncommitted changes are not included (it warns).
  2. Proves the project's tests pass on the untouched code (orig vs an identical candidate, no failing tests; override
     with --allow-failing-baseline). If not: stops, removes the branch and worktree it just made, edits nothing.
  3. Runs autofix.py one rule group at a time. A group that validates PASS becomes one commit; anything else is
     reverted (autofix retries it file by file) and committed as nothing.
  4. Writes DIR/apply.json and DIR/APPLY.md. It never pushes and never deletes your branches.

--project is relative to the repo root (default "."). The tree under test is --src (default <project>/src), the harness
is --tests (default <project>/tests). Only this layout is supported: the tests must live outside --src (flat layouts
need a restructure first). DIR must be outside the repo and empty or new.
Default groups are the ones autofix treats as unable to change behavior; opt-in groups only run when named.
Exit 0 when the run completed (even with no commits), 1 if the original's tests do not pass, a group errored or the
final check failed, 2 on a precondition failure.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from autofix import GROUPS  # noqa: E402


class Fail(Exception):
    pass


def run(cmd: list[str], cwd: Path | None = None, check: bool = True) -> subprocess.CompletedProcess:
    cp = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if check and cp.returncode:
        raise Fail(f"{' '.join(cmd[:5])}: {(cp.stderr or cp.stdout).strip()[-300:]}")
    return cp


def git(top: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    return run(["git", "-C", str(top), *args], check=check)


def container(ws: Path, image: str, script: str, *args: str) -> tuple[int, dict]:
    env = dict(os.environ, ISOMIN_DOCKER_USER="host")
    cp = subprocess.run([str(HERE / "docker" / "isomin-docker"), image, str(ws), script, *args],
                        env=env, capture_output=True, text=True)
    try:
        return cp.returncode, json.loads(cp.stdout)
    except ValueError:
        return cp.returncode, {"verdict": "ERROR", "detail": (cp.stderr or cp.stdout).strip()[-400:]}


def is_tree(top: Path, base: str, rel: str) -> bool:
    return rel in (".", "") or git(top, "cat-file", "-t", f"{base}:{rel}", check=False).stdout.strip() == "tree"


def commit_message(group: str, files: list[str], row: dict, tests: str, run_id: str) -> str:
    rules, _, risk, note, *_ = GROUPS[group]
    n = len(files)
    return (f"isomin: {group} ({n} file{'s' if n != 1 else ''}, validated PASS)\n\n"
            f"Rules: {rules}\nWhat: {note}\nRisk: {risk}\n"
            f"Isomin-Validate: PASS (orig vs candidate, harness {tests})\n"
            f"Bytes-Saved: {row.get('bytes_saved', 0)}\nIsomin-Run: {run_id}\n")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", required=True)
    ap.add_argument("--project", default=".")
    ap.add_argument("--image", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--src")
    ap.add_argument("--tests")
    ap.add_argument("--base", default="HEAD")
    ap.add_argument("--groups")
    ap.add_argument("--allow-failing-baseline", action="store_true",
                    help="proceed even if some tests fail on the untouched code (they are then compared as-is; recorded in the report)")
    ap.add_argument("--validate-args", default="", help="extra validate.py arguments, e.g. \"--freeze-time '2026-01-01 00:00:00'\"")
    a = ap.parse_args()

    def refuse(msg: str) -> int:
        print(json.dumps({"verdict": "REFUSED", "detail": msg}))
        return 2

    try:
        top = Path(run(["git", "-C", a.repo, "rev-parse", "--show-toplevel"]).stdout.strip())
    except Fail:
        return refuse(f"not a git repository: {a.repo}")
    if (top / ".git").stat().st_uid != os.getuid():
        return refuse("the repository is owned by another user; run as its owner (this tool never changes ownership or safe.directory)")
    out = Path(a.out).resolve()
    if out == top or top in out.parents:
        return refuse("--out must be outside the repository")
    if out.exists() and any(out.iterdir()):
        return refuse("--out must be empty or new")
    try:
        base = git(top, "rev-parse", "--verify", f"{a.base}^{{commit}}").stdout.strip()
    except Fail:
        return refuse(f"unknown --base {a.base}")
    project = a.project.strip("/") or "."
    src = (a.src or (f"{project}/src" if project != "." else "src")).strip("/")
    tests = (a.tests or next((f"{project}/{d}" if project != "." else d for d in ("tests", "test")
                              if is_tree(top, base, f"{project}/{d}" if project != "." else d)), "")).strip("/")
    for label, rel in (("project", project), ("src", src), ("tests", tests)):
        if not rel or not is_tree(top, base, rel):
            return refuse(f"{label} directory not found at {base[:7]}: {rel or '(none)'} (set --{label})")
    if tests == src or tests.startswith(src + "/") or src.startswith(tests + "/"):
        return refuse("the tests must live outside --src (flat layouts are not supported yet)")
    if run(["docker", "image", "inspect", a.image], check=False).returncode:
        return refuse(f"runner image not found: {a.image} (docker/isomin-build ...)")
    names = [g for g in (a.groups.split(",") if a.groups else [k for k, v in GROUPS.items() if v[1]]) if g]
    unknown = [g for g in names if g not in GROUPS]
    if unknown:
        return refuse(f"unknown group(s) {unknown}; known: {list(GROUPS)}")

    n = 1
    branch = f"isomin/{base[:7]}"
    while git(top, "show-ref", "--verify", "--quiet", f"refs/heads/{branch}", check=False).returncode == 0:
        n += 1
        branch = f"isomin/{base[:7]}-{n}"
    run_id = branch.split("/", 1)[1]
    dirty = len([l for l in git(top, "status", "--porcelain").stdout.splitlines() if l.strip()])
    ws = out
    ws.mkdir(parents=True, exist_ok=True)
    orig_repo, cand_repo = ws / "orig-repo", ws / "cand-repo"
    orig_repo.mkdir()
    arch = subprocess.run(["git", "-C", str(top), "archive", base] + ([] if project == "." else ["--", project]),
                          capture_output=True)
    if arch.returncode:
        return refuse("git archive failed: " + arch.stderr.decode()[-200:])
    subprocess.run(["tar", "-x", "-C", str(orig_repo)], input=arch.stdout, check=True)
    git(top, "worktree", "add", "-q", "-b", branch, str(cand_repo), base)

    def discard() -> None:  # only ever removes the branch and worktree this run just created
        git(top, "worktree", "remove", "--force", str(cand_repo), check=False)
        git(top, "branch", "-D", branch, check=False)

    c = lambda rel: f"/work/{rel}"  # noqa: E731
    pj = "" if project == "." else f"/{project}"
    vargs = ["--project-root", f"/work/orig-repo{pj}"] + shlex.split(a.validate_args)
    orig_src, cand_src, harness = c(f"orig-repo/{src}"), c(f"cand-repo/{src}"), c(f"orig-repo/{tests}")
    rc, base_v = container(ws, a.image, "validate.py", "--orig", orig_src, "--cand", cand_src, "--harness", harness, *vargs)
    report: dict = {"tool": "isomin/apply", "branch": branch, "base": base, "project": project, "src": src, "tests": tests,
                    "validate_args": a.validate_args, "uncommitted_changes_not_included": dirty, "baseline": {"verdict": base_v.get("verdict"), "reasons": base_v.get("reasons", [])[:3]},
                    "groups": [], "commits": []}
    outcomes = (base_v.get("baseline") or {}).get("outcomes", {})
    failing = sum(v for k, v in outcomes.items() if k in ("failed", "error"))
    report["baseline"]["failing_tests"] = failing
    if base_v.get("verdict") != "PASS" or (failing and not a.allow_failing_baseline):
        discard()
        why = f"{failing} test(s) fail on the untouched code" if base_v.get("verdict") == "PASS" else "the tests do not pass (or are unstable) on the untouched code"
        report.update(verdict="NO_EDITS", detail=why + ", so no change could be proven against a clean baseline; branch removed"
                      + ("" if base_v.get("verdict") != "PASS" else " (--allow-failing-baseline overrides)"))
        (ws / "apply.json").write_text(json.dumps(report, indent=1))
        print(json.dumps(report))
        return 1

    status, failed = "done", False
    for g in names:
        rc, j = container(ws, a.image, "autofix.py", "--orig", orig_src, "--cand", cand_src, "--harness", harness,
                          "--groups", g, "--validate-args=" + shlex.join(vargs))
        row = (j.get("groups") or [{}])[0]
        entry = {"group": g, "status": row.get("status", "error"), "validate": row.get("validate"), "detail": j.get("detail") or row.get("detail")}
        changed = [l[3:] for l in git(cand_repo, "status", "--porcelain", "--", src).stdout.splitlines() if l.strip()]
        if rc != 0:  # autofix: 1 = final candidate did not validate, 2 = tool error
            entry["status"] = "error"
            git(cand_repo, "checkout", "--", ".", check=False)
            failed = True
        elif changed:
            git(cand_repo, "add", "--", *changed)
            cp = git(cand_repo, "commit", "-q", "-m", commit_message(g, changed, j, tests, run_id), check=False)
            if cp.returncode:
                entry.update(status="commit_failed", detail=(cp.stderr or cp.stdout).strip()[-200:])
                git(cand_repo, "reset", "-q", "--hard", check=False)
                failed = True
            else:
                sha = git(cand_repo, "rev-parse", "--short", "HEAD").stdout.strip()
                entry.update(files=changed, commit=sha, bytes_saved=j.get("bytes_saved"))
                report["commits"].append({"commit": sha, "group": g, "files": len(changed)})
        for k in ("files_reverted", "files_kept"):
            if row.get(k):
                entry[k] = row[k]
        report["groups"].append(entry)
        if failed:
            status = "stopped"
            break

    rc, fin = container(ws, a.image, "validate.py", "--orig", orig_src, "--cand", cand_src, "--harness", harness, *vargs)
    final_ok = fin.get("verdict") == "PASS"
    stat = git(top, "diff", "--shortstat", f"{base}..{branch}").stdout.strip() or "no changes"
    report.update(final=fin.get("verdict"), diffstat=stat, run=status, worktree=str(cand_repo),
                  verdict="PASS" if (final_ok and not failed) else "FAIL")
    (ws / "apply.json").write_text(json.dumps(report, indent=1) + "\n")
    L = [f"# Isomin apply: {branch}", "",
         f"Base `{base[:7]}`, project `{project}`, tree under test `{src}`, harness `{tests}`.",
         f"Final check (original vs the branch): **{fin.get('verdict')}**. Diff: {stat}.", ""]
    if a.validate_args:
        L += [f"Validation arguments: `{a.validate_args}`", ""]
        if "--deselect" in a.validate_args or "-k " in a.validate_args:
            L += ["Warning: tests were deselected, so the proof does not cover them. Name them in the review.", ""]
    if failing:
        L += [f"Warning: {failing} test(s) already fail on the untouched code (--allow-failing-baseline); they were compared as-is.", ""]
    if dirty:
        L += [f"Note: the repository had {dirty} uncommitted change(s); they are not part of this branch.", ""]
    L += ["| Group | Result | Commit |", "|---|---|---|"]
    L += [f"| {e['group']} | {e['status']} | {e.get('commit', '-')} |" for e in report["groups"]]
    L += ["", "Nothing was pushed and your checked-out branch was not touched.", "",
          f"Review: `git log {base[:7]}..{branch}` and `git diff {base[:7]}..{branch}`.",
          f"Discard: `git worktree remove {cand_repo}` then `git branch -D {branch}`."]
    (ws / "APPLY.md").write_text("\n".join(L) + "\n")
    print(json.dumps({k: report[k] for k in ("tool", "branch", "base", "verdict", "run", "final", "diffstat", "commits", "worktree")}))
    return 0 if report["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
