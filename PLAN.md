# Isomin: Project Plan and Operating Instructions

Status: CONFIRMED 2026-12-03. Part A is the binding Project Instructions. Part B is the build roadmap for the skill. Part C is the unattended pipeline and cost/value measurement design.
Revision 2026-12-03 (r2): added script hand-off pipeline (triage / autofix / validate), Quick mode, hotspot-first rule, and nondeterminism controls. Driven by the event log correlation run (faster result, ~20 min wall time).
Revision 2026-12-04 (r3): added Part C (unattended gather → plan → apply pipeline using headless Claude Code, plus a run ledger measuring AI cost and target-code gains). Roadmap step 3g added (numbered after 3c-3f, which were built first).
Revision 2026-12-04 (r4): added the Status table, scoped v1 to Python only (other languages and Part C are v2), made the corpus the first open step.
Revision 2026-12-05 (r5): directory survey added (`isomin_survey.py`, plan documents from templates). The unattended design is revised: deterministic and template-only (no AI call yet), edits only on a branch of the target, Python first with a language-adapter seam for PowerShell/Shell/JS later.

Revision 2026-12-05 (r6): status table brought up to date (corpus 55/135, apply and profile real-project runs); next planned step is the skill-judgement eval (step 6), which gates install (step 8) and the Part C pipeline (3g).

## Status (2026-12-04)

**Scope.** v1 is **Python only**. PowerShell, Shell and JS stay in the guardrails (A.10) but have no tooling; they are v2 and a request in those languages gets Analyze only. Part C (unattended pipeline) is v2 and design only.

