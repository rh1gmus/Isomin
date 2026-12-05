#!/usr/bin/env python3
"""Isomin before/after report generator. Stdlib only, idempotent, no project-specific text.

    python3 -I make_report.py --dir RUNDIR [--out RUNDIR/site]

RUNDIR holds:  report.json (all text, see example/), results/{micro,ingest,api}.jsonl,
results/env.json [env_end.json, profile.json], and the diff file named in report.json.
Missing benchmark files simply drop their section.

Automatic parts (nothing typed that the data can supply):
  report.json "auto_evidence": {"validate": [{"label","file"}], "mutants": [...], "diffcheck": [...]} with the
    JSON that validate.py / mutants.py / diffcheck.py wrote (copied under RUNDIR/evidence/). Test counts, recorded
    values, behavior diffs, mutation scores and generated-input counts are computed from them and fill the
    {tests} {observations} {behavior_diffs} {diff_inputs} {mut_tested} {mut_killed} placeholders. Any validate
    or diffcheck result that is not PASS puts a "not proven equivalent" banner at the top of the page.
  report.json "extra_sections": further sections after the API one (startup, replay, module coverage, ...) made of
    blocks: bars (computed from results/<source>.jsonl rows {"version","row","value"}), table, list, text.
Missing benchmark files simply drop their section. Same inputs give byte-identical output
(no clock, no git, no network; bootstrap is seeded; the page date comes from env.json).
"""
import argparse
import html
import itertools
import json
import random
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
MINUS = "−"
W = 760

ap = argparse.ArgumentParser()
ap.add_argument("--dir", required=True)
ap.add_argument("--out")
args = ap.parse_args()
D = Path(args.dir)
RES = D / "results"
OUT = Path(args.out) if args.out else D / "site"
cfg = json.loads((D / "report.json").read_text())


def jl(name):
    p = RES / name
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()] if p.exists() else []


def jf(name):
    p = RES / name
    return json.loads(p.read_text()) if p.exists() else {}


ingest, micro, api = jl("ingest.jsonl"), jl("micro.jsonl"), jl("api.jsonl")
env, env_end, prof = jf("env.json"), jf("env_end.json"), jf("profile.json") or None
VA, VB = cfg["versions"]["a"], cfg["versions"]["b"]
KA, KB = VA["key"], VB["key"]


class Safe(dict):
    def __missing__(self, k):
        return "{" + k + "}"


def fill(text, vals):
    return text.format_map(Safe(vals))


def esc(s):
    return html.escape(str(s), quote=True)


def pct(x, d=1):
    if abs(x) < 0.5 * 10 ** -d:
        return "±0." + "0" * d + "%"
    return (MINUS if x < 0 else "+") + f"{abs(x):.{d}f}%"


# ------------------------------------------------------------------ stats
def boot_ci(vals, n=10000, seed=7):
    rnd = random.Random(seed)
    meds = sorted(statistics.median(rnd.choices(vals, k=len(vals))) for _ in range(n))
    return meds[int(0.025 * n)], meds[int(0.975 * n)]


def signflip_p(diffs):
    obs = abs(sum(diffs))
    ge = total = 0
    for signs in itertools.product((1, -1), repeat=len(diffs)):
        total += 1
        ge += abs(sum(s * d for s, d in zip(signs, diffs))) >= obs - 1e-12
    return ge / total


def paired(rows, key, getter):
    by = {}
    for r in rows:
        by.setdefault(r[key], {})[r["version"]] = getter(r)
    pairs = [(v[KA], v[KB]) for _, v in sorted(by.items()) if KA in v and KB in v]
    a, b = [p[0] for p in pairs], [p[1] for p in pairs]
    return a, b, [(y - x) / x * 100 for x, y in pairs]


def stat(a, b, d):
    lo, hi = boot_ci(d)
    return dict(a=a, b=b, d=d, ma=statistics.median(a), mb=statistics.median(b), med=statistics.median(d),
                lo=lo, hi=hi, p=signflip_p(d))


ing = {m: stat(*paired(ingest, "pair", lambda r, m=m: r[m])) for m in ("cpu_s", "wall_s")} if ingest else {}
BENCHES = [k for k, v in (micro[0] if micro else {}).items() if isinstance(v, dict) and "median_us" in v]
mic = {b: stat(*paired(micro, "pair", lambda r, b=b: r[b]["median_us"])) for b in BENCHES}
corpus = micro[0].get("_corpus", {}) if micro else {}
ENDPOINTS = list(api[0]["results"]) if api else []
apis = {}
for e in ENDPOINTS:
    out = {}
    for m in ("rps", "p95_ms"):
        rows = [dict(round=r["round"], version=r["version"], v=r["results"][e][m]) for r in api]
        a, b, d = paired(rows, "round", lambda r: r["v"])
        out[m] = dict(a=a, b=b, d=d, ma=statistics.median(a), mb=statistics.median(b), med=statistics.median(d), lo=min(d), hi=max(d))
    out["errors"] = sum(r["results"][e]["errors"] for r in api)
    apis[e] = out

