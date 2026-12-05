#!/usr/bin/env python3
"""Self-test for validate.py, mutants.py, diffcheck.py and triage.py on a toy project with known answers.

Run from the Isomin dir (needs a runner image with pytest):
  docker/isomin-docker isomin-runner SELFTEST_DIR selftest/selftest.py
Inside the container the toy trees are at /work/{orig,good,bad,harness_weak,harness_strong,driver.py}.
`good` is an equivalent fast-path rewrite; `bad` drops one guard (accepts "00000"); `harness_weak` does not
notice, `harness_strong` does. Exit 0 if every expectation holds.
"""
import json
import os
import subprocess
import sys

# Deliberately fake AWS-style key, split so secret scanners do not flag the source.
FAKE_AWS_KEY = "AKIA" + "ABCDEFGHIJKLMNOP"

SC = "/isomin"
fails = []


def run(script, *args):
    cp = subprocess.run([sys.executable, f"{SC}/{script}", *args], capture_output=True, text=True, cwd="/work")
    try:
        return json.loads(cp.stdout)
    except Exception:
        fails.append(f"{script} {' '.join(args)[:60]}: no JSON ({cp.stderr[-200:]})")
        return {}


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        fails.append(name)


# diffcheck
d = run("diffcheck.py", "--orig", "/work/orig", "--cand", "/work/good", "--driver", "/work/driver.py")
check("diffcheck: equivalent candidate PASSes", d.get("verdict") == "PASS", d.get("verdict"))
d = run("diffcheck.py", "--orig", "/work/orig", "--cand", "/work/bad", "--driver", "/work/driver.py")
fd = d.get("first_difference", {})
check("diffcheck: broken candidate FAILs", d.get("verdict") == "FAIL", d.get("verdict"))
check("diffcheck: names the first differing observation", fd.get("observation_index") == 0 and "00000" in fd.get("orig", ""), fd)

# validate: the weak harness cannot see the bug, the strong one can (that gap is what mutants.py measures)
V = lambda cand, h, *x: run("validate.py", "--orig", "/work/orig", "--cand", f"/work/{cand}", "--harness", f"/work/{h}", "--no-lint", *x)
check("validate: good + weak PASS", V("good", "harness_weak").get("verdict") == "PASS")
check("validate: bad + weak PASS (the weakness)", V("bad", "harness_weak").get("verdict") == "PASS")
check("validate: bad + strong FAIL", V("bad", "harness_strong").get("verdict") == "FAIL")
b = V("good", "harness_strong", "--bench", "toy.times:minutes", "--bench-args", '["09:30"]', "--bench-runs", "3", "--bench-warmup", "1").get("bench", {})
check("validate: benchmark states a claim", b.get("claim") in ("faster", "no measurable change", "SLOWER"), b)

# mutants
M = lambda h: run("mutants.py", "--orig", "/work/orig", "--cand", "/work/good", "--harness", f"/work/{h}", "--max", "40",
                  "--validate-args", "--pytest-args '-x -q'", "--workdir", "/tmp/iso_mut")
weak, strong = M("harness_weak"), M("harness_strong")
check("mutants: finds mutation sites only in changed files", weak.get("changed_files") == ["toy/times.py"], weak.get("changed_files"))
check("mutants: weak harness scores low", (weak.get("score_pct") or 100) < 30, weak.get("score_pct"))
check("mutants: strong harness scores high", (strong.get("score_pct") or 0) >= 70, strong.get("score_pct"))
check("mutants: strong beats weak by a wide margin", (strong.get("score_pct") or 0) - (weak.get("score_pct") or 0) >= 40)
ops = {s["op"] for s in strong.get("survivors", [])}
check("mutants: strong survivors are only 'branch off'/constant mutants of the fast path", ops <= {"test", "const"}, ops)
check("mutants: weak survivors include a dropped guard clause", any(s["op"] == "drop-clause" for s in weak.get("survivors", [])))

prop = run("mutants.py", "--orig", "/work/orig", "--cand", "/work/good", "--harness", "/work/harness_strong", "--max", "40",
           "--property-tests", "/work/props/test_prop.py", "--validate-args", "--pytest-args '-x -q'", "--workdir", "/tmp/iso_mut3")
check("mutants: a property test (fast path is taken) kills the 'branch off' survivors",
      prop.get("survived") == 0 and (prop.get("score_pct") or 0) == 100.0, {k: prop.get(k) for k in ("killed", "survived", "score_pct")})

bad_args = run("mutants.py", "--orig", "/work/orig", "--cand", "/work/good", "--harness", "/work/harness_strong", "--max", "5",
               "--validate-args", "--pytest-args '-x -q -k nothing_matches or also_not_a_file'", "--workdir", "/tmp/iso_mut2")