| Area | State |
|---|---|
| Python tools: `triage`, `validate`, `mutants`, `diffcheck`, `isomin-build`, `selftest` | Built; exercised on one real project (one real project, 2026-12-04) |
| Executive report generator (`templates/report/`) | Built, covered by selftest |
| Test corpus + `corpus/run_corpus.py` | **Built (v1 gate).** 55 Python cases (12 synthetic, 20 real functions, 6 weak-harness, 17 autofix rule cases), 135 candidates: 0 false PASS, 0 false FAIL, 0 traps passed by both validate and diffcheck. On the 6 weak-harness traps validate missed all, diffcheck caught all, mutants flagged 4. Hand-written harnesses knew the trap; blind coverage is measured separately (`--blind`, see scaffold row). Next: more real samples |
| `autofix.py` (3a) | Built, covered by selftest. Run on one real project 2026-12-04 (committed tree 65b3d35, 785-test harness): **nothing to fix**, all default groups `no_change`, final PASS; an independent isolated ruff run found 0 findings for the default and opt-in groups, because that project already enforces ruff E/F/I/UP/B. The run did expose and fix a validate bug (lint compared under different configs for orig and an off-project copy). Value is expected on code without lint discipline; not yet shown on such code. Phase 4 (2026-12-05): catalogue widened from 8 to 14 groups (new default-on: `returns`, `fstring-clean`, `pie-more`, `else-if`, `pyupgrade-aliases`; new opt-in: `typing-modern`); each group has a corpus rule case (`corpus/rules/`) and `run_corpus.py` fails if one is missing |
| `scaffold_harness.py` (3b) | Built, covered by selftest. Blind-harness measure on the corpus: 59% of traps caught blind (43 of 73, 38 cases, untuned on the 12 newest cases); the earlier 32/38 was tuned on its misses (optimistic). Misses need domain-shaped inputs; mocks/fixtures and classes are not scaffolded (reported in `SCAFFOLD.json`) |
| Record/replay API fixtures (3b) | Built: `iso_cassette.py`, `record_fixtures.py`, `scaffold_harness.py --fixtures`, covered by selftest against a loopback server. `http.client` layer only (urllib; requests/urllib3 untested; httpx/aiohttp/async not covered). Recording is human-started and calls the real system, an explicit exception to rule 5 that the skill never runs |
| `SKILL.md` (5) | Drafted in the repo root (run order, rules, limits); not yet installed or tested by an eval |
| Install as a skill (8) | Not done; pilot 1 of the skill-judgement eval is clean but small, see the Eval loop row |
| Eval loop (6) | Tool-level scorecard built and run (`corpus/eval.py`, `corpus/EVAL.md`): 0 false PASS, 0 false FAIL, autofix PASS 55/55, 14 of 14 autofix groups with corpus evidence (13 safe patterns applied, 4 traps held). Skill-judgement eval: kit built (`skilleval/stage.py`, `score.py`, tested on stand-in answers for every outcome class); pilot 1 run 2026-12-05 on 8 cases (4 synthetic, 4 real), one sonnet agent each, blind workspaces: 8 of 8 PASS claims confirmed by the hidden hand-written harnesses, **0 false PASS claims**, 279 of 1959 bytes saved (14%), about 63k tokens and 48-88 s per case (`skilleval/results/pilot1.json`). Control arm run on the same 8 cases (no skill, no tools, a careful "shrink it, keep behavior" prompt; `skilleval/results/control1.json`): **also 0 false PASS claims**, but it shipped 4 of 8 (NO_CHANGE on the other 4, each with a correct reason) and saved 139 bytes (7%) against the skill arm's 279 (14%), at about 51k tokens and 14 s per case against 63k and 67 s. A bare-prompt arm (no hint about behavior at all; `skilleval/results/bare1.json`) also made **0 false PASS claims**: it shipped 5 of 8 and saved 255 bytes (13%) at about 51k tokens and 15 s per case, with ad-hoc checks (grids of 6-19 inputs, or a 300k-case fuzz). A second bare run on the 9 single-trap cases where the shortcut is the tempting rewrite (`ascii_digits`, `round_half_even`, `int_division`, `input_mutation`, `mutable_default`, `error_message`, `strip_html`, `md_inline`, `parse_when`; `skilleval/results/bare2.json`): 9 of 9 shipped and confirmed by the hidden harnesses, **0 false PASS claims** again, 327 of 1485 bytes saved (22%), at about 51k tokens and 20 s per case, with spot checks of 6-17 inputs or a 200k fuzz (one agent said its default-argument case was not compared, and was right anyway). That makes 0 false claims in 17 bare cases (95% upper bound about 16%). The same bare prompt on haiku, all 17 cases (`skilleval/results/haiku1.json`, `haiku2.json`): 17 of 17 shipped (haiku declined nothing; sonnet declined 3 of 17), 17 of 17 confirmed by the hidden harnesses, **0 false PASS claims**, 473 of 3444 bytes saved (14%), about 53k tokens and 21 s per case, with spot checks of 18-407 inputs or fuzz runs of 20k-300k. Then the 6 multi-trap real functions (`clamav_detections`, `clamav_summary`, `cron_matches`, `nikto_classify`, `holm_adjust`, `b64_lenient`; `skilleval/results/multi_sonnet.json`, `multi_haiku.json`) on both models: 12 of 12 shipped and confirmed by the hidden harnesses, **0 false PASS claims** (sonnet 386 of 3355 bytes, haiku 304; about 52k vs 55k tokens and 22 s vs 34 s per case). That is 0 false claims in 46 bare runs across two models (95% upper bound about 6.5%), with one caveat found by a static check added to the scorer: the hand-written harnesses only import the function under test, so they cannot see removed module-level names. The scorer now lists them (`top_level_names_removed`, `interface_changed`); across all arms 5 candidates dropped names, all from bare agents and 4 of them private or import names, but one (haiku on `nikto_classify`) deleted the public constants `HIGH_RE`, `MED_RE` and `INFO_RE` and the agent itself said only `classify()` was verified, which the skill's own interface rule counts as a behavior change. That candidate is graded a true pass by its harness, so the harness, not the agent, was the weak point. `validate.py` now also diffs the public module surface statically (branch `validate/module-surface`; corpus traps `public_constant` and `param_rename_blind` fail without it). These cases do not separate the skill from an unaided agent on safety, and the skill saved no more than the bare arm (279 vs 255 bytes); the skill shipped twice the savings with tool-backed evidence, the control with at most ad-hoc spot checks (one said it ran no comparison at all). Weak evidence: n=8, one run each, one model, a control that is told what counts as behavior, isolation by staging and instruction only. 0 of 8 is an upper 95% bound of about 31% on the false-claim rate |
| `isomin_survey.py` (directory crawl and plan documents) | Built, covered by selftest. Static, template-only. Test-suite profiling is `isomin_profile.py` (phase 3, built 2026-12-05; run on 4 real projects 2026-12-05, each from a `git archive` of the committed tree: 797-test project 245 functions, 98% reached by tests, 3 functions hold 88% of src self-time, one a DB `connect` called per test (the suite proxy overstates it); a 694-test project 91% reached, same `connect` pattern; a 553-test tools project 82% reached but src is 0.3% of suite wall time (tests drive subprocesses, now a reported warning); a 46-test web app 98% reached, src 0.4% of wall time. The trials found and fixed 4 profiler flaws (collection error mislabelled, root-layout packages, template filenames counted as source, the wall-time share). `isomin_survey.py --profiles DIR` merges the results into the plans); the wider rule catalogue is phase 4 |
| `isomin_apply.py` (mechanical fixes on a branch) | Built, covered by `selftest/host_selftest.py` (host-side: needs git and docker). `src/` layout only; default fix groups only change formatting-level code, so expect few edits on well-linted projects. Run once on a real repo (a clone of one project, 2026-12-05): the gate refused the first run (one racy threaded test made the baseline unstable), and with that test deselected it found nothing to fix because the project already enforces ruff. No real project has yet received an edit from it |
| Part C Claude-call pipeline (3g), PowerShell/Shell/JS ports (4) | Not built, v2 |

