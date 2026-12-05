#!/usr/bin/env python3
"""Isomin triage (Python targets).

Static metrics, risk scan, optional profile of an entry point, hotspot ranking, and a
recommended mode. Prints compact JSON to stdout; add --full for per-file/per-function detail.

Usage:
  triage.py PATH [PATH ...] [--root DIR]
            [--entry pkg.mod:func --entry-args '[1, 2]' | --entry script.py --script-args '...']
            [--usage rare|regular|hot] [--hot-pct 80] [--mocked] [--full] [--out FILE]

Profiling runs the entry in a subprocess with the network guard on (non-loopback sockets
raise). If the scan finds side-effect imports, profiling is skipped unless --mocked is
passed, meaning the entry you gave is a mocked harness/bench wrapper, not the real thing.
"""
from __future__ import annotations

import argparse
import json
import os
import pstats
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from iso_common import NETWORK_GUARD, aggregate, clean_env, find_py_files, scan_risks

PROFILE_RUNNER = NETWORK_GUARD + r'''
import cProfile, importlib, json, runpy, sys, time
entry, args_json, stats_path, script_args = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:]
prof = cProfile.Profile()
t0 = time.perf_counter()
err = None
try:
    if entry.endswith(".py"):
        sys.argv = [entry] + script_args
        prof.enable()
        try:
            runpy.run_path(entry, run_name="__main__")
        except SystemExit:
            pass
        finally:
            prof.disable()
    else:
        mod, _, fn = entry.partition(":")
        f = getattr(importlib.import_module(mod), fn)
        a = json.loads(args_json) if args_json else []
        prof.enable()
        try:
            r = f(**a) if isinstance(a, dict) else f(*a)
            if hasattr(r, "__next__"):
                for _ in r:
                    pass
        finally:
            prof.disable()
except BaseException as e:
    err = f"{type(e).__name__}: {e}"
wall = time.perf_counter() - t0
prof.dump_stats(stats_path)
print(json.dumps({"wall_s": wall, "error": err}))
'''


