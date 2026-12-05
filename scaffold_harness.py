#!/usr/bin/env python3
"""Isomin scaffold_harness: generate a first-draft golden-master harness from a package's public functions.

Usage:
  scaffold_harness.py --src DIR --out HARNESS_DIR [--only pkg.mod[:func]] [--max-per-func 150] [--seed 0]
                      [--big] [--include-private] [--timeout 5]

--src is the directory that goes first on sys.path (the same one you give validate.py as --orig). Nothing in it is
imported or run: the scan is static (ast). For every public module-level function it writes test cases that call it
with values chosen from the parameter's annotation, default or name (an ordinary value, then boundary and hostile
values one parameter at a time, a keyword-argument call, then seeded random combinations), and `observe`s the
result or the exception (type and message) AND the arguments afterwards (so input mutation shows up). validate.py then
diffs orig vs candidate. Output: test_scaffold_*.py files and SCAFFOLD.json (also printed, compact).

What it will NOT do, and says so in the JSON instead of guessing:
- Functions that touch the network, processes, files, the environment, or time/randomness are not scaffolded
  (`needs_mock` / `nondeterministic`): they need mocks, recorded fixtures or a frozen clock written by hand.
  This is a name-based scan of the function body, and of module-level functions it calls.
- Classes and methods, async functions, decorated functions and *args/**kwargs parameters (listed under `not_scaffolded`).
- Domain knowledge: values are generic. A function that expects a particular format will mostly see exceptions, which are
  compared too but do not exercise the real logic. `inferred` lists the parameters whose values were guessed from the
  NAME only; add real cases there. This is a starting point, not evidence of equivalence on its own.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import random
import re
from pathlib import Path

INT = ["2", "0", "1", "-1", "3", "4", "9", "10", "40", "90", "99", "100", "255", "400", "900", "1000", "-1000"]
INT_BIG = ["2**31", "-2**31", "10**9"]
FLOAT = ["1.5", "0.0", "-0.0", "0.5", "-1.5", "1e-9", "1e9", "float('inf')", "float('nan')"]
STR = ['"abc"', '""', '" "', '"a"', '"A b"', '"9"', '"-1"', '"\\u00fcn\\u00ef"', '"\\u202e"', '"a\\x00b"', '"x" * 100', '"2026-12-04"',
       '"12:30"', '"a,b"', '"k=v"', '"  pad  "', '"Line1\\nLine2"',
       '"\\u0663"', '"9\\u00b2"', '"\\uff11\\uff12"', '"\\u00a0"', '"a\\u2028b"', '"<b>x</b> &amp; &lt;i&gt;"']
BOOL = ["True", "False"]
LIST = ["[1, 2, 3]", "[]", "[1]", "[3, 1, 2, 2]", "['a', 'b']", "[None]", "[0, -1]", "[[1], [1]]", "[[1, 2], [3]]", "[1, 'a']", "[0.5, 0.5]"]
DICT = ["{'a': 1}", "{}", "{'b': 2, 'a': 1}", "{'a': 0.5, 'b': 0.5}", "{'a': 0.01, 'b': 0.04, 'c': 0.03}", "{1: 'x', 'a': None}"]
TUPLE = ["(1, 2)", "()", "(1,)"]
SET = ["{1, 2}", "set()", "{1}"]
BYTES = ["b'abc'", "b''", "b'\\xff\\x00'"]
CALLABLE = ["len", "str", "lambda x: x", "lambda *a: print('cb', *a)", "lambda *a: print('cb', *a) or -1"]
MIXED = ["1", "None", "0", "-1", "''", "'a'", "[]", "[1, 2]", "1.5", "True", "'a\\x00b'", "'\\u0663'", "[[1], [1]]", "{'a': 0.5}"]
NUM = INT[:6] + FLOAT[:5]

INT_NAMES = {"n", "count", "num", "idx", "i", "j", "index", "size", "limit", "length", "k", "width", "height", "depth", "offset", "start", "stop",
             "step", "year", "month", "day", "hour", "minute", "second", "seconds", "port", "level", "total"}
STR_NAMES = {"s", "text", "string", "name", "line", "msg", "message", "word", "label", "title", "prefix", "suffix", "sep", "fmt", "pattern",
             "path", "url", "email", "host", "slug", "code", "tag", "token"}
LIST_NAMES = {"xs", "items", "values", "rows", "lines", "names", "args", "seq", "lst", "array", "numbers", "words", "parts", "tokens", "data_list"}
DICT_NAMES = {"d", "dct", "mapping", "config", "opts", "options", "params", "kwargs", "headers", "env"}
NUM_NAMES = {"x", "y", "a", "b", "z", "amount", "price", "rate", "ratio", "score", "total", "delta", "weight"}
BOOL_NAMES = {"flag", "enabled", "verbose", "strict", "debug", "force", "recursive", "reverse", "inplace", "dry_run"}
CALLABLE_NAMES = {"f", "fn", "func", "cb", "callback", "key_fn", "predicate", "pred", "factory", "check", "handler", "hook", "visitor", "mapper"}

NET = {"requests", "httpx", "urllib", "urlopen", "socket", "aiohttp", "smtplib", "ftplib", "http", "boto3", "anthropic", "openai", "paramiko",
       "websocket", "websockets", "urllib3", "ssl"}
PROC = {"subprocess", "Popen", "system", "popen", "execv", "fork", "spawn", "run_command", "check_output", "check_call"}
IO = {"open", "write_text", "write_bytes", "read_text", "read_bytes", "unlink", "remove", "rmtree", "rmdir", "rename", "mkdir", "makedirs", "touch",
      "chmod", "truncate", "copyfile", "copytree", "move", "listdir", "scandir", "glob", "walk", "exists", "isfile", "isdir", "getcwd", "chdir",
      "environ", "getenv", "putenv", "sqlite3", "connect", "input", "stdin", "stdout", "stderr"}
NONDET = {"random", "randint", "choice", "choices", "shuffle", "sample", "uniform", "randrange", "uuid1", "uuid4", "token_hex", "token_bytes",
          "token_urlsafe", "urandom", "now", "utcnow", "today", "monotonic", "perf_counter", "sleep", "time_ns", "secrets", "getpid", "process_time"}
CLOCK_CALLS = {"time", "monotonic", "perf_counter", "sleep", "time_ns", "process_time"}  # time.<these>(): the module itself (strftime, gmtime, strptime are pure)
CATEGORIES = {"network": NET, "process": PROC, "io_or_env": IO, "nondeterministic": NONDET}

NET_HEAD = '''
import json as _json
import pathlib as _pathlib

from {mod} import {names}

_IN = _pathlib.Path(__file__).parent / "fixture_inputs"


def _net_cases(stem):
    return [(tuple(c.get("args", [])), dict(c.get("kwargs", {{}}))) for c in _json.loads((_IN / f"{{stem}}.json").read_text())["cases"]]
'''

NET_TEST = '''

def test_{name}(observe, cassette):
    for i, case in enumerate(_net_cases("{stem}")):
        with cassette(f"{stem}__{{i}}"):
            _run(observe, f"{mod}.{name}#{{i}}", {name}, [case])
'''

TEMPLATE_HELP = ('cases: [{"args": [...], "kwargs": {...}}], JSON values only, inputs that are safe to send to the real system once (read-only). '
                 "Then run record_fixtures.py against the ORIGINAL, then re-run scaffold_harness.py --fixtures.")

PREAMBLE = '''# Generated by Isomin scaffold_harness.py. A first draft: review the inputs, add domain cases, and
# write mocks for anything listed under needs_mock in SCAFFOLD.json. Not evidence of equivalence on its own.
import collections.abc as _abc
import copy as _copy
import inspect as _inspect
import itertools as _itertools
import signal as _signal


class _Timeout(Exception):
    pass


def _alarm(signum, frame):
    raise _Timeout("scaffold case timed out")


def _call(f, args, kwargs):
    _signal.signal(_signal.SIGALRM, _alarm)
    _signal.setitimer(_signal.ITIMER_REAL, {timeout})
    try:
        try:
            v = f(*args, **kwargs)
            if _inspect.isgenerator(v) or isinstance(v, _abc.Iterator):
                v = ("iterator", type(v).__name__, list(_itertools.islice(v, 20)))
        except Exception as e:
            v = ("raised", type(e).__name__, str(e))
    finally:
        _signal.setitimer(_signal.ITIMER_REAL, 0)
    return v


def _run(observe, label, f, cases):
    for i, (a, k) in enumerate(cases):
        args, kwargs = _copy.deepcopy(a), _copy.deepcopy(k)
        observe(f"{label}[{i}]", (_call(f, args, kwargs), args, kwargs))
'''


def tokens(src: str) -> set[str]:
    return set(re.findall(r"[A-Za-z_]+", src))


def pool_for(arg: ast.arg, default: ast.expr | None, big: bool) -> tuple[list[str], str]:
    """(source expressions, how the pool was chosen: annotation | default | name | none)"""
    ann = ast.unparse(arg.annotation) if arg.annotation is not None else ""
    t = tokens(ann)
    pool: list[str] = []
    how = "annotation" if ann else "none"
    def add(vals):
        for v in vals:
            if v not in pool:
                pool.append(v)
    if ann:
        if "bool" in t: add(BOOL)
        if "int" in t: add(INT + (INT_BIG if big else []))
        if "float" in t: add(FLOAT)
        if t & {"str", "Path", "PathLike"}: add(STR)
        if t & {"bytes", "bytearray"}: add(BYTES)
        if t & {"list", "List", "Sequence", "Iterable", "Collection", "MutableSequence"}: add(LIST)
        if t & {"dict", "Dict", "Mapping", "MutableMapping"}: add(DICT)
        if t & {"tuple", "Tuple"}: add(TUPLE)
        if t & {"set", "Set", "frozenset", "AbstractSet"}: add(SET)
        if "Callable" in t: add(CALLABLE)
        if t & {"Optional", "None"}: add(["None"])
        if not pool:
            add(MIXED); how = "none"
        return pool, how
    if isinstance(default, ast.Constant) and default.value is not None:
        v = default.value
        how = "default"
        if isinstance(v, bool): add(BOOL)
        elif isinstance(v, int): add(INT + (INT_BIG if big else []))
        elif isinstance(v, float): add(FLOAT)
        elif isinstance(v, str): add(STR)
        elif isinstance(v, bytes): add(BYTES)
        else: add(MIXED); how = "none"
        return pool, how
    if isinstance(default, (ast.List, ast.ListComp)): add(LIST); return pool, "default"
    if isinstance(default, (ast.Dict, ast.DictComp)): add(DICT); return pool, "default"
    if isinstance(default, ast.Tuple): add(TUPLE); return pool, "default"
    n = arg.arg
    how = "name"
    if n in BOOL_NAMES or n.startswith(("is_", "has_", "use_", "enable_")): add(BOOL)
    elif n in INT_NAMES: add(INT + (INT_BIG if big else []))
    elif n in STR_NAMES: add(STR)
    elif n in LIST_NAMES: add(LIST)
    elif n in DICT_NAMES: add(DICT)
    elif n in CALLABLE_NAMES: add(CALLABLE)
    elif n in NUM_NAMES: add(NUM)
    else: add(MIXED); how = "none"
    if default is not None: add(["None"])
    return pool, how


def body_hits(fn: ast.FunctionDef) -> dict[str, set[str]]:
    own = {a.arg for a in ast.walk(fn.args) if isinstance(a, ast.arg)}  # a parameter called `now` or `time` is not the clock
    names = ({n.id for n in ast.walk(fn) if isinstance(n, ast.Name)} - own) | {n.attr for n in ast.walk(fn) if isinstance(n, ast.Attribute)}
    hits = {cat: names & words for cat, words in CATEGORIES.items() if names & words}
    clock = {n.attr for n in ast.walk(fn) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "time" and n.attr in CLOCK_CALLS}
    if clock:
        hits["nondeterministic"] = hits.get("nondeterministic", set()) | {f"time.{c}" for c in clock}
    return hits


def module_info(path: Path, modname: str, include_private: bool) -> dict:
    src = path.read_text("utf-8", errors="replace")
    tree = ast.parse(src)
    funcs = {n.name: n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    exported = None
    for n in tree.body:
        if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__all__" for t in n.targets):
            try:
                exported = set(ast.literal_eval(n.value))
            except Exception:
                exported = None
    # hits propagate to module functions that call flagged ones
    flagged: dict[str, dict[str, set[str]]] = {k: body_hits(f) for k, f in funcs.items()}
    flagged = {k: v for k, v in flagged.items() if v}
    changed = True
    while changed:
        changed = False
        for k, f in funcs.items():
            if k in flagged:
                continue
            called = {c.func.id for c in ast.walk(f) if isinstance(c, ast.Call) and isinstance(c.func, ast.Name)}
            inherit = {x for x in called if x in flagged}
            if inherit:
                flagged[k] = {"calls_flagged": inherit, **{c: v for x in inherit for c, v in flagged[x].items() if c != "calls_flagged"}}
                changed = True
    side = []
    for n in tree.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Import, ast.ImportFrom, ast.Assign, ast.AnnAssign, ast.AugAssign)):
            if isinstance(n, (ast.Assign, ast.AnnAssign)) and isinstance(getattr(n, "value", None), ast.Call):
                side.append(n.lineno)
            continue
        if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant):
            continue
        if isinstance(n, ast.If) and "__name__" in ast.unparse(n.test):
            continue
        side.append(n.lineno)
    out = {"module": modname, "functions": [], "skipped": [], "classes": [], "import_side_effect_lines": side,
           "all_funcs": list(funcs.values())}
    for name, fn in funcs.items():
        public = (name in exported) if exported is not None else not name.startswith("_")
        if name.startswith("__") or (not public and not include_private):
            continue
        if isinstance(fn, ast.AsyncFunctionDef):
            out["skipped"].append({"name": name, "why": "async"}); continue
        if fn.decorator_list:
            out["skipped"].append({"name": name, "why": "decorated: " + ", ".join(ast.unparse(d)[:30] for d in fn.decorator_list)}); continue
        if fn.args.vararg or fn.args.kwarg:
            out["skipped"].append({"name": name, "why": "*args/**kwargs"}); continue
        if name in flagged:
            cats = {c: sorted(v) for c, v in flagged[name].items()}
            real = set(cats) - {"calls_flagged"}
            kind = "nondeterministic" if real == {"nondeterministic"} else "needs_mock"
            out["skipped"].append({"name": name, "why": kind, "hits": cats, "network_only": real == {"network"}}); continue
        out["functions"].append(fn)
    for n in tree.body:
        if isinstance(n, ast.ClassDef) and (not n.name.startswith("_") or include_private):
            out["classes"].append(n.name)
    return out


def build_cases(fn: ast.FunctionDef, big: bool, cap: int, seed: int) -> tuple[list[str], dict]:
    a = fn.args
    pos = list(a.posonlyargs) + list(a.args)
    defaults = [None] * (len(pos) - len(a.defaults)) + list(a.defaults)
    params = [(p, d, True, p in a.posonlyargs) for p, d in zip(pos, defaults)]
    params += [(p, d, False, False) for p, d in zip(a.kwonlyargs, a.kw_defaults)]  # (arg, default, positional_ok, posonly)
    info = {"params": [], "inferred": []}
    pools = {}
    for p, d, _pok, _po in params:
        pool, how = pool_for(p, d, big)
        pools[p.arg] = pool
        info["params"].append({"name": p.arg, "values": len(pool), "from": how, "has_default": d is not None})
        if how in ("name", "none"):
            info["inferred"].append(p.arg)
    OMIT = None
    typical = {p.arg: (OMIT if d is not None else pools[p.arg][0]) for p, d, _, _ in params}

    def render(assign: dict) -> str | None:
        args, kwargs, skipped_pos = [], [], False
        for p, d, pok, po in params:
            v = assign[p.arg]
            if v is OMIT:
                if pok:
                    skipped_pos = True
                continue
            if pok and not skipped_pos:
                args.append(v)
            elif po:
                return None  # a later positional-only value after an omitted one cannot be expressed
            else:
                kwargs.append(f"{p.arg!r}: {v}")
        return f"(({''.join(x + ', ' for x in args)}), {{{', '.join(kwargs)}}})"

    seen, cases = set(), []
    def push(assign):
        r = render(assign)
        if r is not None and r not in seen:
            seen.add(r); cases.append(r)
    push(dict(typical))
    if params and not any(po for _, _, _, po in params):  # keyword-argument call (catches renamed parameters)
        kw = ", ".join(f"{p.arg!r}: {typical[p.arg] if typical[p.arg] is not OMIT else pools[p.arg][0]}" for p, _, _, _ in params)
        r = f"((), {{{kw}}})"
        if r not in seen:
            seen.add(r); cases.append(r)
    for p, d, _pok, _po in params:
        for v in ([OMIT] if d is not None else []) + pools[p.arg]:
            if v == typical[p.arg]:
                continue
            push({**typical, p.arg: v})
    rng = random.Random(int(hashlib.sha256(f"{seed}:{fn.name}".encode()).hexdigest()[:12], 16))
    tries = 0
    while len(cases) < cap and tries < cap * 4 and params:
        tries += 1
        push({p.arg: (rng.choice([OMIT] + pools[p.arg]) if d is not None else rng.choice(pools[p.arg])) for p, d, _, _ in params})
    info["cases"] = min(len(cases), cap)
    return cases[:cap], info


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--only", help="pkg.mod or pkg.mod:func")
    ap.add_argument("--max-per-func", type=int, default=150)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--big", action="store_true", help="add 2**31 / 10**9 to integer pools (can make loops and allocations slow)")
    ap.add_argument("--include-private", action="store_true")
    ap.add_argument("--fixtures", action="store_true", help="for functions that only use the network: write an input template under fixture_inputs/ and, "
                    "once it holds cases, replay tests that use cassettes (see iso_cassette.py and record_fixtures.py)")
    ap.add_argument("--timeout", type=float, default=5.0, help="seconds per generated case")
    a = ap.parse_args()
    src, out = Path(a.src).resolve(), Path(a.out).resolve()
    only_mod, _, only_fn = (a.only or "").partition(":")
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("test_scaffold_*.py"):
        old.unlink()
    manifest = {"tool": "isomin/scaffold_harness", "version": "0.1", "src": str(src), "modules": [], "needs_mock": [], "nondeterministic": [],
                "not_scaffolded": [], "inferred_review": [], "warnings": []}
    n_funcs = n_cases = 0
    for path in sorted(src.rglob("*.py")):
        rel = path.relative_to(src)
        if any(part in ("tests", "test", "__pycache__", ".isomin_cache") or part.startswith(".") for part in rel.parts) or path.name in ("__main__.py", "setup.py", "conftest.py") or path.name.startswith("test_"):
            continue
        parts = list(rel.with_suffix("").parts)
        if parts[-1] == "__init__":
            parts = parts[:-1]
        if not parts or not all(p.isidentifier() for p in parts):
            continue
        modname = ".".join(parts)
        if only_mod and modname != only_mod:
            continue
        try:
            mi = module_info(path, modname, a.include_private)
        except SyntaxError as e:
            manifest["warnings"].append(f"{modname}: does not parse ({e.msg}); skipped")
            continue
        lines, scaffolded = [], []
        for fn in mi["functions"]:
            if only_fn and fn.name != only_fn:
                continue
            cases, info = build_cases(fn, a.big, a.max_per_func, a.seed)
            if not cases:
                mi["skipped"].append({"name": fn.name, "why": "no callable case could be built"}); continue
            lines.append(f"\nCASES_{fn.name} = [\n" + "".join(f"    {c},\n" for c in cases) + "]\n\n"
                         f"def test_{fn.name}(observe):\n    _run(observe, {modname + '.' + fn.name!r}, {fn.name}, CASES_{fn.name})\n")
            scaffolded.append({"name": fn.name, **info})
            n_funcs += 1; n_cases += info["cases"]
            if info["inferred"]:
                manifest["inferred_review"].append(f"{modname}.{fn.name}: {', '.join(info['inferred'])}")
        net_lines = []
        for sk in list(mi["skipped"]):
            if not (a.fixtures and sk["why"] == "needs_mock" and sk.get("network_only")):
                continue
            fn_ast = next(f for f in mi["all_funcs"] if f.name == sk["name"])
            stem = f"{modname.replace('.', '_')}__{sk['name']}"
            tpl = out / "fixture_inputs" / f"{stem}.json"
            tpl.parent.mkdir(parents=True, exist_ok=True)
            if not tpl.exists():
                tpl.write_text(json.dumps({"function": f"{modname}.{sk['name']}", "signature": ast.unparse(fn_ast.args), "how_to_fill": TEMPLATE_HELP,
                                           "cases": []}, indent=1))
            n_in = len(json.loads(tpl.read_text()).get("cases", []))
            mi["skipped"].remove(sk)
            if n_in:
                net_lines.append((sk["name"], stem))
                manifest.setdefault("fixture_functions", []).append(f"{modname}.{sk['name']}: {n_in} input case(s); needs cassettes (record_fixtures.py)")
            else:
                manifest.setdefault("needs_inputs", []).append(f"{modname}.{sk['name']}: fill {tpl.relative_to(out)}")
        for s in mi["skipped"]:
            if s["why"] == "needs_mock":
                manifest["needs_mock"].append(f"{modname}.{s['name']}: {s['hits']}")
            elif s["why"] == "nondeterministic":
                manifest["nondeterministic"].append(f"{modname}.{s['name']}: {s['hits']}")
            else:
                manifest["not_scaffolded"].append(f"{modname}.{s['name']}: {s['why']}")
        for c in mi["classes"]:
            manifest["not_scaffolded"].append(f"{modname}.{c}: class (methods are not scaffolded)")
        if mi["import_side_effect_lines"]:
            manifest["warnings"].append(f"{modname}: top-level code beyond definitions at lines {mi['import_side_effect_lines'][:8]}; importing it runs that")
        if lines:
            names = ", ".join(s["name"] for s in scaffolded)
            body = PREAMBLE.replace("{timeout}", repr(a.timeout)) + f"\nfrom {modname} import {names}\n" + "".join(lines)
            (out / f"test_scaffold_{modname.replace('.', '_')}.py").write_text(body)
        if net_lines:
            body = PREAMBLE.replace("{timeout}", repr(a.timeout)) + NET_HEAD.format(mod=modname, names=", ".join(n for n, _ in net_lines))
            body += "".join(NET_TEST.format(mod=modname, name=n, stem=st) for n, st in net_lines)
            (out / f"test_scaffold_net_{modname.replace('.', '_')}.py").write_text(body)
            n_funcs += len(net_lines)
        manifest["modules"].append({"module": modname, "functions": scaffolded})
    manifest["totals"] = {"modules": sum(1 for m in manifest["modules"] if m["functions"]), "functions": n_funcs, "cases": n_cases,
                          "needs_mock": len(manifest["needs_mock"]), "nondeterministic": len(manifest["nondeterministic"]),
                          "not_scaffolded": len(manifest["not_scaffolded"])}
    if n_funcs == 0:
        manifest["verdict"] = "NO_EVIDENCE"
        manifest["warnings"].append("no function could be scaffolded: write the harness by hand")
    else:
        manifest["verdict"] = "SCAFFOLDED"
    (out / "SCAFFOLD.json").write_text(json.dumps(manifest, indent=1))
    print(json.dumps(manifest, indent=1))
    return 0 if n_funcs else 1


if __name__ == "__main__":
    raise SystemExit(main())