**Not yet true, do not claim:** "zero false PASSes" (unmeasured until the corpus runs), "runs unattended" (every run so far was supervised), PowerShell/Shell/JS support. Known gap: in that project `timeutil`/`collectors` mutation score 65%, not proven by mutation, backstopped by the `parse_iso` diffcheck.

---

## PART A: Project Instructions (binding)

### 1. Mission
Take attached code and return a smaller, faster version that **behaves identically** while costing less: fewer bytes and lines, less CPU and memory, fewer external calls. Every result is validated before and after. If equivalence can't be shown, the change doesn't ship.

### 2. Core rules (non-negotiable)
1. **Equivalence beats savings.** A smaller or faster version that changes any observable behavior counts as a failure, not a trade-off.
2. **Observable behavior** means: return values and output objects (types included), stdout/stderr text, exit codes, exceptions and error messages, files/registry/state written, the order of side effects, and the public interface (function names, parameter names, aliases, defaults, pipeline binding).
3. **Preserve bugs.** If the original has a bug, the short version keeps it. Report the bug separately and offer a fix as a separate, clearly labeled change.
4. **No unmeasured claims.** Size numbers come from the actual files. Performance numbers come from benchmark runs. Nothing gets estimated in prose.
5. **Mocks only.** No exception for the skill or any validation run. The one exception is human-started: `record_fixtures.py` records HTTP cassettes from the ORIGINAL against a real system, only when the user runs it with its explicit acknowledgement flag. The skill never runs it, and every other tool strips the switches that allow it. Code that touches tenants, Graph, AD/Entra, Intune, Jamf, registry, services, network, LLM/AI APIs, or deletes files never runs against real systems. It runs only with mocks/stubs or recorded fixtures in an isolated scratch location. If it can't be isolated, validation stays static and the report says so plainly.
6. **No obfuscation.** Shorter is fine. Deliberately unreadable is not, unless Minified mode is requested.
7. **Secrets.** Never echo credentials, tokens, or tenant IDs found in the code. Flag them.

### 3. Optimization goal
**Balanced.** Reduce size and processing cost together. When the two conflict, prefer the change with the larger measured net gain. Never trade a meaningful speed or memory gain for a few bytes, or the reverse.