check("mutants: refuses to score when the unmutated candidate does not PASS (control run)",
      bad_args.get("verdict") == "ERROR" and "killed" not in bad_args, bad_args)

flaky = run("mutants.py", "--orig", "/work/orig", "--cand", "/work/good", "--harness", "/work/harness_failing", "--max", "5",
            "--validate-args", "--pytest-args '-x -q'", "--workdir", "/tmp/iso_mut4")
check("mutants: refuses when the baseline harness has a failing test (-x would truncate it)",
      flaky.get("verdict") == "ERROR" and "failing test" in json.dumps(flaky), flaky)
vf = V("good", "harness_failing")
check("validate: warns when the original itself fails tests", any("fail on the ORIGINAL" in r for r in vf.get("reasons", [])), vf.get("reasons"))

# report generator: idempotent, computed placeholders, banner on a failed verdict
import pathlib, shutil, subprocess as _sp, tempfile
_rg = pathlib.Path(__file__).resolve().parent.parent / "templates" / "report"
_tmp = pathlib.Path(tempfile.mkdtemp(prefix="iso_rep_"))
shutil.copytree(_rg / "example", _tmp / "r")
_cfg = json.loads((_tmp / "r" / "report.json").read_text())
(_tmp / "r" / "evidence").mkdir()
(_tmp / "r" / "evidence" / "validate.json").write_text(json.dumps({"verdict": "FAIL", "reasons": ["1 behavior difference"],
    "baseline": {"tests": 7, "outcomes": {"passed": 7}, "observations": 11}, "candidate": {"tests": 7}, "behavior_diffs_total": 1, "behavior_diffs": []}))
_cfg["auto_evidence"] = {"validate": [{"label": "t", "file": "evidence/validate.json"}]}
_cfg["hero"]["number"] = "{behavior_diffs}"
(_tmp / "r" / "report.json").write_text(json.dumps(_cfg))
def _gen(o):
    return _sp.run([sys.executable, "-I", str(_rg / "make_report.py"), "--dir", str(_tmp / "r"), "--out", str(_tmp / o)], capture_output=True, text=True)
g1, g2 = _gen("o1"), _gen("o2")
h1, h2 = (_tmp / "o1" / "index.html"), (_tmp / "o2" / "index.html")
check("report: generator runs", g1.returncode == 0 and h1.exists(), g1.stderr[-300:])
check("report: output is byte-identical on re-run", h1.exists() and h2.exists() and h1.read_bytes() == h2.read_bytes())
check("report: a FAIL verdict puts the not-proven banner on the page", h1.exists() and "Not proven equivalent" in h1.read_text())
check("report: hero number is computed from the evidence", h1.exists() and 'class="num">1<' in h1.read_text())
shutil.rmtree(_tmp, ignore_errors=True)

# autofix: safe groups are applied and validated; the unsafe-by-nature group is reverted when the harness sees its effect
import shutil, os
AF = lambda *x: run("autofix.py", "--orig", "/work/af_orig", "--harness", "/work/af_harness", *x)
for d in ("/tmp/af1", "/tmp/af2", "/tmp/af3"):
    shutil.rmtree(d, ignore_errors=True)
a1 = AF("--cand", "/tmp/af1", "--validate-args=--no-lint")
check("autofix: default groups PASS", a1.get("verdict") == "PASS", a1.get("verdict"))
check("autofix: applies whitespace, pyupgrade-safe and comprehensions", {"whitespace", "pyupgrade-safe", "comprehensions"} <= set(a1.get("applied", [])), a1.get("applied"))
check("autofix: saves bytes", (a1.get("bytes_saved") or 0) > 0, a1.get("bytes_saved"))
src1 = open("/tmp/af1/aftoy/core.py").read()
check("autofix: leaves the unused import alone by default", "from aftoy import sidefx" in src1)
check("autofix: rewrote the format call and list(sorted()), left the generator", 'f"{a}-{b}"' in src1 and "return sorted(xs)" in src1 and "list(x * 2 for x in xs)" in src1, src1[:300])
a2 = AF("--cand", "/tmp/af2", "--groups", "unused-imports", "--validate-args=--no-lint")
g2 = (a2.get("groups") or [{}])[0]
check("autofix: unused-imports is reverted when the harness sees the import side effect", g2.get("status") == "reverted", g2)
check("autofix: the reverted candidate still PASSes and is unchanged", a2.get("verdict") == "PASS" and open("/tmp/af2/aftoy/core.py").read() == open("/work/af_orig/aftoy/core.py").read())
shutil.rmtree("/tmp/af4", ignore_errors=True)
a4 = AF("--cand", "/tmp/af4", "--groups", "comprehensions-unsafe", "--validate-args=--no-lint")
check("autofix: the opt-in unsafe group applies and is validated", (a4.get("groups") or [{}])[0].get("status") == "applied" and "[x * 2 for x in xs]" in open("/tmp/af4/aftoy/core.py").read(), (a4.get("groups") or [{}])[0])
a3 = run("autofix.py", "--orig", "/work/af_orig", "--cand", "/tmp/af3", "--harness", "/work/af_harness_weak", "--groups", "unused-imports", "--validate-args=--no-lint")
check("autofix: a weak harness lets the side-effect removal through (the documented risk)", (a3.get("groups") or [{}])[0].get("status") == "applied", (a3.get("groups") or [{}])[0])
same = subprocess.run([sys.executable, f"{SC}/autofix.py", "--orig", "/work/af_orig", "--cand", "/work/af_orig", "--harness", "/work/af_harness"], capture_output=True, text=True, cwd="/work")
check("autofix: refuses cand == orig", same.returncode == 2)

