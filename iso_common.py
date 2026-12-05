"""Shared helpers for the Isomin Python scripts (stdlib only).

- File discovery and static metrics (bytes, lines, tokens, approx. cyclomatic complexity)
- Risk scanning (side-effect imports, nondeterminism, concurrency, secrets)
- Network guard snippet injected into every subprocess that runs user code
"""
from __future__ import annotations

import ast
import io
import os
import re
import tokenize
from pathlib import Path

SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "env", ".tox", ".mypy_cache",
             ".ruff_cache", ".pytest_cache", "build", "dist", "node_modules", ".isomin"}

# Code that runs user code gets this prepended. Blocks outbound TCP/UDP to anything
# that isn't loopback, so a missed mock fails loudly instead of hitting a real system.
NETWORK_GUARD = r'''
import socket as _sc_socket
_sc_orig_connect = _sc_socket.socket.connect
_sc_orig_connect_ex = _sc_socket.socket.connect_ex
def _sc_is_local(addr):
    try:
        host = addr[0] if isinstance(addr, tuple) else addr
    except Exception:
        return False
    if not isinstance(host, str):
        return False
    return host in ("localhost", "::1") or host.startswith("127.") or host.startswith("/")
def _sc_connect(self, addr):
    if self.family in (_sc_socket.AF_INET, _sc_socket.AF_INET6) and not _sc_is_local(addr):
        raise ConnectionRefusedError("[isomin] network blocked (mocks only): %r" % (addr,))
    return _sc_orig_connect(self, addr)
def _sc_connect_ex(self, addr):
    if self.family in (_sc_socket.AF_INET, _sc_socket.AF_INET6) and not _sc_is_local(addr):
        raise ConnectionRefusedError("[isomin] network blocked (mocks only): %r" % (addr,))
    return _sc_orig_connect_ex(self, addr)
_sc_socket.socket.connect = _sc_connect
_sc_socket.socket.connect_ex = _sc_connect_ex
'''


LIVE_ENV = ("ISOMIN_ALLOW_LIVE", "ISOMIN_CASSETTE_MODE", "ISOMIN_CASSETTE_ALLOW_SECRETS")


def clean_env(**extra) -> dict:
    """os.environ for a child process, minus the switches that allow live network calls or cassette recording.
    Only record_fixtures.py sets them, for its own child; every other tool runs with the network guard on."""
    env = {k: v for k, v in os.environ.items() if k not in LIVE_ENV}
    env.update(extra)
    return env


def find_py_files(paths: list[str]) -> list[Path]:
    out: list[Path] = []
    for p in map(Path, paths):
        if p.is_file() and p.suffix == ".py":
            out.append(p.resolve())
        elif p.is_dir():
            for root, dirs, files in os.walk(p):
                dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
                out.extend(Path(root, f).resolve() for f in files if f.endswith(".py"))
    return sorted(set(out))


_BRANCH_NODES = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.IfExp, ast.ExceptHandler,
                 ast.Assert, ast.comprehension, ast.Lambda)


def _cc(node: ast.AST) -> int:
    """Approximate McCabe complexity of one function (radon-like, nested defs excluded)."""
    score = 1
    stack = list(ast.iter_child_nodes(node))
    while stack:
        n = stack.pop()
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if isinstance(n, _BRANCH_NODES):
            score += 1
            if isinstance(n, ast.comprehension):
                score += len(n.ifs)
        elif isinstance(n, ast.BoolOp):
            score += len(n.values) - 1
        elif hasattr(ast, "match_case") and isinstance(n, ast.match_case):
            score += 1
        stack.extend(ast.iter_child_nodes(n))
    return score


def file_metrics(path: Path) -> dict:
    raw = path.read_bytes()
    text = raw.decode("utf-8", errors="replace")
    lines = text.splitlines()
    m = {"bytes": len(raw), "lines": len(lines), "blank": sum(1 for l in lines if not l.strip()),
         "comment_lines": 0, "code_lines": 0, "tokens": 0, "functions": 0,
         "cc_max": 0, "cc_avg": 0.0, "parse_error": None, "_funcs": []}
    code_line_nos: set[int] = set()
    comment_line_nos: set[int] = set()
    skip = {tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT,
            tokenize.ENDMARKER, tokenize.COMMENT, tokenize.ENCODING}
    try:
        for tok in tokenize.tokenize(io.BytesIO(raw).readline):
            if tok.type == tokenize.COMMENT:
                comment_line_nos.add(tok.start[0])
            elif tok.type not in skip:
                m["tokens"] += 1
                code_line_nos.update(range(tok.start[0], tok.end[0] + 1))
    except (tokenize.TokenError, SyntaxError, IndentationError) as e:
        m["parse_error"] = f"tokenize: {e}"
    m["code_lines"] = len(code_line_nos)
    m["comment_lines"] = len(comment_line_nos - code_line_nos)
    try:
        tree = ast.parse(text, filename=str(path))
        for n in ast.walk(tree):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                m["_funcs"].append({"name": n.name, "line": n.lineno, "cc": _cc(n)})
    except SyntaxError as e:
        m["parse_error"] = f"ast: {e.msg} (line {e.lineno})"
    f = m["_funcs"]
    m["functions"] = len(f)
    if f:
        m["cc_max"] = max(x["cc"] for x in f)
        m["cc_avg"] = round(sum(x["cc"] for x in f) / len(f), 2)
    return m