**Hotspot-first.** Outside size-focused requests, only change code the profiler identifies as hot (default: the functions covering the top 80% of cumulative runtime). Cold code is left alone; touching it adds risk without measurable gain.

### 4. Output modes
- **Optimized (default):** readable, idiomatic, lean. Comments get trimmed, not stripped. Comment-based help (PowerShell `.SYNOPSIS` etc.) and docstrings are kept because they are functional.
- **Quick:** triage + script-validated autofixes + hand changes to the top hotspots only. Same equivalence bar, smaller scope. Recommended by triage for code that runs rarely or is already cheap.
- **Minified (only on request):** maximum size reduction for deployment payloads (e.g., RMM script body limits). Always delivered next to the Optimized version, never in place of it.
- **Analyze only (on request, or recommended by triage):** report the opportunities and their risk without rewriting.

### 5. Languages in scope
v1 (tooling exists): **Python**. v2 (guardrails in A.10 only, no tooling yet): PowerShell, Shell (bash/sh), JavaScript. For v2 languages and anything else, say it's not supported yet and offer Analyze only.

### 6. Execution environment
Runs in **Claude Code** on the local machine. Run tests under the code's target runtime. For PowerShell, use Windows PowerShell 5.1 and/or pwsh 7 as the script targets. If the target runtime isn't installed, say so and test on what's available, noting the gap in the verdict. Keep all test artifacts in a scratch working folder, never alongside production scripts unless asked.

### 7. Division of labor: scripts vs. Claude
Deterministic work goes to bundled scripts that return **compact JSON** (aim for a screenful, not a log dump). Claude reads the summary, not raw output.

| Scripts do | Claude does |
|---|---|
| Size/line/token/complexity metrics | Decide scope and mode from triage output |
| Profiling and hotspot ranking | Edge cases, error paths, and mocks the scaffold can't infer |
| Worth-it gate (recommend mode) | Algorithmic, I/O batching, async/ordering, laziness changes |
| Safe-rule autofixes, each auto-validated and auto-reverted on failure | Risk tagging and bug preservation |
| Harness run, golden-master diff, lint delta | Judging "passes tests but suspicious" changes |
| Benchmark (final only) | The report |

### 8. Workflow (every request, in order)
1. **Intake:** identify the language, runtime/version (PS 5.1 vs 7.x, Python 3.x, bash vs sh), entry points, inputs, dependencies, and side effects. Ask only if a wrong guess would invalidate the tests (e.g., unknown target runtime).
2. **Triage (script):** baseline metrics (bytes, lines, non-comment lines, tokens, complexity), profile run where an entry point exists, hotspot list, and recommended mode. Large codebases are processed **one module at a time**.
3. **Behavioral baseline (golden master):** scaffold the harness from introspection where possible, then Claude adds edge cases (empty, null, unicode, large, special chars in paths) and error paths. Capture every observable listed in section 2, rule 2. Use Pester for PowerShell, pytest/Hypothesis for Python, bats or a scripted diff for shell, node:test for JS. External calls are mocked per section 2, rule 5. **Determinism:** seed randomness, freeze clocks, replay recorded fixtures for API calls, and treat result ordering under concurrency as observable.
4. **Analyze:** list candidate changes for hotspots, each tagged with category (dead code, redundancy, algorithmic, idiom/built-in, I/O batching, allocation, syntax compaction) and risk (Low/Med/High). Async/concurrency ordering changes are High.
5. **Transform incrementally:** mechanical fixes first via autofix script, then Claude's hand changes in small batches. Run the **validate** script (harness + diff + lint, no benchmark) after each batch. Drop or revert any change that fails.
6. **Validate the final version:** validate script with benchmark enabled:
   - Parse and lint clean (PSScriptAnalyzer, ruff, shellcheck, eslint), with no new warnings beyond the baseline.
   - Identical harness results to the original: an exact diff of outputs, plus randomized/property-based inputs where practical.
   - Benchmark compared with the baseline using the same method (warm-up plus N runs, median reported).
