#!/usr/bin/env python3
"""Host-side self-test for isomin_apply.py (it needs git and docker, which the in-container selftest does not have).

  python3 selftest/host_selftest.py [RUNNER_IMAGE]      # default: isomin-runner

Builds throwaway git repos, runs the tool against them and checks what matters: edits only on a new branch, one
commit per proven group, a group the tests catch is reverted, the user's checkout is untouched, nothing is pushed,
and a project whose tests fail on the original gets no branch at all.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IMAGE = sys.argv[1] if len(sys.argv) > 1 else "isomin-runner"
fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        fails.append(name)


def sh(*cmd, cwd=None):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)


def write(root, rel, text):
    f = Path(root, rel)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text)


def make_repo(tmp, name, failing=False):
    r = Path(tmp, name)
    r.mkdir()
    sh("git", "init", "-q", "-b", "main", cwd=r)
    sh("git", "config", "user.name", "Test", cwd=r)
    sh("git", "config", "user.email", "test@example.com", cwd=r)
    write(r, "README.md", "readme\n")
    write(r, "src/pkg/__init__.py", "REGISTRY = []\n")
    write(r, "src/pkg/m.py", "class A(object):\n    def f(self, x):\n        return list(sorted(x))\n\n\ndef g(a):   \n    return a + 1\n")
    write(r, "src/pkg/reg.py", "from . import REGISTRY\nREGISTRY.append('reg')\n")
    write(r, "src/pkg/use.py", "from . import reg\n\n\ndef use():\n    return 1\n")
    write(r, "tests/test_m.py", "import pkg\nimport pkg.use\nfrom pkg.m import A, g\n\n\ndef test_f():\n    assert A().f([3, 1, 2]) == [1, 2, 3]\n\n\n"
          "def test_g():\n    assert g(1) == %d\n\n\ndef test_registry():\n    assert 'reg' in pkg.REGISTRY\n" % (3 if failing else 2))
    sh("git", "add", "-A", cwd=r)
    sh("git", "commit", "-q", "-m", "init", cwd=r)
    return r


def apply(repo, out, *extra):
    cp = sh(sys.executable, str(ROOT / "isomin_apply.py"), "--repo", str(repo), "--image", IMAGE, "--out", str(out), *extra)
    try:
        return cp.returncode, json.loads(cp.stdout)
    except ValueError:
        return cp.returncode, {"error": (cp.stdout + cp.stderr)[-300:]}


def state(repo):
    return (sh("git", "rev-parse", "HEAD", cwd=repo).stdout, sh("git", "branch", "--show-current", cwd=repo).stdout,
            sh("git", "status", "--porcelain", cwd=repo).stdout,
            {p.name: p.read_bytes() for p in Path(repo).rglob("*") if p.is_file() and ".git" not in p.parts})


tmp = Path(tempfile.mkdtemp(prefix="iso_host_"))
try:
    remote = Path(tmp, "remote.git")
    sh("git", "init", "-q", "--bare", str(remote))
    repo = make_repo(tmp, "proj")
    sh("git", "remote", "add", "origin", str(remote), cwd=repo)
    sh("git", "push", "-q", "origin", "main", cwd=repo)
    base = sh("git", "rev-parse", "HEAD", cwd=repo).stdout.strip()
    write(repo, "README.md", "readme, edited but not committed\n")
    write(repo, "scratch.txt", "untracked\n")
    before, remote_before = state(repo), sh("git", "ls-remote", str(remote)).stdout

    rc, r = apply(repo, tmp / "out1")
    branch = r.get("branch", "")
    subjects = sh("git", "log", "--reverse", "--format=%s", f"{base}..{branch}", cwd=repo).stdout.splitlines()
    check("apply: runs to a PASS verdict on a new isomin/ branch", rc == 0 and r.get("verdict") == "PASS" and branch.startswith("isomin/"), r)
    check("apply: one commit per proven group (whitespace, pyupgrade-safe, comprehensions; pie changed nothing)",
          [s.split(" (")[0] for s in subjects] == ["isomin: whitespace", "isomin: pyupgrade-safe", "isomin: comprehensions"], subjects)
    body = sh("git", "log", "-1", "--format=%B", branch, cwd=repo).stdout
    check("apply: commits carry the validation verdict and run id", "Isomin-Validate: PASS" in body and "Isomin-Run:" in body, body)
    changed = sh("git", "diff", "--name-only", f"{base}..{branch}", cwd=repo).stdout.split()
    check("apply: only files under the tree under test change (tests, README untouched)", changed == ["src/pkg/m.py"], changed)
    m = sh("git", "show", f"{branch}:src/pkg/m.py", cwd=repo).stdout
    check("apply: the fixes are really in the branch", "(object)" not in m and "list(sorted" not in m and "   \n" not in m, m)
    check("apply: your checked-out branch, HEAD and working tree (even uncommitted edits) are untouched", state(repo) == before)
    check("apply: nothing is pushed", sh("git", "ls-remote", str(remote)).stdout == remote_before)
    check("apply: writes apply.json and APPLY.md", (tmp / "out1/apply.json").exists() and "Discard:" in (tmp / "out1/APPLY.md").read_text())
    foreign = sh("find", str(tmp / "out1"), "!", "-user", str(os.getuid())).stdout.split()
    check("apply: every file the container wrote belongs to you, not root", not foreign, foreign[:3])

    rc, r2 = apply(repo, tmp / "out2", "--groups", "unused-imports")
    g = (r2.get("commits"), [x["status"] for x in json.loads((tmp / "out2/apply.json").read_text())["groups"]]) if (tmp / "out2/apply.json").exists() else None
    uf = sh("git", "show", f"{r2.get('branch')}:src/pkg/use.py", cwd=repo).stdout
    check("apply: a group the tests catch (unused import with an import-time side effect) is reverted, no commit",
          r2.get("verdict") == "PASS" and r2.get("commits") == [] and "from . import reg" in uf and g and g[1][0] in ("reverted", "partial"), (r2, g))
    check("apply: a second run gets its own branch name", r2.get("branch") == branch + "-2", r2.get("branch"))

    rc, r3 = apply(repo, tmp / "out3", "--src", "src/pkg", "--tests", "src/pkg")
    check("apply: refuses tests inside the tree under test", rc == 2 and r3.get("verdict") == "REFUSED", r3)
    rc, r4 = apply(repo, repo / "out_inside")
    check("apply: refuses an output directory inside the repo", rc == 2 and not (repo / "out_inside").exists(), r4)

    bad = make_repo(tmp, "badproj", failing=True)
    rc, r5 = apply(bad, tmp / "out5")
    branches = sh("git", "branch", "--list", "isomin/*", cwd=bad).stdout.strip()
    wts = sh("git", "worktree", "list", cwd=bad).stdout.strip().splitlines()
    check("apply: tests failing on the original -> no edits, no branch, no leftover worktree",
          rc == 1 and r5.get("verdict") == "NO_EDITS" and not branches and len(wts) == 1, (r5, branches, wts))
    rc, r6 = apply(bad, tmp / "out6", "--allow-failing-baseline")
    check("apply: --allow-failing-baseline proceeds and says so in the report", rc == 0 and r6.get("verdict") == "PASS"
          and "already fail" in (tmp / "out6/APPLY.md").read_text(), r6)
    rc, r7 = apply(repo, tmp / "out7", "--validate-args", "--pytest-args '--deselect tests/test_m.py::test_g'")
    md7 = (tmp / "out7/APPLY.md").read_text() if (tmp / "out7/APPLY.md").exists() else ""
    check("apply: deselected tests are named in the report with a warning (a smaller harness must be visible)",
          rc == 0 and "--deselect tests/test_m.py::test_g" in md7 and "tests were deselected" in md7, md7[:300])
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("\n%s" % ("ALL OK" if not fails else f"{len(fails)} FAILED: {fails}"))
sys.exit(1 if fails else 0)