digests = {r["db_digest"] for r in ingest if "db_digest" in r}
n_runs = len(ingest)
n_items = next(iter({r["items_in_db"] for r in ingest}), None) if ingest else None
n_items_s = f"{n_items:,}" if n_items else "?"
rss = {v: statistics.median([r["peak_rss_mb"] for r in ingest if r["version"] == v and "peak_rss_mb" in r] or [0]) for v in (KA, KB)}
n_api_rounds = len({r["round"] for r in api})

cpu = ing.get("cpu_s")
ci_zero = bool(cpu) and cpu["lo"] <= 0 <= cpu["hi"]
pm = mic.get(cfg.get("primary_micro", ""))
share = expected = None
if prof and pm:
    share = prof["groups"].get(cfg.get("primary_profile_group", ""), 0) / prof["profiled_total_s"] * 100
    expected = abs(share * pm["med"] / 100)
e2e_verdict = ""
if cpu:
    iv = f"median {pct(cpu['med'], 2)}, 95% interval {pct(cpu['lo'], 2)} to {pct(cpu['hi'], 2)}"
    e2e_verdict = (f"no measurable change end to end ({iv}, p = {cpu['p']:.2f})" if ci_zero else
                   f"a measurable end-to-end change ({iv}, p = {cpu['p']:.3f})")
api_med = max([abs(apis[e]["rps"]["med"]) for e in ENDPOINTS] + [0])
api_swing = max([max(abs(apis[e]["rps"]["lo"]), abs(apis[e]["rps"]["hi"])) for e in ENDPOINTS] + [0])
api_errs = sum(apis[e]["errors"] for e in ENDPOINTS)

V = dict(n_runs=n_runs, n_items=n_items_s, digests=len(digests), pairs=len(cpu["a"]) if cpu else 0,
         micro_runs=len(micro) // 2, api_rounds=n_api_rounds, e2e_verdict=e2e_verdict,
         e2e_median=pct(cpu["med"], 2) if cpu else "", other_containers=env.get("running_containers", "other"),
         primary_gain=f"{abs(pm['med']):.1f}%" if pm else "", primary_share=f"about {share:.0f}%" if share is not None else "a small share",
         expected=f"about {expected:.2f}%" if expected is not None else "a fraction of a percent", **corpus)


# ------------------------------------------------------------------ automatic evidence
def jfile(rel):
    p = D / rel
    return json.loads(p.read_text()) if p.exists() else None


AE = cfg.get("auto_evidence", {})
ev_val = [(e, jfile(e["file"])) for e in AE.get("validate", [])]
ev_mut = [(e, jfile(e["file"])) for e in AE.get("mutants", [])]
ev_dif = [(e, jfile(e["file"])) for e in AE.get("diffcheck", [])]
ev_val, ev_mut, ev_dif = ([(e, d) for e, d in grp if d] for grp in (ev_val, ev_mut, ev_dif))
ev_problems = [f"{e['label']}: validate verdict {d.get('verdict')}" for e, d in ev_val if d.get("verdict") != "PASS"]
ev_problems += [f"{e['label']}: diffcheck verdict {d.get('verdict')}" for e, d in ev_dif if d.get("verdict") != "PASS"]
ev_problems += [f"{e['label']}: mutation run {d.get('verdict', 'ERROR')}" for e, d in ev_mut if d.get("verdict") == "ERROR"]
V.update(
    tests=f"{max([d['baseline']['tests'] for _, d in ev_val] or [0]):,}",
    observations=f"{sum(d['baseline']['observations'] for _, d in ev_val):,}",
    behavior_diffs=sum(d.get("behavior_diffs_total", 0) for _, d in ev_val) + sum(d["verdict"] == "FAIL" for _, d in ev_dif),
    diff_inputs=f"{sum(min(d['observations'].values()) for _, d in ev_dif):,}",
    mut_tested=sum(d.get("tested", 0) for _, d in ev_mut), mut_killed=sum(d.get("killed", 0) for _, d in ev_mut),
)

# ------------------------------------------------------------------ svg helpers
def rbar(x, y, w, h, r=4):
    if w <= 0:
        return ""
    r = min(r, w, h / 2)
    return (f"M{x:.1f},{y:.1f}h{w - r:.1f}a{r},{r} 0 0 1 {r},{r}v{h - 2 * r:.1f}a{r},{r} 0 0 1 {-r},{r}h{-(w - r):.1f}z")


def nice_max(v):
    for mag in (0.01, 0.1, 1, 10, 100, 1000, 10000, 100000):
        for step in (1, 2, 2.5, 5):
            if step * mag >= v:
                return step * mag
    return v


def ticks(hi, n=4):
    return [round(hi / n * i, 6) for i in range(n + 1)]


def svg(inner, h, label):
    return f'<svg class="chart" viewBox="0 0 {W} {h}" role="img" aria-label="{esc(label)}" xmlns="http://www.w3.org/2000/svg">{inner}</svg>'