def profile(entry: str, entry_args: str, script_args: list[str], root: Path,
            files: list[Path], hot_pct: float, timeout: int) -> dict:
    with tempfile.TemporaryDirectory() as td:
        runner = Path(td, "iso_profile_runner.py")
        runner.write_text(PROFILE_RUNNER)
        stats_path = Path(td, "prof.out")
        env = clean_env(PYTHONPATH=str(root) + os.pathsep + os.environ.get("PYTHONPATH", ""),
                        PYTHONHASHSEED="0", PYTHONDONTWRITEBYTECODE="1")
        t0 = time.perf_counter()
        try:
            cp = subprocess.run([sys.executable, str(runner), entry, entry_args or "",
                                 str(stats_path), *script_args],
                                cwd=root, env=env, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return {"status": "timeout", "timeout_s": timeout}
        if not stats_path.exists():
            return {"status": "error", "stderr_tail": cp.stderr[-800:]}
        try:
            meta = json.loads(cp.stdout.strip().splitlines()[-1])
        except Exception:
            meta = {"wall_s": time.perf_counter() - t0, "error": None}
        st = pstats.Stats(str(stats_path)).stats  # {(file,line,func): (cc,nc,tt,ct,callers)}

    targets = {str(p) for p in files}
    rows = []
    for (fname, line, func), (cc, nc, tt, ct, _) in st.items():
        try:
            fpath = str(Path(fname).resolve())
        except Exception:
            continue
        if fpath in targets:
            rel = os.path.relpath(fpath, root)
            rows.append({"func": func, "where": f"{rel}:{line}", "ncalls": nc,
                         "tottime_s": round(tt, 6), "cumtime_s": round(ct, 6)})
    total_tt = sum(r["tottime_s"] for r in rows) or 1e-12
    all_tt = sum(v[2] for v in st.values()) or 1e-12
    rows.sort(key=lambda r: r["tottime_s"], reverse=True)
    # Profile first, pick the module second: self-time per file, so the target is the file that
    # actually costs something (a module that looks complex is often cold).
    by_file: dict[str, float] = {}
    for r in rows:
        f = r["where"].rsplit(":", 1)[0]
        by_file[f] = by_file.get(f, 0.0) + r["tottime_s"]
    modules = [{"file": f, "pct_of_project": round(100 * t / total_tt, 1),
                "pct_of_runtime": round(100 * t / all_tt, 1), "tottime_s": round(t, 6)}
               for f, t in sorted(by_file.items(), key=lambda kv: kv[1], reverse=True)]
    hot, acc = [], 0.0
    for r in rows:
        if acc >= hot_pct / 100:
            break
        r["pct_of_project"] = round(100 * r["tottime_s"] / total_tt, 1)
        acc += r["tottime_s"] / total_tt
        hot.append(r)
    return {"status": "ok" if not meta.get("error") else "ran_with_error",
            "entry_error": meta.get("error"),
            "wall_s": round(meta["wall_s"], 4),
            "project_share_of_runtime_pct": round(100 * total_tt / all_tt, 1),
            "project_functions_seen": len(rows),
            "hotspot_count": len(hot), "hot_pct_target": hot_pct,
            "hotspots": hot[:15],
            "modules": modules[:12],
            "cold_functions_seen": max(0, len(rows) - len(hot))}


def recommend(totals: dict, prof: dict | None, usage: str) -> dict:
    reasons, mode = [], "optimized"
    big = totals["code_lines"] > 1500 or totals["files"] > 10
    if prof and prof.get("status") in ("ok", "ran_with_error"):
        wall = prof["wall_s"]
        hs = prof.get("hotspots", [])
        top3 = sum(h["pct_of_project"] for h in hs[:3])
        share = prof.get("project_share_of_runtime_pct", 100)
        if share < 30:
            reasons.append(f"only {share}% of runtime is in project code (rest is stdlib/deps/IO); "
                           "gains limited unless calls into deps can be reduced")
        if usage == "hot":
            mode = "optimized"; reasons.append("marked hot path")
        elif usage == "rare":
            if wall < 1.0:
                mode = "analyze-only"; reasons.append(f"rarely run and already fast ({wall}s)")
            else:
                mode = "quick"; reasons.append(f"rarely run; limit to top hotspots (top 3 = {top3:.0f}%)")
        else:
            if wall < 0.25:
                mode = "quick"; reasons.append(f"already fast ({wall}s); small upside")
            else:
                reasons.append(f"regular use, {wall}s runtime")
            if top3 >= 60:
                reasons.append(f"runtime concentrated: top 3 functions = {top3:.0f}% of project time")
    else:
        if usage == "rare":
            mode = "quick"; reasons.append("rarely run; no profile available")
        else:
            reasons.append("no profile available; size-led pass, hotspot rule can't be applied")
    mods = (prof or {}).get("modules") or []
    if big and mods:
        top = mods[0]
        cold = [m["file"] for m in mods if m["pct_of_project"] < 2.0]
        reasons.append(f"large target: one module at a time, start with {top['file']} "
                       f"({top['pct_of_project']}% of project time, {top['pct_of_runtime']}% of runtime)")
        if cold:
            reasons.append(f"cold (<2% of project time), leave alone: {', '.join(cold[:6])}")
    elif big and mode == "optimized":
        reasons.append("large target: process one module at a time")
    return {"mode": mode, "module_at_a_time": big, "reasons": reasons}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--root", help="import root / cwd for profiling (default: first dir path or its parent)")
    ap.add_argument("--entry", help="pkg.mod:func or path/to/script.py")
    ap.add_argument("--entry-args", default="", help="JSON list or dict for pkg.mod:func")
    ap.add_argument("--script-args", nargs=argparse.REMAINDER, default=[])
    ap.add_argument("--usage", choices=["rare", "regular", "hot"], default="regular")
    ap.add_argument("--hot-pct", type=float, default=80.0)
    ap.add_argument("--mocked", action="store_true",
                    help="entry is a mocked wrapper; allow profiling despite side-effect imports")
    ap.add_argument("--timeout", type=int, default=300)
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--out")
    a = ap.parse_args()

    t0 = time.perf_counter()
    first = Path(a.paths[0]).resolve()
    root = Path(a.root).resolve() if a.root else (first if first.is_dir() else first.parent)
    files = find_py_files(a.paths)
    if not files:
        print(json.dumps({"error": "no .py files found"})); return 2
    agg = aggregate(files)
    risks = scan_risks(files, root)

    prof = None
    if a.entry:
        if risks["needs_mocks"] and not a.mocked:
            prof = {"status": "skipped",
                    "reason": "side-effect imports found; pass --mocked with an entry that uses mocks/fixtures"}
        else:
            prof = profile(a.entry, a.entry_args, a.script_args, root, files, a.hot_pct, a.timeout)

    out = {"tool": "isomin/triage", "version": "0.1", "root": str(root),
           "metrics": agg["totals"], "risks": risks, "profile": prof,
           "recommendation": recommend(agg["totals"], prof, a.usage),
           "triage_wall_s": None}
    # Complexity hot list is cheap and useful even without a profile
    funcs = [{"where": f"{os.path.relpath(p, root)}:{f['line']}", "func": f["name"], "cc": f["cc"]}
             for p, m in agg["per_file"].items() for f in m["_funcs"]]
    out["most_complex"] = sorted(funcs, key=lambda x: x["cc"], reverse=True)[:10]
    if a.full:
        out["per_file"] = {os.path.relpath(p, root): {k: v for k, v in m.items() if k != "_funcs"}
                           | {"functions_detail": m["_funcs"]} for p, m in agg["per_file"].items()}
    out["triage_wall_s"] = round(time.perf_counter() - t0, 3)
    js = json.dumps(out, indent=1)
    if a.out:
        Path(a.out).write_text(js)
    print(js)
    return 0


if __name__ == "__main__":
    sys.exit(main())