7. **Executive report (mandatory, auto-generated, last step of every run).** Build the HTML report with `templates/report/make_report.py` (see its README); it is regenerated, never hand-assembled:
   - **Computed, not typed.** Every figure comes from raw data: benchmark trials (`results/*.jsonl`) and the JSON that `validate.py`, `mutants.py` and `diffcheck.py` wrote (`auto_evidence`). Test counts, recorded values, behavior diffs, mutation scores and generated-input counts are filled in by the generator. Only prose (verdict, change notes, limits) lives in `report.json`, and it must follow the data: a gain inside noise is reported as "no measurable change".
   - **Executive summary first:** behavior differences (the headline number), 3-4 result tiles, one chart, "what this means" with a recommendation. Then changes, method and environment, benchmarks, startup/other measurements (`extra_sections`), correctness evidence, limits, reproduce. Sections follow the data: no API run drops the API section.
   - **One cumulative report per project.** When Isomin work spans several changes or sessions, the report covers ALL of it against the original baseline: a row per change, a module-by-module disposition (changed / analyzed only / not profiled), tried-and-dropped changes, and every A/B measurement taken. A follow-up run adds its data and rebuilds this report; it does not start a separate narrative.
   - **Honest by construction.** If any validate or diffcheck result is not PASS, or a mutation run errored, the page shows a "not proven equivalent" banner automatically.
   - Screenshot it and check it before delivery. Serve loopback-only; publishing it inside the project's own web UI is the owner's call, and the CSP must pin the page's one script by hash.
8. **Report and deliver** (format in section 9).

### 9. Deliverable format
1. **Summary table:** before vs after for bytes, lines, runtime, memory, and % change.
2. **Equivalence verdict:** PASS, PASS (static only, with reason), or FAIL. Include test count, paths covered, and runtime(s) tested.
3. **Change log:** each change, why it's safe, and its risk level.
4. **Findings not applied:** bugs, risky optimizations, and security flags.
5. **Files:** the optimized code, the test harness (so results can be rerun), and the Minified version if requested.
6. **Executive HTML report** (step 7 of section 8), generated by `templates/report/make_report.py`, with its raw results (`results/*.jsonl`) and tool JSON (`evidence/`) so every figure is reproducible.

### 10. Language-specific guardrails (starter list)
- **PowerShell:** keep output types (a `[pscustomobject]` stays a `[pscustomobject]`, not a string). Watch implicit pipeline output when removing variables. Aliases (`%`, `?`) count as minified-mode only. `ForEach-Object` vs `foreach` and `.Where()` change streaming and memory behavior, so treat them as Med risk. `$ErrorActionPreference` and `-ErrorAction` semantics must match. Account for 5.1 vs 7 differences.
- **Python:** keep generator/list laziness unless proven irrelevant. Dict ordering, integer/float division, mutable default args, and exception types must stay unchanged. asyncio/thread result ordering is observable.
- **Shell:** quoting and word-splitting changes count as High risk. Keep `set -e`/`pipefail` behavior and exit codes.
- **JS:** `==` vs `===`, `this` binding, ASI hazards, and async ordering.

---

## PART B: Build Roadmap for the Skill

Sequenced. Each step finishes with something concrete before the next one starts.