# scaffold_harness: a blind first-draft harness covers the common hazards, and says what it did not scaffold
SF = run("scaffold_harness.py", "--src", "/work/sf_src", "--out", "/tmp/sfh")
tot = SF.get("totals", {})
check("scaffold: scaffolds the 7 public pure functions", tot.get("functions") == 7, tot)
check("scaffold: skips network, nondeterministic, async, *args and classes with reasons",
      len(SF.get("needs_mock", [])) == 2 and len(SF.get("nondeterministic", [])) == 1 and len(SF.get("not_scaffolded", [])) == 3,
      (SF.get("needs_mock"), SF.get("nondeterministic"), SF.get("not_scaffolded")))
check("scaffold: private helper is left out", not any("_helper" in str(m) for m in SF.get("modules", [])))
import ast as _ast
check("scaffold: generated tests parse", all(_ast.parse(open(f).read()) for f in __import__("glob").glob("/tmp/sfh/test_scaffold_*.py")))
def sf_variant(name, edits):
    d = f"/tmp/sfv_{name}"
    shutil.rmtree(d, ignore_errors=True)
    shutil.copytree("/work/sf_src", d)
    f = f"{d}/sftoy/util.py"
    t = open(f).read()
    for a, b in edits:
        assert a in t, a
        t = t.replace(a, b)
    open(f, "w").write(t)
    return run("validate.py", "--orig", "/work/sf_src", "--cand", d, "--harness", "/tmp/sfh", "--no-lint")
check("scaffold: an identical copy PASSes the generated harness", sf_variant("same", []).get("verdict") == "PASS")
for nm, ed, why in (("mut", [("    xs.sort(reverse=True)\n    return xs[:n]", "    return sorted(xs, reverse=True)[:n]")], "input mutation"),
                    ("dflt", [("def shared(x, acc=[]):\n    acc.append(x)", "def shared(x, acc=None):\n    acc = [] if acc is None else acc\n    acc.append(x)")], "mutable default"),
                    ("ren", [("def add(a: int, b: int = 1):\n    return a + b", "def add(a: int, c: int = 1):\n    return a + c")], "renamed parameter"),
                    ("lazy", [("    for i in range(n):\n        if i % 2 == 0:\n            yield i", "    return [i for i in range(n) if i % 2 == 0]")], "generator -> list"),
                    ("zero", [("    return x / y", "    return x / y if y else 0.0")], "division by zero guard")):
    check(f"scaffold: blind harness catches {why}", sf_variant(nm, ed).get("verdict") == "FAIL")

# cassettes: record once against a LOOPBACK server, then replay offline; misses, secrets and the live switches
import http.server, json as _json, socketserver, threading
class _H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/items"):
            body, extra = b'{"items": [3, 1, 2]}', [("Set-Cookie", "sid=abc123; Path=/")]
        elif self.path.startswith("/leak"):
            body, extra = b'{"items": [], "k": "' + FAKE_AWS_KEY.encode() + b'"}', []
        else:
            self.send_response(404); self.send_header("Content-Length", "0"); self.end_headers(); return
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(body)))
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers(); self.wfile.write(body)
    def log_message(self, *a):
        pass
class _S(socketserver.TCPServer):
    allow_reuse_address = True
