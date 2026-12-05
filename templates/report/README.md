# Report template (before/after)

Every Isomin run ends with a before/after HTML report built from this template (PLAN.md section 8, step 7).

## Always generated, never hand-built
The report is the last step of every Isomin run and is **regenerated** from data. Evidence numbers are computed, not typed:
copy the JSON that the tools wrote into `RUNDIR/evidence/` and list it in `report.json`:
```json
"auto_evidence": {
  "validate":  [{"label": "all changes vs vanilla", "file": "evidence/validate.json"}],
  "diffcheck": [{"label": "topics matcher", "file": "evidence/diffcheck_topics.json", "note": "what the inputs cover"}],
  "mutants":   [{"label": "topics.py", "file": "evidence/mutants_topics.json", "note": "why survivors are equivalent"}]
}
```
`{tests} {observations} {behavior_diffs} {diff_inputs} {mut_tested} {mut_killed}` then fill any text. A validate/diffcheck result that is not PASS, or a mutation run that errored,
adds a red "Not proven equivalent" banner to the summary. `extra_sections` adds sections after the API one (blocks: `bars` computed from `results/<name>.jsonl`
rows `{"version","row","value"}` with a no-measurable-change rule when run ranges overlap, plus `table`, `list`, `text`); `x_tiles` puts such a row in the summary tiles.
**One cumulative report per project:** when work spans several changes or sessions, rebuild the same report with all of it (changes table, module dispositions, dropped
changes, every A/B) instead of writing a new one. `example/` is the original single-change run; a cumulative multi-change run is a full worked example of these options.

## Files
| File | Role |
|---|---|
| `make_report.py` | Generic generator. No project text inside. Stdlib only. |
| `report.css`, `report.js` | Styling (light/dark, validated blue/orange series) and tooltip/theme script. Inlined into the page. |
| `bench_api.py`, `env_capture.sh IMAGE` | Generic load client and environment capture (`env_capture.sh` takes the benchmark image as its first argument, e.g. `sh env_capture.sh myimage:tag > results/env.json`). |
| `example/` | A complete worked run (ExampleApp, a placeholder project name): `report.json`, `diff.patch`, `results/`, and the built `site/index.html`. Copy it as the start of a new run. |

## Use
1. Benchmark ORIGINAL and CANDIDATE as separate builds, interleaved ABBA, CPUs pinned, fresh state per trial. Write one JSON line per trial:
   - `results/micro.jsonl`: `{"version","pair", "<bench name>": {"median_us": x}, "_corpus": {...}}`
   - `results/ingest.jsonl` (optional): `{"version","pair","cpu_s","wall_s"}` plus optional `db_digest`, `items_in_db`, `peak_rss_mb`
   - `results/api.jsonl` (optional): `{"version","round","results": {"<endpoint>": {"rps","p95_ms","errors"}}}`
   - `results/env.json` (from `env_capture.sh`), optional `env_end.json`, `profile.json` (`profiled_total_s`, `groups`).
2. `git diff -U2 BASE HEAD -- <changed files> > diff.patch` in the run dir.
3. Write `report.json` (copy `example/report.json`). It holds ALL text: titles, version labels and commits, tiles, verdict paragraphs, change bullets, evidence, mutants, limits, reproduce commands. `{placeholders}` are filled from the data (listed in its `_doc` key).
4. `python3 -I make_report.py --dir RUNDIR` writes `RUNDIR/site/index.html` and `data.json`. Open it and look at it (headless Chrome screenshot) before delivering.
5. Serve loopback only: `-p 127.0.0.1:PORT:8000`.

## Guarantees
- **Idempotent:** same inputs give byte-identical output. No clock, git, network or randomness (bootstrap is seeded; the page date is `env.json`'s `date_utc`). Safe to re-run after fixing text.
- **Sections follow the data:** no `ingest.jsonl` drops the end-to-end section, no `api.jsonl` drops API, no `profile.json` drops the CPU-share chart. Micro, Changes, Correctness, Limits always render. Keep `meaning` paragraphs in `report.json` consistent with what is present (e.g. drop `{e2e_verdict}` if there is no end-to-end run).
- **Honest verdicts:** paired per-trial differences, seeded bootstrap 95% CI, exact sign-flip p, no outlier removal. If the CI includes zero the page says "no measurable change". Headline tiles use medians, never worst-case swings; name noisy rounds in `limits`.
- Evidence counts (tests, stress inputs, mutants) are typed into `report.json` from the run; keep them true.