def aggregate(files: list[Path]) -> dict:
    tot = {"files": len(files), "bytes": 0, "lines": 0, "code_lines": 0, "comment_lines": 0,
           "tokens": 0, "functions": 0, "cc_max": 0, "parse_errors": []}
    per = {}
    cc_sum = 0
    for p in files:
        m = file_metrics(p)
        per[str(p)] = m
        for k in ("bytes", "lines", "code_lines", "comment_lines", "tokens", "functions"):
            tot[k] += m[k]
        tot["cc_max"] = max(tot["cc_max"], m["cc_max"])
        cc_sum += sum(x["cc"] for x in m["_funcs"])
        if m["parse_error"]:
            tot["parse_errors"].append({"file": str(p), "error": m["parse_error"]})
    tot["cc_avg"] = round(cc_sum / tot["functions"], 2) if tot["functions"] else 0.0
    return {"totals": tot, "per_file": per}


# ---------------------------------------------------------------- risk scanning
SIDE_EFFECT_MODULES = {
    "network": {"requests", "httpx", "aiohttp", "urllib", "urllib3", "http", "socket",
                "websockets", "grpc", "paramiko", "smtplib", "ftplib"},
    "llm_api": {"openai", "anthropic", "google.generativeai", "cohere", "mistralai",
                "litellm", "langchain", "boto3", "botocore"},
    "process": {"subprocess", "multiprocessing", "pty"},
    "filesystem_destructive": set(),  # detected by call names below
    "windows": {"winreg", "_winreg", "win32api", "wmi", "pywintypes"},
}
DESTRUCTIVE_CALLS = re.compile(r"\b(os\.remove|os\.unlink|os\.rmdir|shutil\.rmtree|"
                               r"\.unlink\(|\.rmdir\(|os\.system|os\.popen)")
NONDETERMINISM = {"random", "secrets", "uuid", "time", "datetime"}
CONCURRENCY = {"asyncio", "threading", "concurrent", "trio", "anyio", "gevent"}
SECRET_PATTERNS = {
    "aws_access_key": re.compile(r"AKIA[0-9A-Z]{16}"),
    "openai_key": re.compile(r"sk-[A-Za-z0-9_\-]{20,}"),
    "anthropic_key": re.compile(r"sk-ant-[A-Za-z0-9_\-]{20,}"),
    "github_token": re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}"),
    "private_key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "assigned_secret": re.compile(r"(?i)\b(password|passwd|secret|api_?key|token|client_secret)"
                                  r"\s*=\s*['\"][^'\"\s]{8,}['\"]"),
    "guid_tenant_like": re.compile(r"(?i)tenant[_ ]?id\s*=\s*['\"][0-9a-f\-]{36}['\"]"),
}


def scan_risks(files: list[Path], root: Path | None = None) -> dict:
    found: dict[str, set] = {k: set() for k in SIDE_EFFECT_MODULES}
    nondet, conc = set(), set()
    destructive, secrets = [], []
    for p in files:
        text = p.read_text("utf-8", errors="replace")
        rel = str(p.relative_to(root)) if root and p.is_relative_to(root) else str(p)
        try:
            tree = ast.parse(text)
        except SyntaxError:
            tree = None
        mods = set()
        if tree:
            for n in ast.walk(tree):
                if isinstance(n, ast.Import):
                    mods.update(a.name for a in n.names)
                elif isinstance(n, ast.ImportFrom) and n.module and n.level == 0:
                    mods.add(n.module)
        for mod in mods:
            top = mod.split(".")[0]
            for cat, names in SIDE_EFFECT_MODULES.items():
                if mod in names or top in names:
                    found[cat].add(mod)
            if top in NONDETERMINISM:
                nondet.add(top)
            if top in CONCURRENCY:
                conc.add(top)
        for i, line in enumerate(text.splitlines(), 1):
            if DESTRUCTIVE_CALLS.search(line):
                destructive.append(f"{rel}:{i}")
            for kind, rx in SECRET_PATTERNS.items():
                if rx.search(line):
                    secrets.append({"where": f"{rel}:{i}", "kind": kind})  # value never echoed
    side = {k: sorted(v) for k, v in found.items() if v}
    if destructive:
        side["filesystem_destructive"] = destructive[:20]
    return {"side_effects": side, "needs_mocks": bool(side),
            "nondeterminism": sorted(nondet), "concurrency": sorted(conc),
            "secrets_flagged": secrets[:50]}