def tip(t):
    return f'data-tip="{esc(t)}" tabindex="0"'


def table(headers, rows, cls=""):
    th = "".join(f"<th>{h}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f'<div class="tablewrap"><table class="{cls}"><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table></div>'


def tableview(headers, rows):
    return f'<details class="tv"><summary>Table view</summary>{table(headers, rows, "num")}</details>'


def legend():
    return (f'<div class="legend" aria-label="Legend"><span><i class="key k1"></i>{esc(VA["label"])} (<code>{esc(VA["commit"])}</code>)</span>'
            f'<span><i class="key k2"></i>{esc(VB["label"])} (<code>{esc(VB["commit"])}</code>)</span></div>')


def chart_rows(rows, unit, label, tip_unit=None, hmax_pad=1.12):
    """Grouped horizontal bars, version A over version B per row. rows: dicts name, ma, mb, med, n, flat."""
    left, right, top, rh = 250, 100, 14, 52
    hmax = nice_max(max(max(r["ma"], r["mb"]) for r in rows) * hmax_pad)
    pw = W - left - right
    h = top + rh * len(rows) + 34
    sx = lambda v: left + v / hmax * pw
    s = []
    for t in ticks(hmax, 5):
        s.append(f'<line class="grid" x1="{sx(t):.1f}" y1="{top - 4}" x2="{sx(t):.1f}" y2="{h - 28}"/>'
                 f'<text class="tick" x="{sx(t):.1f}" y="{h - 12}" text-anchor="middle">{t:g}</text>')
    s.append(f'<text class="axt" x="{left + pw / 2:.1f}" y="{h}" text-anchor="middle">{esc(unit)} (lower is better)</text>')
    s.append(f'<line class="axis" x1="{left}" y1="{top - 4}" x2="{left}" y2="{h - 28}"/>')
    s.append(f'<text class="axt" x="{W - 6}" y="{top - 2}" text-anchor="end">change</text>')
    for i, m in enumerate(rows):
        y = top + i * rh + 8
        s.append(f'<text class="rowlab" x="{left - 12}" y="{y + 16:.1f}" text-anchor="end">{esc(m["name"])}</text>')
        for j, (lab, val, cls) in enumerate(((VA["label"], m["ma"], "b1"), (VB["label"], m["mb"], "b2"))):
            yy = y + j * 16
            t = f"{m['name']}: {lab} {val:.2f} {tip_unit or unit} (median of {m['n']} runs)"
            s.append(f'<path class="mark {cls}" d="{rbar(left, yy, sx(val) - left, 14)}" {tip(t)}/>'
                     f'<text class="vlab" x="{sx(val) + 7:.1f}" y="{yy + 11:.1f}">{val:.1f}</text>')
        good = m["med"] < -2 and not m.get("flat")
        text = "no change" if m.get("flat") or abs(m["med"]) < 2 else ("▼ " if good else "▲ ") + pct(m["med"])
        s.append(f'<text class="{"dgood" if good else "dflat"}" x="{W - 6}" y="{y + 20:.1f}" text-anchor="end">{esc(text)}</text>')
    return svg("".join(s), h, label)


def chart_micro():
    rows = [dict(name=b, ma=mic[b]["ma"], mb=mic[b]["mb"], med=mic[b]["med"], n=len(mic[b]["a"])) for b in BENCHES]
    return chart_rows(rows, "microseconds per operation", "Cost per operation, original versus optimized", tip_unit="µs/op")


def chart_strips():
    d = cpu
    vals = d["a"] + d["b"]
    lo, hi = min(vals), max(vals)
    pad = (hi - lo) * 0.25 or 0.5
    lo, hi = lo - pad, hi + pad
    left, right, top, h = 120, 30, 16, 150
    pw = W - left - right
    sx = lambda v: left + (v - lo) / (hi - lo) * pw
    s = []
    for t in ticks(hi - lo, 5):
        s.append(f'<line class="grid" x1="{sx(lo + t):.1f}" y1="{top}" x2="{sx(lo + t):.1f}" y2="{h - 38}"/>'
                 f'<text class="tick" x="{sx(lo + t):.1f}" y="{h - 22}" text-anchor="middle">{lo + t:.2f}</text>')
    s.append(f'<text class="axt" x="{left + pw / 2:.1f}" y="{h - 4}" text-anchor="middle">CPU seconds per {esc(fill(cfg["e2e"]["unit"], V))} (lower is better)</text>')
    for i, (lab, key, cls) in enumerate(((VA["label"], "a", "b1"), (VB["label"], "b", "b2"))):
        y = top + 22 + i * 42
        s.append(f'<text class="rowlab" x="{left - 12}" y="{y + 4}" text-anchor="end">{esc(lab)}</text>'
                 f'<line class="axis" x1="{left}" y1="{y}" x2="{W - right}" y2="{y}"/>')
        for k, v in enumerate(d[key]):
            s.append(f'<circle class="dot {cls}" cx="{sx(v):.1f}" cy="{y}" r="5" {tip(f"{lab}, pair {k + 1}: {v:.3f} CPU s")}/>')
        m = statistics.median(d[key])
        s.append(f'<line class="med" x1="{sx(m):.1f}" y1="{y - 15}" x2="{sx(m):.1f}" y2="{y + 15}"/>'
                 f'<text class="vlab" x="{sx(m):.1f}" y="{y - 19}" text-anchor="middle">median {m:.2f}s</text>')
    return svg("".join(s), h, "Per-trial CPU seconds, original versus optimized")


def chart_pairs():
    d = cpu
    ext = max(abs(min(d["d"])), abs(max(d["d"])), abs(d["lo"]), abs(d["hi"]), 1.0) * 1.25
    left, right, top, h = 120, 30, 14, 118
    pw = W - left - right
    sx = lambda v: left + (v + ext) / (2 * ext) * pw
    s = []
    for t in ticks(2 * ext, 4):
        v = t - ext
        s.append(f'<line class="grid" x1="{sx(v):.1f}" y1="{top}" x2="{sx(v):.1f}" y2="{h - 36}"/>'
                 f'<text class="tick" x="{sx(v):.1f}" y="{h - 20}" text-anchor="middle">{(MINUS if v < -0.05 else "") + f"{abs(v):.1f}"}%</text>')
    s.append(f'<text class="axt" x="{left + pw / 2:.1f}" y="{h - 3}" text-anchor="middle">paired change in CPU time, optimized vs original (left of zero = faster)</text>')
    y = top + 34
    s.append(f'<rect class="ci" x="{sx(d["lo"]):.1f}" y="{y - 14}" width="{max(2, sx(d["hi"]) - sx(d["lo"])):.1f}" height="28" rx="4"/>'
             f'<line class="zero" x1="{sx(0):.1f}" y1="{top}" x2="{sx(0):.1f}" y2="{h - 36}"/>'
             f'<text class="rowlab" x="{left - 12}" y="{y + 4}" text-anchor="end">Per pair</text>')
    for k, v in enumerate(d["d"]):
        s.append(f'<circle class="dot b3" cx="{sx(v):.1f}" cy="{y}" r="5" {tip(f"pair {k + 1}: {pct(v, 2)} CPU time")}/>')
    s.append(f'<line class="med" x1="{sx(d["med"]):.1f}" y1="{y - 18}" x2="{sx(d["med"]):.1f}" y2="{y + 18}"/>')
    return svg("".join(s), h, "Paired difference in CPU time with 95 percent interval")


def chart_api():
    ext = max([abs(apis[e]["rps"][k]) for e in ENDPOINTS for k in ("lo", "hi")] + [3]) * 1.25
    left, right, top, rh = 170, 30, 14, 40
    pw = W - left - right
    h = top + rh * len(ENDPOINTS) + 40
    sx = lambda v: left + (v + ext) / (2 * ext) * pw
    s = []
    for t in ticks(2 * ext, 4):
        v = t - ext
        s.append(f'<line class="grid" x1="{sx(v):.1f}" y1="{top - 4}" x2="{sx(v):.1f}" y2="{h - 36}"/>'
                 f'<text class="tick" x="{sx(v):.1f}" y="{h - 20}" text-anchor="middle">{(MINUS if v < -0.5 else "") + f"{abs(v):.0f}"}%</text>')
    s.append(f'<text class="axt" x="{left + pw / 2:.1f}" y="{h - 3}" text-anchor="middle">change in requests per second, optimized vs original (range over {n_api_rounds} rounds)</text>')
    s.append(f'<line class="zero" x1="{sx(0):.1f}" y1="{top - 4}" x2="{sx(0):.1f}" y2="{h - 36}"/>')
    for i, e in enumerate(ENDPOINTS):
        y = top + i * rh + 16
        a = apis[e]["rps"]
        t = f"{e}: median {pct(a['med'])} (range {pct(a['lo'])} to {pct(a['hi'])})"
        s.append(f'<text class="rowlab" x="{left - 12}" y="{y + 4}" text-anchor="end">{esc(e)}</text>'
                 f'<line class="range" x1="{sx(a["lo"]):.1f}" y1="{y}" x2="{sx(a["hi"]):.1f}" y2="{y}"/>'
                 f'<circle class="dot b3" cx="{sx(a["med"]):.1f}" cy="{y}" r="5" {tip(t)}/>')
    return svg("".join(s), h, "Change in API throughput per endpoint")


def chart_share():
    total = prof["profiled_total_s"]
    groups = list(prof["groups"].items())
    parents = [g for g in groups if not g[0].startswith("  ")]
    kids = sorted([g for g in groups if g[0].startswith("  ")], key=lambda kv: -kv[1])
    order = []
    for p in sorted(parents, key=lambda kv: -kv[1]):
        order.append((p[0], p[1], False))
        if p[0] == cfg.get("primary_profile_group"):
            order += [(k[0].strip(), k[1], True) for k in kids]
    left, right, top, rh = 250, 70, 10, 34
    pw = W - left - right
    h = top + rh * len(order) + 12
    hmax = nice_max(max(v for _, v, _ in order) / total * 100 * 1.1)
    sx = lambda p: left + p / hmax * pw
    s = [f'<line class="grid" x1="{sx(t):.1f}" y1="{top}" x2="{sx(t):.1f}" y2="{h - 12}"/>' for t in ticks(hmax, 4)]
    s.append(f'<line class="axis" x1="{left}" y1="{top}" x2="{left}" y2="{h - 12}"/>')
    for i, (name, v, kid) in enumerate(order):
        y = top + i * rh + 8
        sh = v / total * 100
        cls = "b2" if name.startswith(tuple(cfg.get("touched_profile_prefixes", []))) else "bm"
        s.append(f'<text class="rowlab" x="{left - 12}" y="{y + 12}" text-anchor="end">{esc(("↳ " if kid else "") + name)}</text>'
                 f'<path class="mark {cls}" d="{rbar(left, y, sx(sh) - left, 16)}" {tip(f"{name}: {sh:.1f}% of profiled CPU ({v:.2f}s)")}/>'
                 f'<text class="vlab" x="{sx(sh) + 7:.1f}" y="{y + 12.5}">{sh:.1f}%</text>')
    rows = [[esc(n), f"{v:.2f}", f"{v / total * 100:.1f}%"] for n, v, _ in order]
    return svg("".join(s), h, "Share of CPU time by area"), tableview(["Area", "CPU s (profiled)", "Share"], rows)


def diff_html():
    f = cfg["changes"].get("diff_file")
    if not f or not (D / f).exists():
        return ""
    out = []
    for line in (D / f).read_text().splitlines():
        if line.startswith(("diff --git", "index ", "--- ")):
            continue
        if line.startswith("+++ "):
            out.append(f'<span class="hunk">{esc(line[6:])}</span>')
            continue
        c = "add" if line.startswith("+") else "del" if line.startswith("-") else "hunk" if line.startswith("@@") else ""
        out.append(f'<span class="{c}">{esc(line)}</span>')
    return '<pre class="diff" tabindex="0" aria-label="Code changes">' + "".join(out) + "</pre>"


def env_rows(e):
    rows = [["Run date (UTC)", esc(e.get("date_utc", ""))],
            ["Host", esc(f"{e.get('cpu', '')}, {e.get('cpus', '')} CPUs, {int(e.get('mem_total_mb', 0)) / 1024:.1f} GB RAM")],
            ["Kernel / Docker", esc(f"{e.get('kernel', '')} / Docker {e.get('docker', '')}")],
            ["Runtime in both images", esc(e.get("python_in_image", ""))],
            ["Other containers running", esc(e.get("running_containers", ""))],
            ["Load average before / after", esc(f"{e.get('loadavg', '?')}  /  {env_end.get('loadavg', '?')}")]]
    return rows


def ul(items):
    return "<ul>" + "".join(f"<li>{fill(i, V)}</li>" for i in items) + "</ul>"


# ------------------------------------------------------------------ extra sections
def extra_rows(source):
    """results/<source>.jsonl rows {"version","row","value"} -> per-row medians and ranges (computed, not typed)."""
    by = {}
    for r in jl(source if source.endswith(".jsonl") else source + ".jsonl"):
        by.setdefault(r["row"], {}).setdefault(r["version"], []).append(r["value"])
    rows = []
    for name, v in by.items():
        if KA in v and KB in v:
            a, b = v[KA], v[KB]
            ma, mb = statistics.median(a), statistics.median(b)
            overlap = not (max(b) < min(a) or max(a) < min(b))
            rows.append(dict(name=name, ma=ma, mb=mb, med=(mb - ma) / ma * 100 if ma else 0.0, n=min(len(a), len(b)),
                             flat=overlap, ra=(min(a), max(a)), rb=(min(b), max(b))))
    return rows


XROWS = {}
for sec in cfg.get("extra_sections", []):
    for blk in sec.get("blocks", []):
        if blk.get("type") == "bars" and blk["source"] not in XROWS:
            XROWS[blk["source"]] = extra_rows(blk["source"])


def block_html(blk):
    t = blk.get("type")
    title = f'<h3>{esc(blk["title"])}</h3>' if blk.get("title") else ""
    cap = f'<p class="cap">{fill(blk["caption"], V)}</p>' if blk.get("caption") else ""
    if t == "bars":
        rows = XROWS.get(blk["source"], [])
        if not rows:
            return ""
        trows = [[esc(r["name"]), f"{r['ma']:.1f} ({r['ra'][0]:.0f}-{r['ra'][1]:.0f})", f"{r['mb']:.1f} ({r['rb'][0]:.0f}-{r['rb'][1]:.0f})",
                  "no measurable change (ranges overlap)" if r["flat"] else pct(r["med"]), r["n"]] for r in rows]
        return (f'<div class="chartcard">{title}{cap}{legend()}{chart_rows(rows, blk.get("unit", ""), blk.get("title", "bars"))}'
                f'{tableview(["Row", esc(VA["label"]) + " median (range)", esc(VB["label"]) + " median (range)", "Change", "Runs"], trows)}</div>')
    if t == "table":
        return f'<div class="card">{title}{cap}{table([esc(h) for h in blk["headers"]], [[fill(str(c), V) for c in r] for r in blk["rows"]])}</div>'
    if t == "list":
        return f'<div class="card">{title}{cap}{ul(blk["items"])}</div>'
    return f'<div class="card">{title}{fill(blk.get("html", ""), V)}</div>'


sec_extra = "".join(
    f'<section id="{esc(sec["id"])}"><h2>{esc(sec["title"])}</h2><p class="lead">{fill(sec.get("lead", ""), V)}</p>'
    + "".join(block_html(b) for b in sec.get("blocks", [])) + "</section>"
    for sec in cfg.get("extra_sections", []))

# ------------------------------------------------------------------ sections
H = cfg
tiles = []
for t in cfg.get("tiles", []):
    m = mic.get(t["bench"])
    if m:
        tiles.append(f'<div class="tile"><div class="l">{esc(t["label"])}</div><div class="v {"good" if m["med"] < -2 else ""}">{pct(m["med"], 0 if abs(m["med"]) >= 10 else 1)}</div>'
                     f'<div class="d">{m["ma"]:.1f} &rarr; {m["mb"]:.1f} &micro;s per call; {esc(t.get("note", ""))}</div></div>')
for t in cfg.get("x_tiles", []):
    m = next((r for r in XROWS.get(t["source"], []) if r["name"] == t["row"]), None)
    if m:
        tiles.append(f'<div class="tile"><div class="l">{esc(t["label"])}</div><div class="v {"good" if m["med"] < -2 and not m["flat"] else ""}">{pct(m["med"], 0 if abs(m["med"]) >= 10 else 1)}</div>'
                     f'<div class="d">{m["ma"]:.1f} &rarr; {m["mb"]:.1f} {esc(t.get("unit", ""))}; {esc(t.get("note", ""))}</div></div>')
if cpu:
    tiles.append(f'<div class="tile"><div class="l">Whole run, CPU time</div><div class="v">{pct(cpu["med"], 2)}</div><div class="d">95% interval {pct(cpu["lo"], 2)} to {pct(cpu["hi"], 2)}; '
                 f'{"indistinguishable from zero" if ci_zero else "measurable"}</div></div>')
if api:
    tiles.append(f'<div class="tile"><div class="l">API throughput</div><div class="v">{pct(api_med, 0).replace(MINUS, "")}</div><div class="d">largest per-endpoint median change; one noisy round swung {api_swing:.0f}%; {api_errs} errors</div></div>')

gen = env.get("date_utc", "")
nav = [("summary", "Executive summary"), ("changes", "Changes"), ("method", "Method"), ("micro", "Micro-benchmarks")]
if cpu:
    nav.append((cfg["e2e"]["id"], "End-to-end"))
if api:
    nav.append(("api", "API"))
nav += [(sec["id"], sec.get("nav", sec["title"])) for sec in cfg.get("extra_sections", [])]
nav += [("correct", "Correctness"), ("limits", "Limits"), ("repro", "Reproduce")]

micro_rows = [[esc(b), f"{mic[b]['ma']:.2f}", f"{mic[b]['mb']:.2f}", pct(mic[b]["med"]), f"{pct(mic[b]['lo'])} to {pct(mic[b]['hi'])}", f"{mic[b]['p']:.4f}"] for b in BENCHES]
sec_micro = (f'<section id="micro"><h2>Micro-benchmarks</h2><p class="lead">{fill(cfg["micro"]["lead"], V)}</p><div class="chartcard"><h3>Per-operation cost</h3>'
             f'<p class="cap">{esc(cfg["micro"].get("caption", ""))}</p>{legend()}{chart_micro()}'
             f'{tableview(["Function", esc(VA["label"]) + " &micro;s", esc(VB["label"]) + " &micro;s", "Median change", "95% interval", "p"], micro_rows)}</div></section>')

sec_e2e = ""
if cpu:
    wall = ing["wall_s"]
    rows = [["CPU seconds (primary)", f"{cpu['ma']:.3f}", f"{cpu['mb']:.3f}", pct(cpu["med"], 2), f"{pct(cpu['lo'], 2)} to {pct(cpu['hi'], 2)}", f"{cpu['p']:.3f}"],
            ["Wall-clock seconds", f"{wall['ma']:.3f}", f"{wall['mb']:.3f}", pct(wall["med"], 2), f"{pct(wall['lo'], 2)} to {pct(wall['hi'], 2)}", f"{wall['p']:.3f}"]]
    trial = [[k + 1, f"{x:.3f}", f"{y:.3f}", pct(d, 2)] for k, (x, y, d) in enumerate(zip(cpu["a"], cpu["b"], cpu["d"]))]
    prof_card = ""
    if prof:
        sv, st = chart_share()
        prof_card = f'<div class="chartcard"><h3>Where CPU time goes</h3><p class="cap">{esc(cfg["e2e"].get("profile_caption", ""))}</p>{sv}{st}</div>'
    sec_e2e = (f'<section id="{esc(cfg["e2e"]["id"])}"><h2>{esc(cfg["e2e"]["title"])}</h2><p class="lead">{fill(cfg["e2e"]["lead"], V)}</p>'
               f'<div class="chartcard"><h3>CPU time per run</h3><p class="cap">One dot per trial; the bar marks the median.</p>{legend()}{chart_strips()}</div>'
               f'<div class="chartcard"><h3>Paired difference</h3><p class="cap">Each dot is one pair (optimized vs original). The shaded band is the 95% interval of the median; it {"includes" if ci_zero else "excludes"} zero.</p>{chart_pairs()}'
               f'{tableview(["Pair", esc(VA["label"]) + " CPU s", esc(VB["label"]) + " CPU s", "Change"], trial)}</div>'
               f'<div class="card"><h3>Summary</h3>{table(["Metric", esc(VA["label"]), esc(VB["label"]), "Median change", "95% interval", "p"], rows, "num")}'
               f'<p class="lead" style="margin-top:10px">Peak memory: median {rss[KA]:.0f} MB {esc(VA["label"])}, {rss[KB]:.0f} MB {esc(VB["label"])}.</p></div>{prof_card}</section>')

sec_api = ""
if api:
    rows = [[esc(e), f"{apis[e]['rps']['ma']:.0f}", f"{apis[e]['rps']['mb']:.0f}", f"{pct(apis[e]['rps']['med'])} ({pct(apis[e]['rps']['lo'])} to {pct(apis[e]['rps']['hi'])})",
             f"{apis[e]['p95_ms']['ma']:.1f}", f"{apis[e]['p95_ms']['mb']:.1f}", apis[e]["errors"]] for e in ENDPOINTS]
    sec_api = (f'<section id="api"><h2>API load</h2><p class="lead">{fill(cfg["api"]["lead"], V)}</p><div class="chartcard"><h3>Change in throughput</h3>'
               f'<p class="cap">Dot = median change over rounds, line = full range. Centered on zero means no change.</p>{chart_api()}'
               f'{tableview(["Endpoint", "Req/s " + esc(VA["label"]), "Req/s " + esc(VB["label"]), "Change (range)", "p95 ms " + esc(VA["label"]), "p95 ms " + esc(VB["label"]), "Errors"], rows)}</div></section>')

def auto_cards():
    """Equivalence runs, generated-input checks and mutation scores, straight from the tools' JSON."""
    cards = []
    if ev_val:
        rows = [[esc(e["label"]), f'<span class="{"ok" if d["verdict"] == "PASS" else "bad"}">{esc(d["verdict"])}</span>', f"{d['baseline']['tests']:,}",
                 f"{d['baseline']['observations']:,}", d.get("behavior_diffs_total", 0)] for e, d in ev_val]
        cards.append(f'<div class="card"><h3>Behavior comparison (validate.py)</h3><p class="lead" style="margin:0 0 8px">Original and candidate run against the same golden-master harness, clock frozen, no network.</p>'
                     f'{table(["Run", "Verdict", "Tests", "Recorded values", "Differences"], rows, "num")}</div>')
    if ev_dif:
        rows = [[esc(e["label"]), f'<span class="{"ok" if d["verdict"] == "PASS" else "bad"}">{esc(d["verdict"])}</span>', f"{min(d['observations'].values()):,}", esc(e.get("note", ""))] for e, d in ev_dif]
        cards.append(f'<div class="card"><h3>Generated-input comparison (diffcheck.py)</h3><p class="lead" style="margin:0 0 8px">Hidden from the candidate\'s author; original and candidate run in separate processes and their results are hashed.</p>'
                     f'{table(["Check", "Verdict", "Inputs compared", "Covers"], rows, "num")}</div>')
    if ev_mut:
        rows = []
        for e, d in ev_mut:
            if d.get("verdict") == "ERROR":
                rows.append([esc(e["label"]), "-", "-", "-", "-", f'<span class="bad">run failed: {esc(d.get("error", ""))}</span>'])
            else:
                rows.append([esc(e["label"]), d["tested"], d["killed"], d["survived"], f"{d['score_pct']:.0f}%", esc(e.get("note", ""))])
        cards.append(f'<div class="card"><h3>Mutation testing (mutants.py)</h3><p class="lead" style="margin:0 0 8px">Each changed line is broken on purpose, one way at a time; the validator should fail every time. '
                     f'A surviving mutant is either behavior-identical (explained) or a hole in the tests.</p>{table(["Change", "Mutants", "Killed", "Survived", "Score", "Survivors"], rows, "num")}</div>')
    return '<div class="two">' + "".join(cards) + "</div>" if cards else ""


ev = cfg["evidence"]
mut_rows = [[esc(m[0]), esc(m[1]), f'<span class="ok">{esc(m[2])}</span>' if m[2].startswith("Caught") else esc(m[2]), esc(m[3])] for m in ev.get("mutants", [])]
sec_correct = (f'<section id="correct"><h2>Correctness evidence</h2><p class="lead">{fill(ev["lead"], V)}</p><div class="two"><div class="card"><h3>Identical output</h3>'
               + "<ul>" + "".join(f'<li class="ok">{fill(i, V)}</li>' for i in ev["identical"]) + "</ul></div>"
               + (f'<div class="card"><h3>Safety net checked</h3><p class="lead" style="margin:0 0 8px">{fill(ev.get("mutants_lead", ""), V)}</p>{table(["#", "Deliberate bug", "Result", "Detail"], mut_rows)}</div>' if mut_rows else "")
               + "</div>" + auto_cards() + "</section>")

ch = cfg["changes"]
meaning = "".join(f"<p>{fill(p, V)}</p>" for p in cfg["meaning"])
banner = ("" if not ev_problems else '<div class="callout warn"><b class="t">Not proven equivalent</b><p>'
          + esc("; ".join(ev_problems)) + "</p><p>Do not ship these changes on the strength of this report.</p></div>")
page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(cfg["title"])}</title><meta name="color-scheme" content="light dark"><style>{(HERE / "report.css").read_text()}</style></head><body>
<header class="top"><div class="wrap"><p class="eyebrow">{esc(cfg["eyebrow"])}</p><h1>{esc(cfg["headline"])}</h1><p class="sub">{esc(cfg["subtitle"])}</p>
<div class="meta"><span>{esc(VA["label"])} <code>{esc(VA["commit"])}</code></span><span>{esc(VB["label"])} <code>{esc(VB["commit"])}</code></span>{"".join(f"<span>{esc(m)}</span>" for m in cfg.get("meta", []))}<span>Run {esc(gen)}</span></div></div></header>
<nav class="toc"><div class="wrap">{"".join(f'<a href="#{i}">{esc(t)}</a>' for i, t in nav)}<button id="theme" type="button" aria-label="Toggle light and dark theme">Theme</button></div></nav>
<main class="wrap">
<section id="summary"><h2>Executive summary</h2><p class="lead">{fill(cfg["summary_lead"], V)}</p>{banner}
<div class="card hero"><div class="num">{esc(fill(cfg["hero"]["number"], V))}</div><p>{fill(cfg["hero"]["text"], V)}</p></div>
<div class="kpis">{"".join(tiles)}</div>
<div class="chartcard"><h3>Cost per operation</h3><p class="cap">Median over {V["micro_runs"]} interleaved runs per version, one pinned CPU core. Shorter is better.</p>{legend()}{chart_micro()}</div>
<div class="callout"><b class="t">What this means</b>{meaning}</div></section>
<section id="changes"><h2>What changed</h2><p class="lead">{fill(ch["lead"], V)}</p><div class="card"><h3>Source diff</h3>{diff_html()}{ul(ch.get("bullets", []))}
{f'<p class="lead" style="margin-top:12px">{fill(ch["not_shipped"], V)}</p>' if ch.get("not_shipped") else ""}</div></section>
<section id="method"><h2>Method</h2><p class="lead">{fill(cfg["method"]["lead"], V)}</p><div class="two"><div class="card"><h3>Environment</h3>{table(["Item", "Value"], env_rows(env))}</div>
<div class="card"><h3>Design</h3>{ul(cfg["method"]["design"])}</div></div></section>
{sec_micro}{sec_e2e}{sec_api}{sec_extra}{sec_correct}
<section id="limits"><h2>Limits</h2><div class="card">{ul(cfg["limits"])}</div></section>
<section id="repro"><h2>Reproduce</h2><div class="card"><pre class="diff" tabindex="0">{"".join(f"<span>{esc(c)}</span>" for c in cfg["reproduce"]["commands"])}</pre><p class="lead">{fill(cfg["reproduce"].get("note", ""), V)}</p></div></section>
</main><footer><div class="wrap">Generated from results/*.jsonl by make_report.py (Isomin report template). All figures are computed from the raw trial data.</div></footer>
<div id="tip" role="tooltip"></div><script>{(HERE / "report.js").read_text()}</script></body></html>"""

OUT.mkdir(parents=True, exist_ok=True)
(OUT / "index.html").write_text(page, encoding="utf-8")
(OUT / "data.json").write_text(json.dumps(dict(ingest=ingest, micro=micro, api=api, env=env, env_end=env_end, profile=prof), indent=1, sort_keys=True))
print(f"wrote {OUT / 'index.html'} ({len(page) / 1024:.0f} KB); pairs={V['pairs']} micro_runs={len(micro)} api_rounds={n_api_rounds}")