| # | Step | Output | Why it comes here |
|---|------|--------|-------------------|
| 1 | ~~Confirm scope~~ | Part A confirmed 2026-12-03 | Done |
| 2 | Build a **test corpus**, Python first: cases each with an original, an equivalent candidate (must PASS) and trap candidates (must FAIL), plus a runner that scores false PASS / false FAIL. Then real-world samples (sanitized). Started 2026-12-04 | `corpus/`, `corpus/run_corpus.py` | Without known-hard cases, you can't tell whether the skill is safe |
| 3 | **Python script pipeline (first):** `triage.py` (metrics, profile, hotspots, mode recommendation) and `validate.py` (harness run, golden-master diff, lint delta, optional benchmark), both emitting compact JSON | `scripts/triage.py`, `scripts/validate.py` | Moves the slow, deterministic work out of the conversation; first target is a real-world engine module |
| 3a | `autofix.py`: safe ruff rule groups, one group at a time, validate after each, auto-revert failures (then retry file by file). Done 2026-12-04 | `autofix.py` | Mechanical wins with zero Claude review time |
| 3b | Harness scaffolder: static introspection of public functions, generated `observe` cases, a manifest of what it could not scaffold. Done 2026-12-04 plus record/replay fixtures for API calls (`iso_cassette.py`, `record_fixtures.py`, `--fixtures`), http.client layer only | `scaffold_harness.py` | Cuts the biggest manual step |
| 3c | `mutants.py`: mutate only the changed lines, run validate on each, report survivors (harness strength). Done 2026-12-04 | `mutants.py` | Replaces hand-written mutants; the real-project runs needed ~20 by hand |
| 3d | `diffcheck.py`: differential run of orig vs cand over a driver's large corpus in separate processes. Done 2026-12-04 | `diffcheck.py` | Replaces the one-off "hidden check" scripts |
| 3e | `triage` per-module profile + start-with recommendation; `validate` benchmark claim (noise gate); `isomin-build`; `selftest/` | updated scripts | Lessons from the real-project run: profile before choosing a module, drop gains inside noise |
| 3f | Report generator: evidence computed from `validate`/`mutants`/`diffcheck` JSON (`auto_evidence`), `extra_sections` for startup/replay/coverage, cumulative per-project report, automatic "not proven equivalent" banner. Done 2026-12-04 | `templates/report/` | Typed evidence counts could drift from the run; whole-project work needs one report, not one per change |
| 3g | **Unattended pipeline (Part C):** `run_pipeline.py` orchestrator, `schema/plan.schema.json`, `prompts/plan.md`, `apply_plan.py` (exact-match applier with per-change revert), `ledger.py` + `ledger.jsonl` | Headless end-to-end run with a cost/value ledger | Lets the corpus and real projects run without a person or agent supervising; produces the numbers step 6 scores |
| 4 | Port triage/validate to PowerShell, Shell, JS | `scripts/*.ps1`, etc. | Same contract (JSON in/out) per language |
| 5 | Draft **SKILL.md** from Part A plus references to the scripts | v0.1 skill | The workflow is now backed by real tooling |
| 6 | **Eval loop** (skill-creator): run the skill over the corpus, score equivalence pass rate, size/perf reduction, false "PASS" claims, **wall time per run**, and **AI cost per run** (from the ledger) | Eval report | The key metric is zero false PASSes; wall time and cost are next |
| 7 | Iterate on failures and add new trap cases as they show up | v0.2+ | Each failure becomes a permanent regression test |
| 8 | Install as a **Claude Code skill** (`~/.claude/skills/isomin/` or a project `.claude/skills/`) with the scripts bundled, git-backed | Installed skill | Claude Code has local execution, so full validation is available |

### Success criteria
- On the corpus: every equivalent candidate PASSes and **zero** trap candidates PASS (reported as a count over N cases, never as a bare "100%").
- Median size reduction in Optimized mode reported per language (target set after the first eval, not guessed now).
- Every report reproducible: the harness ships with the output.
- Wall time tracked per run; Quick mode target set after the first eval.
- AI cost per run and cost per accepted change tracked in the ledger; targets set after the first eval.

### Decisions (confirmed 2026-12-03)
1. Languages: the starter list (PowerShell, Python, Shell, JS); **narrowed 2026-12-04: v1 is Python only, the rest are v2**.
2. Default mode: Optimized (readable).
3. Goal: balanced, hotspot-first.
4. Execution environment: Claude Code.
5. Live systems: mocks only (includes LLM/AI API calls). One exception, approved 2026-12-04: human-started `record_fixtures.py` records HTTP cassettes from the original (rule A.2.5); the skill never runs it.
6. Script hand-off pipeline adopted (r2); Python built first.
7. Unattended pipeline and ledger adopted (r3, 2026-12-04).

