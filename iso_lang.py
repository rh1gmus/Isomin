"""Language adapter seam for validate.py (stdlib only).

validate.py runs one fixed pipeline: parse check, public-surface diff, harness on orig then cand, lint delta, size delta,
benchmark. Everything language-specific sits behind `Lang`; the JSON verdict contract and the observation diff
(`validate.diff_obs`) are shared. A new language adds one `Lang` subclass and registers it in `detect`.
"""
from __future__ import annotations

import json
from pathlib import Path

TRUNC = 240


def _t(s, n=TRUNC):
    s = s if isinstance(s, str) else json.dumps(s, default=str)
    return s if len(s) <= n else s[:n] + f"...(+{len(s) - n} chars)"


class Lang:
    name = ""
    suffixes: tuple[str, ...] = ()
    runtime_tag = ""  # goes into the baseline cache key: a runtime change must not reuse a cached baseline

    def find_files(self, paths: list[str]) -> list[Path]:
        raise NotImplementedError

    def parse_check(self, target: Path) -> list:
        """Syntax errors in the tree, as 'file:line: message' strings (empty list = parses)."""
        raise NotImplementedError

    def surface_diff(self, orig: Path, cand: Path) -> dict:
        """{'removed': [...], 'changed': [...], 'added': [...]} public names between the trees (static)."""
        raise NotImplementedError

    def run_harness(self, target: Path, harness: Path, args: list[str], timeout: int, freeze: str | None = None,
                    project_root: Path | None = None, freeze_mode: str = "fixed") -> dict:
        """Run the harness against `target`; return the observation JSON (see validate.diff_obs) or {'error': ...}."""
        raise NotImplementedError

    def lint_counts(self, orig: Path, cand: Path) -> tuple[dict, dict] | None:
        """(orig, cand) finding counts by rule, or None when the linter is not available."""
        raise NotImplementedError

    def metrics(self, tree: Path) -> dict:
        """Totals for the size delta: bytes, lines, code_lines, tokens, cc_max."""
        raise NotImplementedError

    def bench(self, target: Path, entry: str, args_json: str, runs: int, warm: int, timeout: int) -> dict:
        raise NotImplementedError


def detect(*trees: Path) -> Lang:
    """Pick the adapter from file suffixes under the given trees (Python today)."""
    from lang_python import PythonLang
    langs = [PythonLang()]
    for lang in langs:
        for t in trees:
            files = [t] if t.is_file() else [p for s in lang.suffixes for p in t.rglob("*" + s)]
            if any(p.suffix in lang.suffixes for p in files):
                return lang
    return langs[0]
