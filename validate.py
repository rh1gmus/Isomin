#!/usr/bin/env python3
"""Isomin validate (language-neutral pipeline; Python today, adapters in iso_lang.py / lang_python.py).

Runs the same pytest harness against the ORIGINAL and the CANDIDATE trees, diffs every
captured observable, checks parse + lint delta + size delta, and optionally benchmarks.
Prints compact JSON with a verdict: PASS / FAIL / NO_EVIDENCE / HARNESS_UNSTABLE.

Usage:
  validate.py --orig DIR --cand DIR --harness TESTS_DIR
              [--bench pkg.mod:func --bench-args '[...]' --bench-runs 7 --bench-warmup 2]
              [--freeze-time 'YYYY-MM-DD HH:MM:SS' [--freeze-mode fixed|start]] [--project-root DIR]
              [--baseline-repeats 2] [--no-lint] [--no-cache] [--pytest-args "-k foo"] [--allow-surface-change] [--out FILE]

Module surface (static, no execution): a harness that only imports the function under test cannot see a deleted
public constant or a renamed parameter. validate therefore also compares the public surface of orig and cand: top-level
functions, classes (and their public methods), variables and `__init__` re-exports that are public (no leading underscore,
or named in `__all__`), parameter names/kinds/defaults, and literal constant values. A removed or changed item FAILs the
verdict; added names are only reported. `--allow-surface-change` downgrades it to a warning for a deliberate API change.

Run without --bench after each change batch; add --bench for the final validation.
The original's harness results are cached (keyed by a hash of orig + harness + args), so
per-batch runs only execute the candidate. Keep the harness OUTSIDE both trees.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shlex
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from iso_lang import Lang, _t, detect


def tree_hash(lang: Lang, *paths: Path, extra: str = "") -> str:
    h = hashlib.sha256(extra.encode())
    for base in paths:
        for p in lang.find_files([str(base)]) + sorted(base.rglob("*.json")) + sorted(base.rglob("*.yaml")):
            h.update(str(p.relative_to(base)).encode())
            h.update(p.read_bytes())
    return h.hexdigest()[:16]








def diff_obs(a: dict, b: dict, limit: int = 15) -> tuple[list, int]:
    diffs = []
    ta, tb = a["tests"], b["tests"]
    for nid in sorted(set(ta) - set(tb)):
        diffs.append({"test": nid, "what": "missing in candidate run"})
    for nid in sorted(set(tb) - set(ta)):
        diffs.append({"test": nid, "what": "only in candidate run"})
    for nid in sorted(set(ta) & set(tb)):
        x, y = ta[nid], tb[nid]
        for field in ("phases", "stdout", "stderr"):
            if x.get(field) != y.get(field):
                diffs.append({"test": nid, "what": field, "orig": _t(x.get(field)), "cand": _t(y.get(field))})
        ox, oy = x.get("observed", []), y.get("observed", [])
        if ox != oy:
            if len(ox) != len(oy):
                diffs.append({"test": nid, "what": "observe count",
                              "orig": len(ox), "cand": len(oy)})
            for (la, va), (lb, vb) in zip(ox, oy):
                if la != lb or va != vb:
                    diffs.append({"test": nid, "what": f"observed[{la}]", "orig": _t(va), "cand": _t(vb)})
                    break
    return diffs[:limit], len(diffs)


def summarize(run: dict) -> dict:
    outcomes = {}
    for t in run.get("tests", {}).values():
        o = t["phases"].get("call", t["phases"].get("setup", {})).get("outcome", "?")
        outcomes[o] = outcomes.get(o, 0) + 1
    n_obs = sum(len(t.get("observed", [])) for t in run.get("tests", {}).values())
    failing = sorted(k for k, t in run.get("tests", {}).items()
                     if t["phases"].get("call", t["phases"].get("setup", {})).get("outcome") in ("failed", "error"))
    return {"tests": len(run.get("tests", {})), "outcomes": outcomes, "observations": n_obs,
            "wall_s": run.get("wall_s")} | ({"failing": failing[:20]} if failing else {})






















def pct(a, b):
    return round(100 * (b - a) / a, 1) if a else None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--orig", required=True)
    ap.add_argument("--cand", required=True)
    ap.add_argument("--harness", required=True)
    ap.add_argument("--pytest-args", default="")
    ap.add_argument("--freeze-time", metavar="'YYYY-MM-DD HH:MM:SS'",
                    help="start the harness clock here (libfaketime; harness only, never the benchmark)")
    ap.add_argument("--freeze-mode", choices=("fixed", "start"), default="fixed",
                    help="fixed (default): time.time() never moves, so log timestamps are reproducible; "
                         "start: clock begins at --freeze-time and ticks (for code that needs time to pass)")
    ap.add_argument("--project-root", metavar="DIR",
                    help="orig project root; run each tree in a sandbox laid out like it (src/ = the tree "
                         "under test, tests/ = the harness copy, everything else symlinked)")
    ap.add_argument("--baseline-repeats", type=int, default=2,
                    help="run the original N times to detect a nondeterministic harness (cached after)")
    ap.add_argument("--bench")
    ap.add_argument("--bench-args", default="")
    ap.add_argument("--bench-runs", type=int, default=7)
    ap.add_argument("--bench-warmup", type=int, default=2)
    ap.add_argument("--no-lint", action="store_true")
    ap.add_argument("--allow-surface-change", action="store_true",
                    help="a removed or changed public name/signature/constant is a warning, not a FAIL (deliberate API change)")
    ap.add_argument("--no-cache", action="store_true")
    ap.add_argument("--cache-dir", default=".isomin_cache")
    ap.add_argument("--timeout", type=int, default=900)
    ap.add_argument("--out")
    a = ap.parse_args()

    t0 = time.perf_counter()
    orig, cand, harness = (Path(p).resolve() for p in (a.orig, a.cand, a.harness))
    pargs = shlex.split(a.pytest_args)
    proot = Path(a.project_root).resolve() if a.project_root else None
    out: dict = {"tool": "isomin/validate", "version": "0.1", "verdict": None, "reasons": []}
    if a.freeze_time:
        out["freeze_time"] = f"{a.freeze_time} ({a.freeze_mode})"
    if proot:
        out["project_root"] = str(proot)

    # 1. parse
    lang = detect(orig, cand)
    perr = lang.parse_check(cand)
    out["parse_errors"] = perr
    if perr:
        out["verdict"] = "FAIL"; out["reasons"].append("candidate does not parse")

    # 1b. public surface (static)
    if not perr:
        sd = lang.surface_diff(orig, cand)
        out["surface"] = {k: v[:12] for k, v in sd.items()} | {"counts": {k: len(v) for k, v in sd.items()}}
        if sd["removed"] or sd["changed"]:
            msg = f"public surface changed: {len(sd['removed'])} removed, {len(sd['changed'])} changed ({', '.join((sd['removed'] + sd['changed'])[:4])})"
            if a.allow_surface_change:
                out["reasons"].append("warning: " + msg)
            else:
                out["verdict"] = "FAIL"; out["reasons"].append(msg)

    # 2. harness: original (cached) and candidate
    if not perr:
        key = tree_hash(lang, orig, harness, extra=json.dumps([pargs, a.baseline_repeats, lang.runtime_tag,
                                                         a.freeze_time, a.freeze_mode, str(proot)]))
        cache = Path(a.cache_dir) / f"orig_{key}.json"
        base, cached = None, False
        if not a.no_cache and cache.exists():
            base, cached = json.loads(cache.read_text()), True
        else:
            runs = [lang.run_harness(orig, harness, pargs, a.timeout, a.freeze_time, proot, a.freeze_mode)
                    for _ in range(max(1, a.baseline_repeats))]
            bad = next((r for r in runs if "error" in r), None)
            if bad:
                out["verdict"] = "FAIL"; out["reasons"].append(f"baseline harness error: {bad['error']}")
                out["baseline_error"] = bad
            else:
                base = runs[0]
                unstable = []
                for r in runs[1:]:
                    d, n = diff_obs(runs[0], r)
                    if n:
                        unstable.extend(d)
                if unstable:
                    out["verdict"] = out["verdict"] or "HARNESS_UNSTABLE"
                    out["reasons"].append("original gives different results run-to-run; "
                                          "seed randomness / freeze time / fix ordering before trusting a PASS")
                    out["unstable_examples"] = unstable[:10]
                    base = None
                elif not a.no_cache:
                    cache.parent.mkdir(parents=True, exist_ok=True)
                    cache.write_text(json.dumps(base))
        if base is not None:
            out["baseline"] = summarize(base) | {"cached": cached}
            bad = sum(v for k, v in out["baseline"]["outcomes"].items() if k in ("failed", "error"))
            if bad:
                out["reasons"].append(
                    f"warning: {bad} test(s) fail on the ORIGINAL itself (the candidate is compared against them, so a "
                    "PASS says nothing about their coverage); with -x the run stops at the first, silently shrinking the harness")
            miss = sorted(n for n, t in base["tests"].items()
                          if any("CassetteMiss" in (ph.get("exc_type") or "") for ph in t["phases"].values()))
            passed = out["baseline"]["outcomes"].get("passed", 0)
            if not base["tests"]:
                out["verdict"] = out["verdict"] or "NO_EVIDENCE"; out["reasons"].append("harness collected 0 tests")
            elif miss:
                out["verdict"] = "FAIL"
                out["reasons"].append(f"baseline harness error: {len(miss)} test(s) hit a missing or stale cassette on the ORIGINAL "
                                      "(record it with record_fixtures.py or write it with make_cassette()); identical failures are not evidence")
                out["baseline_cassette_misses"] = miss[:10]
            elif passed == 0:
                out["verdict"] = out["verdict"] or "NO_EVIDENCE"
                out["reasons"].append("every test fails on the ORIGINAL: the candidate would only be compared against identical failures")
            else:
                cr = lang.run_harness(cand, harness, pargs, a.timeout, a.freeze_time, proot, a.freeze_mode)
                if "error" in cr and "tests" not in cr:
                    out["verdict"] = "FAIL"; out["reasons"].append(f"candidate harness error: {cr['error']}")
                    out["candidate_error"] = {k: cr.get(k) for k in ("error", "pytest_exit", "tail")}
                else:
                    out["candidate"] = summarize(cr)
                    diffs, n = diff_obs(base, cr)
                    out["behavior_diffs_total"] = n
                    out["behavior_diffs"] = diffs
                    if n:
                        out["verdict"] = "FAIL"; out["reasons"].append(f"{n} behavioral difference(s)")
                    if out["baseline"]["observations"] == 0:
                        out["reasons"].append("warning: no observe() calls; only outcomes/stdout/exceptions compared")

    # 3. lint delta
    if not a.no_lint:
        lint = lang.lint_counts(orig, cand)
        if lint is None:
            out["lint"] = "skipped (ruff not found)"
        else:
            lo, lc = lint
            new = {k: lc.get(k, 0) - lo.get(k, 0) for k in lc if lc.get(k, 0) > lo.get(k, 0)}
            fixed = {k: lo[k] - lc.get(k, 0) for k in lo if lo[k] > lc.get(k, 0)}
            out["lint"] = {"orig_total": sum(lo.values()), "cand_total": sum(lc.values()),
                           "new_by_rule": new, "resolved_by_rule": fixed}
            if new:
                out["verdict"] = out["verdict"] or "FAIL"
                out["reasons"].append(f"new lint warnings: {new}")

    # 4. size delta
    so, sc = lang.metrics(orig), lang.metrics(cand)
    out["size"] = {k: {"orig": so[k], "cand": sc[k], "pct": pct(so[k], sc[k])}
                   for k in ("bytes", "lines", "code_lines", "tokens", "cc_max")}

    # 5. benchmark (final validation only)
    if a.bench and out["verdict"] in (None, "PASS"):
        bo = lang.bench(orig, a.bench, a.bench_args, a.bench_runs, a.bench_warmup, a.timeout)
        bc = lang.bench(cand, a.bench, a.bench_args, a.bench_runs, a.bench_warmup, a.timeout)
        b = {"entry": a.bench, "orig": bo, "cand": bc}
        if "error" not in bo and "error" not in bc:
            b["median_pct"] = pct(bo["median_s"], bc["median_s"])
            b["peak_alloc_pct"] = pct(bo["peak_alloc_bytes"], bc["peak_alloc_bytes"])
            noise = max(bo["stdev_s"], bc["stdev_s"])
            b["within_noise"] = abs(bc["median_s"] - bo["median_s"]) <= 2 * noise
            # The only speed claim the report may make. A gain inside the noise band is "no measurable change".
            b["claim"] = ("no measurable change" if b["within_noise"]
                          else "faster" if bc["median_s"] < bo["median_s"] else "SLOWER")
            if b["claim"] == "SLOWER":
                out["reasons"].append(f"warning: candidate is slower on the benchmark ({b['median_pct']}%)")
            elif b["claim"] == "no measurable change":
                out["reasons"].append("note: benchmark gain is inside noise; do not claim a speedup from this entry")
        out["bench"] = b
    elif a.bench:
        out["bench"] = "skipped (verdict already failing)"

    if out["verdict"] is None:
        out["verdict"] = "PASS"
    out["validate_wall_s"] = round(time.perf_counter() - t0, 3)
    js = json.dumps(out, indent=1)
    if a.out:
        Path(a.out).write_text(js)
    print(js)
    return 0 if out["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