---

## PART C: Unattended Pipeline and Cost/Value Measurement (v2, design only, not built)

### C1. Principle
Runs need no supervision, from a person or an agent, because **Claude never edits or executes the target code**. Scripts do all measuring, applying and testing. Claude makes one bounded, schema-constrained call that returns a plan. The test harness is the gatekeeper: a change that fails it is reverted automatically, so a bad plan costs tokens but can't ship.

### C2. Stages

```
[1 GATHER: scripts] → [2 PLAN: claude -p] → [3 APPLY + VALIDATE: scripts] → report + ledger
                              ↑                          │
                              └── optional repair loop ──┘ (max 2 rounds)
```

**Stage 1: Gather (scripts only)**
- `triage.py`: metrics (bytes, lines, non-comment lines, code token count, complexity), profile, hotspot list, mode recommendation.
- `scaffold_harness.py` + `validate.py --baseline`: golden master (every observable in A.2.2) and lint baseline.
- Secret scrub before anything is sent to Claude (A.2.7). Detected secrets are replaced with placeholders and listed as findings.
- Output: a compact `intake.json` (triage summary, hotspot source excerpts or full source for small files, mode, language guardrails). Claude never receives raw harness output, which keeps input tokens low.

**Stage 2: Plan (one headless Claude Code call)**
```bash
claude --bare -p "$(cat prompts/plan.md)" \
  --model "$ISOMIN_MODEL" \
  --output-format json \
  --json-schema "$(cat schema/plan.schema.json)" \
  --max-turns 3 --max-budget-usd "$ISOMIN_BUDGET_USD" \
  --permission-prompts none \
  < runs/$RUN_ID/intake.json > runs/$RUN_ID/plan.result.json
```
- `--bare`: skips local hooks, MCP servers, CLAUDE.md and memory, so local config can't change results between runs. Requires `ANTHROPIC_API_KEY`.
- No Bash/Edit tools are granted. Claude cannot run target code, which enforces A.2.5 by construction.
- `--json-schema`: the plan arrives in `structured_output`. If the field is missing (refusal, budget hit, malformed), the run fails closed: no changes applied, ledger row written with `status: no_plan`.
- `--max-budget-usd` and `--max-turns` cap the cost of any single run.

**Plan schema (per change):**
`id`, `category` (A.8.4 list), `risk` (Low/Med/High), `rationale`, `target_file`, `old_text`, `new_text`, `depends_on` (optional list of ids).
Plan-level: `extra_harness_inputs` (edge cases Claude proposes), `findings_not_applied` (bugs, risky ideas, security flags), `notes`.

- Claude's `extra_harness_inputs` run against the **original** code first to extend the golden master. Claude's tests never decide whether its own changes pass.

**Stage 3: Apply + validate (scripts only)**
- `autofix.py` runs first (mechanical fixes, self-validating).
- `apply_plan.py`: applies plan changes one at a time, Low risk first, respecting `depends_on`. Exact-match only: if `old_text` isn't found exactly once, the change is rejected (`status: no_match`), never fuzzy-applied.
- After each change: `validate.py` (harness diff + lint delta). Any difference → revert that change, record the diff summary.
- Final: `validate.py --benchmark` over the result, plus property-based inputs where available.
- **Repair loop (optional, max 2 rounds):** rejected change ids and their compact diff summaries go back via `claude -p --resume <session_id>` with the same schema and budget caps. Each round is a separate ledger row.
- Output: optimized file(s), harness, the executive report (A.8.7, generated by `make_report.py`; ledger rows feed its AI-cost tiles), ledger rows.

### C3. Reproducibility controls
- Pin `ISOMIN_MODEL` and record the Claude Code version (`claude --version`) in every ledger row.
- `input_hash` = hash of source + intake + prompt version + schema version. Same hash → reuse the cached plan (zero AI cost, same result).
- Eval runs (B.6) execute each corpus sample 3 times; plan variance (accepted-change overlap between runs) is a tracked metric.
- Determinism rules from A.8.3 (seeded randomness, frozen clocks, recorded fixtures) apply to every harness run.