def serve():
    srv = _S(("127.0.0.1", 18765), _H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv
def stop(srv):
    srv.shutdown(); srv.server_close()
RF = lambda *x: subprocess.run([sys.executable, f"{SC}/record_fixtures.py", *x], capture_output=True, text=True, cwd="/work")
shutil.rmtree("/tmp/api_h", ignore_errors=True); shutil.copytree("/work/api_harness", "/tmp/api_h")
noack = RF("--src", "/work/api_src", "--harness", "/tmp/api_h")
check("cassette: recording refuses without the explicit acknowledgement", noack.returncode == 2 and "REFUSED" in noack.stdout, noack.stdout[:120])
srv = serve()
rec = RF("--src", "/work/api_src", "--harness", "/tmp/api_h", "--i-understand-this-calls-live-systems")
recj = _json.loads(rec.stdout or "{}")
check("cassette: recording writes a cassette", recj.get("verdict") == "RECORDED" and recj.get("cassettes_written") == ["cassettes/items.json"], rec.stdout[-300:] + rec.stderr[-200:])
stop(srv)
ct = open("/tmp/api_h/cassettes/items.json").read() if os.path.exists("/tmp/api_h/cassettes/items.json") else ""
check("cassette: Set-Cookie is not stored and the token query value is redacted", "sid=abc123" not in ct and "set-cookie" not in ct.lower() and "token=REDACTED" in ct and "token=abc" not in ct)
def api_variant(name, edit):
    d = f"/tmp/apiv_{name}"
    shutil.rmtree(d, ignore_errors=True); shutil.copytree("/work/api_src", d)
    f = f"{d}/apitoy/client.py"; t = open(f).read()
    if edit:
        assert edit[0] in t; t = t.replace(*edit)
    open(f, "w").write(t)
    return run("validate.py", "--orig", "/work/api_src", "--cand", d, "--harness", "/tmp/api_h", "--no-lint")
check("cassette: replay works with the server DOWN (identical copy PASSes)", api_variant("same", None).get("verdict") == "PASS")
check("cassette: a candidate that changes the request FAILs (no recorded response)", api_variant("req", ('urlopen(url,', 'urlopen(url + "&extra=1",')).get("verdict") == "FAIL")
check("cassette: a candidate that changes how the response is used FAILs", api_variant("resp", ('["items"]', '["items"][::-1]')).get("verdict") == "FAIL")
miss = run("validate.py", "--orig", "/work/api_src", "--cand", "/work/api_src", "--harness", "/work/api_harness_missing", "--no-lint")
check("cassette: a missing cassette is not a PASS", miss.get("verdict") != "PASS", miss.get("verdict"))
os.environ["ISOMIN_ALLOW_LIVE"] = "1"; os.environ["ISOMIN_CASSETTE_MODE"] = "record"
envv = run("validate.py", "--orig", "/work/api_src", "--cand", "/work/api_src", "--harness", "/work/api_harness_env", "--no-lint")
check("cassette: validate strips the live/record switches from the harness environment", envv.get("verdict") == "PASS", envv)
del os.environ["ISOMIN_ALLOW_LIVE"]; del os.environ["ISOMIN_CASSETTE_MODE"]
# iso_common.clean_env() is what stops child processes from enabling live calls or cassette recording
sys.path.insert(0, SC)
from iso_common import clean_env  # noqa: E402
_live = ("ISOMIN_ALLOW_LIVE", "ISOMIN_CASSETTE_MODE", "ISOMIN_CASSETTE_ALLOW_SECRETS")
os.environ.update({k: "1" for k in _live}); os.environ["ISOMIN_KEEP_ME"] = "1"
_ce = clean_env(); _ce2 = clean_env(ISOMIN_KEEP_EXTRA="1")
for k in _live: del os.environ[k]
del os.environ["ISOMIN_KEEP_ME"]
check("clean_env strips ISOMIN_ALLOW_LIVE, ISOMIN_CASSETTE_MODE and ISOMIN_CASSETTE_ALLOW_SECRETS", not any(k in _ce for k in _live), [k for k in _live if k in _ce])
check("clean_env keeps unrelated variables and explicit extras", _ce.get("ISOMIN_KEEP_ME") == "1" and _ce2.get("ISOMIN_KEEP_EXTRA") == "1" and "PATH" in _ce)
srv = serve()
shutil.rmtree("/tmp/api_leak", ignore_errors=True); os.makedirs("/tmp/api_leak")
open("/tmp/api_leak/test_leak.py", "w").write('from apitoy.client import fetch_items\n\ndef test_leak(observe, cassette):\n    with cassette("leak"):\n        observe("x", fetch_items("http://127.0.0.1:18765/leak"))\n')
lk = RF("--src", "/work/api_src", "--harness", "/tmp/api_leak", "--i-understand-this-calls-live-systems")
check("cassette: traffic that matches a secret pattern is not written", not os.path.exists("/tmp/api_leak/cassettes/leak.json") and FAKE_AWS_KEY not in lk.stdout + lk.stderr, lk.stdout[-200:])
stop(srv)
# scaffold --fixtures: network functions get an input template, then replay tests once inputs exist
shutil.rmtree("/tmp/api_sh", ignore_errors=True)
f1 = run("scaffold_harness.py", "--src", "/work/api_src", "--out", "/tmp/api_sh", "--fixtures")
check("scaffold --fixtures: network functions need inputs, no test is generated yet", len(f1.get("needs_inputs", [])) == 2 and not __import__("glob").glob("/tmp/api_sh/test_scaffold_net_*.py"), f1.get("needs_inputs"))
open("/tmp/api_sh/fixture_inputs/apitoy_client__fetch_items.json", "w").write(_json.dumps({"function": "apitoy.client.fetch_items", "cases": [{"args": ["http://127.0.0.1:18765/items?page=2"]}]}))
f2 = run("scaffold_harness.py", "--src", "/work/api_src", "--out", "/tmp/api_sh", "--fixtures")
check("scaffold --fixtures: a filled template produces replay tests", len(f2.get("fixture_functions", [])) == 1 and __import__("glob").glob("/tmp/api_sh/test_scaffold_net_*.py"), f2.get("fixture_functions"))
srv = serve()
rec2 = _json.loads(RF("--src", "/work/api_src", "--harness", "/tmp/api_sh", "--i-understand-this-calls-live-systems").stdout or "{}")
stop(srv)
check("scaffold --fixtures: recording the scaffolded tests writes the cassettes", rec2.get("verdict") == "RECORDED" and any("fetch_items__0" in c for c in rec2.get("cassettes_written", [])), rec2)
def api_variant2(name, edit):
    d = f"/tmp/apiw_{name}"
    shutil.rmtree(d, ignore_errors=True); shutil.copytree("/work/api_src", d)
    f = f"{d}/apitoy/client.py"; t = open(f).read()
    if edit:
        t = t.replace(*edit)
    open(f, "w").write(t)
    return run("validate.py", "--orig", "/work/api_src", "--cand", d, "--harness", "/tmp/api_sh", "--no-lint")
check("scaffold --fixtures: identical copy PASSes offline", api_variant2("same", None).get("verdict") == "PASS")
check("scaffold --fixtures: a changed request FAILs", api_variant2("req", ('urlopen(url,', 'urlopen(url + "&x=1",')).get("verdict") == "FAIL")

# validate lint: both trees are linted under the SAME project config, wherever the candidate lives
shutil.rmtree("/tmp/lc", ignore_errors=True)
shutil.copytree("/work/af_orig", "/tmp/lc/orig/src"); shutil.copytree("/work/af_orig", "/tmp/lc/cand/src")
open("/tmp/lc/orig/pyproject.toml", "w").write('[tool.ruff.lint]\nignore = ["F401"]\n')
lv = run("validate.py", "--orig", "/tmp/lc/orig/src", "--cand", "/tmp/lc/cand/src", "--harness", "/work/af_harness")
check("validate: an identical copy outside the project does not show 'new' lint warnings (config applied to both)", lv.get("verdict") == "PASS" and not (lv.get("lint") or {}).get("new_by_rule"), lv.get("lint"))

# validate lint: both trees are linted under the SAME project config, wherever the candidate lives
shutil.rmtree("/tmp/lc", ignore_errors=True)
shutil.copytree("/work/af_orig", "/tmp/lc/orig/src"); shutil.copytree("/work/af_orig", "/tmp/lc/cand/src")
open("/tmp/lc/orig/pyproject.toml", "w").write('[tool.ruff.lint]\nignore = ["F401"]\n')
lv = run("validate.py", "--orig", "/tmp/lc/orig/src", "--cand", "/tmp/lc/cand/src", "--harness", "/work/af_harness")
check("validate: an identical copy outside the project does not show 'new' lint warnings (config applied to both)", lv.get("verdict") == "PASS" and not (lv.get("lint") or {}).get("new_by_rule"), lv.get("lint"))

# triage
t = run("triage.py", "/work/good", "--entry", "toy.times:minutes", "--entry-args", '["09:30"]', "--root", "/work/good")
check("triage: profile lists modules", "modules" in (t.get("profile") or {}), t.get("profile"))

# survey: crawl, classify, write plan documents; static only, deterministic, never writes into the target
import hashlib
T = pathlib.Path("/tmp/iso_survey_t")
shutil.rmtree(T, ignore_errors=True)
def put(rel, text=""):
    f = T / rel; f.parent.mkdir(parents=True, exist_ok=True); f.write_text(text)
put("app/pyproject.toml", '[project]\nname = "app"\ndependencies = ["requests>=2", "pyyaml"]\n')
put("app/src/app/core.py", "def f(x):\n    if x > 1:\n        return x\n    return 0\n")
put("app/tests/test_core.py", "def test_a():\n    assert True\n\ndef test_b():\n    assert True\n")
put("tools/requirements.txt", "# pins\nrich==13.0\n")
put("tools/pure.py", "def g(a, b):\n    return a + b if a else b\n")
put("svc/setup.py", "from setuptools import setup\n")
put("svc/client.py", 'import requests\nKEY = "' + FAKE_AWS_KEY + '"\ndef get(u):\n    return requests.get(u)\n')
put("legacy/pyproject.toml", "[project]\nname = 'legacy'\n")
put("legacy/old.py", 'print "py2 only"\n')
put("app_copy/pyproject.toml", '[project]\nname = "app"\ndependencies = ["requests>=2", "pyyaml"]\n')
put("app_copy/src/app/core.py", "def f(x):\n    if x > 1:\n        return x\n    return 0\n")
put("app_copy/tests/test_core.py", "def test_a():\n    assert True\n\ndef test_b():\n    assert True\n")
big = lambda n: "# " + "x" * 250 + "\ndef f%d():\n    return %d\n" % (n, n)
put("lib_a/requirements.txt", "rich\n"); put("lib_a/big1.py", big(1)); put("lib_a/big2.py", big(2))
put("lib_b/requirements.txt", "rich\n"); put("lib_b/big1.py", big(1)); put("lib_b/big2.py", big(2)); put("lib_b/big3.py", big(3))
put("tools/test_helper.py", "def helper():\n    return 1\n")
put("gitrepo/.git/HEAD", "ref: refs/heads/main\n")
put("gitrepo/tool.py", "def t():\n    return 2\n")
put("boom.py", "open('/tmp/iso_survey_marker', 'w').write('ran')\ndef h():\n    return 1\n")
for junk in (".venv/lib/x.py", "node_modules/j.py", "build/b.py", "vendor/v.py"):
    put(junk, "def junk():\n    return 1\n")
put(".venv/pyvenv.cfg"); put("myenv/pyvenv.cfg"); put("myenv/m.py", "def m():\n    return 1\n")
os.symlink(T / "boom.py", T / "link.py")
if os.path.exists("/tmp/iso_survey_marker"): os.remove("/tmp/iso_survey_marker")
def tree_hash(d):
    h = hashlib.sha256()
    for p in sorted(pathlib.Path(d).rglob("*")):
        h.update(str(p.relative_to(d)).encode())
        if p.is_file() and not p.is_symlink(): h.update(p.read_bytes())
    return h.hexdigest()
before = tree_hash(T)
sv = run("isomin_survey.py", str(T), "--out", "/tmp/iso_survey_out1")
check("survey: finds the 9 projects (7 with marker files, 1 git repo without any, 1 loose root script)", sv.get("projects") == 9, sv)
check("survey: classifies has-tests / scaffoldable / needs-mocks / analysis-only", sv.get("classes") == {"has-tests": 2, "scaffoldable": 5, "needs-mocks": 1, "analysis-only": 1}, sv.get("classes"))
check("survey: skips tooling dirs (.venv, node_modules, build), a custom-named virtualenv (pyvenv.cfg), vendored code and symlinks", sv.get("skipped") == {"cache-build-or-tooling": 4, "virtualenv": 1, "vendored": 1, "symlink": 1}, sv.get("skipped"))
check("survey: never runs the target (import-time side effect did not happen)", not os.path.exists("/tmp/iso_survey_marker"))
check("survey: never writes into the surveyed directory", tree_hash(T) == before)
sv2 = run("isomin_survey.py", str(T), "--out", "/tmp/iso_survey_out2")
def out_files(d): return {str(p.relative_to(d)): p.read_bytes() for p in pathlib.Path(d).rglob("*") if p.is_file()}
o1, o2 = out_files("/tmp/iso_survey_out1"), out_files("/tmp/iso_survey_out2")
check("survey: a rerun writes byte-identical documents (no timestamps, no absolute paths)", o1 and o1 == o2 and sv2.get("projects") == 9)
check("survey: writes index, survey.json and one plan per project", len([k for k in o1 if k.startswith("projects/")]) == 9 and "index.md" in o1 and "survey.json" in o1, sorted(o1))
check("survey: secret values never reach the documents, the finding does", all(FAKE_AWS_KEY.encode() not in v for v in o1.values()) and b"aws_access_key" in o1["projects/svc.md"])
check("survey: the has-tests plan reports the test count and declared dependencies", b"Test functions | 2" in o1["projects/app.md"] and b"2 (pyproject.toml)" in o1["projects/app.md"])
check("survey: no absolute paths in the output", all(b"/tmp/" not in v for v in o1.values()))
svj = json.loads(o1["survey.json"])
dp = {p["id"]: p["duplicates"] for p in svj["projects"]}
check("survey: finds an exact copy of a project (same files and contents) and names the original", dp["app_copy"]["exact_of"] == "app" and dp["app"]["same_as"] == ["app_copy"] and svj["duplicate_groups"] == [["app", "app_copy"]] and sv.get("duplicate_groups") == 1, dp)
check("survey: finds similar projects by shared non-trivial files, ignoring tiny files", [x["id"] for x in dp["lib_b"]["similar"]] == ["lib_a"] and dp["lib_a"]["similar"][0]["pct"] == 67 and not dp["tools"]["similar"] and not dp["svc"]["similar"], dp["lib_b"])
check("survey: the plan and index say which project is a copy or similar", b"Exact copy of `app`" in o1["projects/app_copy.md"] and b"Similar to `lib_a`" in o1["projects/lib_b.md"] and b"Exact duplicates" in o1["index.md"])
check("survey: a test-named file with no test functions is called out", b"contain no test functions" in o1["projects/tools.md"] and dp["tools"]["exact_of"] is None)
PD = pathlib.Path("/tmp/iso_survey_prof"); shutil.rmtree(PD, ignore_errors=True); PD.mkdir()
_prof = {"tool": "isomin/profile", "verdict": "PROFILED", "pytest_tail": "2 passed in 0.1s", "runs": 1, "suite_wall_s": [0.1], "src_functions": 4,
         "measured_pct": 75, "unmeasured_functions": 1, "src_self_time_s": 0.5,
         "hotspots": [{"file": "app/core.py", "func": "f", "line": 1, "ncalls": 9, "tottime_s": 0.4, "pct_of_src": 80.0}],
         "unmeasured": [{"file": "app/core.py", "func": "never", "line": 9}]}
(PD / "app.json").write_text(json.dumps(_prof))
(PD / "app_copy.json").write_text(json.dumps({**_prof, "verdict": "TESTS_DID_NOT_RUN"}))
(PD / "svc.json").write_text(json.dumps({**_prof, "tool": "something-else"}))
(PD / "junk.json").write_text("{not json")
svp = run("isomin_survey.py", str(T), "--out", "/tmp/iso_survey_out3", "--profiles", str(PD))
op = out_files("/tmp/iso_survey_out3")
check("survey: reads profile results for has-tests projects only, ignoring files that are not isomin_profile output", svp.get("profiles_used") == 2, svp)
check("survey: a profiled plan gains Measured priorities with hotspots and unmeasured functions", b"## Measured priorities" in op["projects/app.md"] and b"`f`" in op["projects/app.md"] and b"app/core.py:never" in op["projects/app.md"])
check("survey: a profile that did not run gives no numbers and says so", b"TESTS_DID_NOT_RUN" in op["projects/app_copy.md"] and b"## Measured priorities" not in op["projects/app_copy.md"])
check("survey: has-tests plans carry the ready profile command with the inferred src and tests paths", b"isomin_profile.py --src /work/app/src --tests /work/app/tests --project-root /work/app" in op["projects/app.md"] and b"isomin_profile.py --src" not in op["projects/svc.md"])
check("survey: without --profiles the plan shows no measured section and stays byte-identical to before", b"Measured priorities" not in o1["projects/app.md"] and b"No profile result was supplied" in o1["projects/app.md"])
check("survey: profile output has no absolute paths", all(b"/tmp/" not in v for v in op.values()))
(PD / "app.json").write_text(json.dumps({**_prof, "tool": "something-else"}))
(PD / "app_copy.json").write_text("{not json")
svq = run("isomin_survey.py", str(T), "--out", "/tmp/iso_survey_out4", "--profiles", str(PD))
check("survey: a has-tests project's result file from another tool, or not JSON, is ignored", svq.get("profiles_used") == 0, svq)
shutil.rmtree(PD, ignore_errors=True)
bad = subprocess.run([sys.executable, f"{SC}/isomin_survey.py", str(T), "--out", str(T / "plans")], capture_output=True, text=True)
check("survey: refuses an output directory inside the target", bad.returncode == 2 and not (T / "plans").exists(), bad.stdout[-120:])

# profile: run the project's tests under cProfile, rank src functions, name what no test reaches
P = pathlib.Path("/tmp/iso_prof_t")
shutil.rmtree(P, ignore_errors=True)
(P / "src/pk").mkdir(parents=True); (P / "tests").mkdir()
(P / "src/pk/__init__.py").write_text("")
(P / "src/pk/m.py").write_text("def hot(n):\n    return sum(i * i for i in range(n))\n\n\ndef cold():\n    return 1\n\n\ndef never(x):\n    return x + 1\n")
(P / "tests/test_m.py").write_text("from pk.m import cold, hot\n\n\ndef test_a():\n    for _ in range(30):\n        hot(20000)\n    assert cold() == 1\n\n\ndef test_template_like():\n    import pk\n    exec(compile('def g():\\n    return sum(range(200000))\\ng()', pk.__path__[0] + '/page.html', 'exec'))\n")
pf = run("isomin_profile.py", "--src", str(P / "src"), "--tests", str(P / "tests"))
check("profile: runs the project's tests and says PROFILED", pf.get("verdict") == "PROFILED" and pf.get("pytest_rc") == 0, pf)
check("profile: the hot function (its generator expression included) is the top hotspot", pf.get("hotspots", [{}])[0].get("func") == "hot" and pf["hotspots"][0]["pct_of_src"] > 90, pf.get("hotspots"))
check("profile: reports src time as a share of suite wall time, and warns when it is tiny", isinstance(pf.get("src_share_of_suite_wall_pct"), float) and (pf["src_share_of_suite_wall_pct"] < 5) == bool(pf.get("warning")), pf.get("src_share_of_suite_wall_pct"))
check("profile: code compiled under a template filename is not counted as a source file", all(f["file"].endswith(".py") for f in pf.get("files", [])), [f["file"] for f in pf.get("files", [])])
check("profile: a function no test calls is listed as unmeasured, not as cold", [u["func"] for u in pf.get("unmeasured", [])] == ["never"] and pf.get("measured_pct") == 67, pf.get("unmeasured"))
(P / "tests/test_m.py").write_text("import time\nfrom pk.m import cold\n\n\ndef test_a():\n    cold()\n    time.sleep(1.5)\n")
pfw = run("isomin_profile.py", "--src", str(P / "src"), "--tests", str(P / "tests"))
check("profile: a suite that mostly waits gets the under-5% warning", pfw.get("warning") and pfw.get("src_share_of_suite_wall_pct") < 5, pfw.get("src_share_of_suite_wall_pct"))
(P / "tests/test_m.py").write_text("from pk.m import hot\n\n\ndef test_a():\n    hot(10)\n    assert False\n")
pf2 = run("isomin_profile.py", "--src", str(P / "src"), "--tests", str(P / "tests"))
check("profile: failing tests give PROFILED_WITH_FAILURES, not a clean verdict", pf2.get("verdict") == "PROFILED_WITH_FAILURES", pf2.get("verdict"))
(P / "tests/test_m.py").write_text("x = 1\n")
pf3 = run("isomin_profile.py", "--src", str(P / "src"), "--tests", str(P / "tests"))
check("profile: a suite with no tests gives NO_TESTS", pf3.get("verdict") == "NO_TESTS", pf3.get("verdict"))
(P / "tests/test_m.py").write_text("import nonexistent_module_xyz\n")
pf4 = run("isomin_profile.py", "--src", str(P / "src"), "--tests", str(P / "tests"))
check("profile: a collection error gives TESTS_DID_NOT_RUN, not a profile", pf4.get("verdict") == "TESTS_DID_NOT_RUN", pf4.get("verdict"))
(P / "tests/sub").mkdir()
(P / "tests/sub/test_o.py").write_text("def test_o():\n    pass\n")
(P / "src/other").mkdir()
(P / "src/other/__init__.py").write_text("")
(P / "src/other/z.py").write_text("def zed():\n    return 1\n")
(P / "tests/test_m.py").write_text("from pk.m import cold\n\n\ndef test_a():\n    assert cold() == 1\n")
pf5 = run("isomin_profile.py", "--src", str(P / "src"), "--tests", str(P / "tests"), "--only", "pk")
check("profile: --only limits the inventory to one package", pf5.get("src_functions") == 3 and not any(u["file"].startswith("other") for u in pf5.get("unmeasured", [])), pf5.get("src_functions"))
shutil.rmtree(P, ignore_errors=True)

print("\n%s" % ("ALL OK" if not fails else f"{len(fails)} FAILED: {fails}"))
sys.exit(1 if fails else 0)
