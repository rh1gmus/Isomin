---
name: isomin
description: Shrink or speed up Python code without changing behavior, with measured proof. Use when asked to optimize, shorten, speed up, profile, or reduce the CPU/size/cost of Python code, or to check whether a rewrite is equivalent. Python only; for PowerShell, Shell or JS offer analysis only.
---

# Isomin

Return a version of the code that **behaves identically** and costs less. If equivalence is not shown, the change does not ship.
Binding rules: `PLAN.md` Part A. Tool usage and pitfalls: `docs/USAGE.md`. This file is the run order.

## Scope (v1)
- **Python only.** PowerShell, Shell, JS: say they are not supported yet and offer Analyze only (no rewrite).
- Not built yet: the unattended pipeline, record/replay fixtures, class/method scaffolding. Mocks and domain cases you write yourself.

## Non-negotiables
1. Equivalence beats savings. Observable behavior = return values and types, stdout/stderr, exit codes, exceptions and messages, files/state written, side-effect order, public interface.
2. Preserve bugs. Report them separately; offer a fix as a separate, labeled change.
3. No unmeasured claims. A gain inside the noise band is "no measurable change", and the change is dropped if it adds code for no gain.
4. Mocks only. Code that touches networks, tenants, services, LLM APIs or deletes files never runs live. Use cassettes (`iso_cassette.py`) for HTTP: replay only. **Never run `record_fixtures.py` yourself**; it calls real systems. Tell the user what to record, with which inputs, and let them run it. If code cannot be isolated, validation is static and the report says so.
5. Never print secrets. Flag their location and type.

## Setup
**Paths.** Every script and doc named here lives in this skill's directory (the one holding this SKILL.md), not in the project being worked on. Run them by absolute path, e.g. `SK=<skill dir>; $SK/docker/isomin-docker ...`, with the project's files as WORKDIR.
`pytest`, `ruff` and `libfaketime` are not on the host. Build a runner once: `docker/isomin-build IMAGE pyproject.toml`, then run every script as
`docker/isomin-docker IMAGE WORKDIR <script>.py ...` (no network; WORKDIR is `/work`). Keep orig, cand and the harness in WORKDIR, harness outside both trees.

## Run order
1. **Intake.** Language, runtime, entry points, inputs, side effects. Ask only if a wrong guess would invalidate the tests.
2. **Triage.** For a project with a test suite, `isomin_profile.py --src ... --tests ...` ranks src functions by self-time and lists the ones no test reaches (unmeasured: no speed claim there).  `triage.py PATH --entry pkg.mod:func --entry-args '[...]'`. Profile first: the complex function is often cold. Take the recommended module and mode (Quick / Optimized / Analyze only). Hotspot-first: change only what the profile marks hot.
3. **Golden master.** Start with `scaffold_harness.py --src --out` (a draft: it skips anything needing mocks or a clock and lists it in `SCAFFOLD.json`; on the corpus it caught roughly half to four-fifths of traps blind). Then add the harness with the `observe` fixture (records type and value) over: normal, empty, None, unicode, huge, hostile, inverted bounds, error paths (observe the exception type AND message). Seed randomness, freeze clocks, mock externals.
4. **Candidates.** List each change with category and risk (async/ordering = High). Keep a copy of orig untouched.
5. **Mechanical fixes first.** `autofix.py --orig --cand --harness` (default groups only; each is validated and reverted on failure; every group has corpus evidence in `corpus/rules/`). Then the hand changes below.
6. **Transform in small batches.** After each: `validate.py --orig --cand --harness`. Revert any change that fails or is suspicious (including a `surface` FAIL: a public name, parameter or constant changed).
7. **Is the harness strong?** `mutants.py` on the changed lines. Survivors are an equivalent mutation or a harness gap: add a case or say why. Do not report equivalence over survivors you did not explain.
8. **More inputs.** For a pure function with a big input space (parsers, matchers, hashes), write a driver and run `diffcheck.py` over 10^5-10^6 inputs. Do this even when mutants score 100%: on the corpus, validate with a weak harness missed 6 of 6 traps and diffcheck caught all 6, and mutants only flagged 4, because it probes just the lines you changed.
9. **Final validation with benchmark.** `validate.py --bench pkg.mod:func`. Report `bench.claim` as given.
10. **Executive report (mandatory).** Build it with `templates/report/make_report.py` from raw results and the tools' JSON; never type counts by hand. One cumulative report per project.
11. **Deliver:** summary table (bytes, lines, runtime, memory, % change), verdict (PASS / PASS static-only with reason / FAIL, test count, runtimes), change log with risk, findings not applied (bugs, risky ideas, security), files (code + harness).

Asked to look over a whole directory or many projects: run `isomin_survey.py DIR --out PLANS` first (static, never executes the target), then (optionally) run the profile commands in its has-tests plans and rerun with `--profiles DIR` for measured priorities, then work project by project from its plan documents.
To apply fixes to a repo, use `isomin_apply.py`: it edits only a new `isomin/*` branch and commits only groups the project's own tests prove unchanged. Never edit the user's checked-out branch.

## Verdict wording
- `PASS` only from `validate.py` exit 0, with the mutation score and diffcheck result next to it. A weak score is stated, not hidden.
- Anything else is "not proven equivalent". Never write "equivalent" on judgment alone.

## Known limits (state them in reports)
- Validate is only as strong as the harness. The corpus's hand-written harnesses knew the trap; a scaffolded one (blind) caught 59% of traps blind (43 of 73; 32/38 earlier was tuned on its misses). Domain-shaped inputs (formats, curves, schedules) must be added by hand.
- Python guardrails: keep generator laziness, dict order, int vs true division, mutable defaults, exception types and messages, short-circuit order, input mutation, float summation order and `-0.0`.
- Check the gate after changing any script: `docker/isomin-docker IMAGE $PWD/selftest selftest/selftest.py`, `python3 selftest/host_selftest.py` (after changing `isomin_apply.py`) and `corpus/run_corpus.py` (0 false PASS required).