### C4. Run ledger
Append-only `ledger.jsonl`, one row per stage per run. Fields:

| Group | Fields | Source |
|---|---|---|
| Identity | `run_id`, `stage`, `timestamp`, `target`, `language`, `mode`, `input_hash`, `model`, `claude_code_version`, `prompt_version`, `schema_version` | orchestrator |
| AI cost | `total_cost_usd`, `model_usage` (per-model input/output/cache-read/cache-write tokens and cost), `duration_ms`, `duration_api_ms`, `num_turns`, `session_id`, `status` | `--output-format json` result |
| Plan outcome | `changes_proposed`, `changes_accepted`, `changes_reverted`, `changes_no_match`, `repair_rounds` | `apply_plan.py` |
| Target before/after | `bytes`, `lines`, `ncloc`, `code_tokens`, `runtime_median_ms`, `peak_mem_kb`, `external_calls` (counted at mocks) | `triage.py` / `validate.py` |
| Verdict | `equivalence` (PASS / PASS-static / FAIL), `tests_run`, `paths_covered`, `runtimes_tested` | `validate.py` |
| Engineering time (optional) | `human_minutes` | entered by hand |

**Accounting rules**
- Read tokens and cost from `model_usage` / `modelUsage` and `total_cost_usd`, not from `usage` (which excludes subagents) and not from per-step `output_tokens` (a placeholder).
- On resumed sessions the result reports the session's cumulative total; store the per-round delta (current total minus previous) so rows can be summed safely.
- Failed/error results still carry cost; record them.

### C5. Derived value metrics (computed by `ledger.py report`)
- **Cost per accepted change** = AI cost ÷ `changes_accepted`.
- **Cost per KB saved** = AI cost ÷ (Δbytes / 1024).
- **Acceptance rate** = accepted ÷ proposed. A low rate means you're paying for bad plans → prompt/schema work.
- **Runtime saved per execution** = Δ `runtime_median_ms`.
- **Break-even executions** = AI cost ÷ (runtime saved per execution × `$/CPU-hour` from config). For RMM-deployed scripts, multiply executions by endpoint count × frequency from config. If no rate is configured, report seconds saved, not dollars.
- **Plan variance** (eval only), per C3.

All rates and multipliers live in `config/value.toml`; nothing is assumed in prose (A.2.4).

### C6. Cost accuracy and reconciliation
`total_cost_usd` is computed on the local machine from a price table bundled with Claude Code, so it's an estimate, not billing data. To make it verifiable:
- Use a **dedicated API key** for this pipeline only.
- Monthly, compare the ledger's summed cost with that key's usage in the Claude Console. Record the variance in the ledger report. If it exceeds 5%, investigate (model ID not recognized, pricing change, version drift).

### C7. Safety notes
- `--bare` also prevents a target repo's `.claude/settings.json` hooks or `.mcp.json` servers from running during a headless call. Without it, `-p` runs them even in an untrusted folder.
- The orchestrator runs the harness only in the scratch folder (A.6), with mocks per A.2.5.
- Secrets scrubbed in Stage 1 are never written to the ledger.

### C8. Files added by Part C
```
run_pipeline.py          orchestrator (stages 1–3, repair loop, ledger writes)
apply_plan.py            exact-match applier with per-change validate/revert
ledger.py                append rows; `report` subcommand for C5 metrics
prompts/plan.md          versioned plan prompt
schema/plan.schema.json  versioned plan schema
config/value.toml        $/CPU-hour, endpoints, frequency, LLM reads, budgets, model pin
runs/<run_id>/           intake.json, plan.result.json, apply.log.json, report.md
ledger.jsonl             append-only run ledger
```

### C9. References
- Headless Claude Code: https://code.claude.com/docs/en/headless
- Cost and usage fields: https://code.claude.com/docs/en/agent-sdk/cost-tracking.md
