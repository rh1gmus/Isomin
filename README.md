<p align="center">
  <img src="docs/isomin_workflow.gif" alt="Isomin workflow: triage, golden master, fix and transform, validate gate with revert-and-retry loop, harness strength check, report" width="100%">
</p>

<h1 align="center">Isomin</h1>

<p align="center">
  <strong>Smaller code, proven identical.</strong><br>
  <sub><em>iso</em>morphic + <em>min</em>ify: smaller, same shape.</sub>
</p>

<p align="center">
  <img alt="Python 3.12" src="https://img.shields.io/badge/python-3.12-22D3EE?style=flat-square&labelColor=0B0F14">
  <img alt="Status v0.1" src="https://img.shields.io/badge/status-v0.1-C084FC?style=flat-square&labelColor=0B0F14">
  <img alt="False PASS on corpus: 0" src="https://img.shields.io/badge/false%20PASS-0%20of%20135-39FF88?style=flat-square&labelColor=0B0F14">
  <img alt="Runtime dependencies: stdlib" src="https://img.shields.io/badge/deps-stdlib%20only-F5A524?style=flat-square&labelColor=0B0F14">
  <img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-2EA043?style=flat-square&labelColor=0B0F14">
</p>

---

Shortening code is easy. Knowing you didn't break it is the hard part. A rewrite that returns `1.0` instead of `1`, evaluates a generator eagerly, swallows a different exception message or reorders two side effects will often pass a normal test suite and still break the code that calls it.

Isomin is a Claude skill plus a small set of Python tools that make Python code smaller and faster, then prove it still does exactly the same thing. They are built around one rule:

> **If it isn't proven equivalent, it doesn't ship.**

Every change runs against a golden master captured from the original code. Anything short of a clean `PASS` gets reverted. The tools then check whether the harness is strong enough to have caught a real break, and the speed and size gains are measured, never estimated.

## How it works

| Stage | Tool | What happens |
|---|---|---|
| **Triage** | `triage.py` | Measures size and complexity, scans for risky imports and secrets, and **profiles first**. The most complex function is often cold, so only the hot code gets touched. |
| **Golden master** | `scaffold_harness.py` | Drafts a harness from the original's signatures: normal values, boundaries, hostile input (empty, `None`, Unicode digits, unhashables), keyword calls and seeded random combinations. Network, clocks and randomness are mocked, frozen or seeded. |
| **Fix and transform** | `autofix.py` | Applies mechanical ruff fixes one group at a time, validating after each and reverting per group or per file on failure. Hand changes follow in small batches. |
| **Gate** | `validate.py` | Runs original and candidate side by side and diffs every observable. Exit code 0 only for `PASS`. Anything else reverts the change and goes back for another try. |
| **Harness strength** | `mutants.py` · `diffcheck.py` | Mutates the changed lines to check whether the harness would notice a break, then pushes 10⁵–10⁶ inputs through both versions of pure functions. |
| **Report** | `make_report.py` | Builds the executive report from the tools' raw JSON (before/after size, runtime, memory, verdict and change log). Counts are never typed by hand. |

### What counts as "the same"

Return values **and their types** · stdout/stderr · exit codes · exception types **and messages** · files and state written · the order of side effects · the public interface (names, parameters, defaults) · mutation of inputs · laziness of generators.

Bugs are preserved on purpose. If the original has a bug, the short version keeps it, and the bug is reported separately with a fix offered as its own labeled change.

## Proof, not vibes

Results from the known-answer corpus ([`corpus/EVAL.md`](corpus/EVAL.md), Python 3.12, 2026-12-04):

| Measure | Result |
|---|---|
| Cases / candidate rewrites | 55 / 135 |
| **False PASS** (a behavior-changing rewrite got `PASS`) | **0** |
| False FAIL (an equivalent rewrite was rejected) | 0 |
| Weak-harness traps that `validate` missed and `diffcheck` caught | 6 of 6 |
| Traps caught by a **blind** scaffolded harness (no knowledge of the trap) | 43 of 73 (59%) |
| Autofix rule groups with corpus evidence (safe pattern applied, or trap held) | 14 of 14 |

The corpus mixes 12 synthetic traps, 20 real-world functions taken verbatim, and 6 cases where the harness is deliberately too weak. Each case has an original, an equivalent rewrite that must pass, and plausible-looking wrong rewrites that must fail.

**What those numbers don't show:** the quality of Claude's own change selection, the size or speed gains of rewrites Claude writes, or AI cost per run. The gate is only as strong as its harness, and the 59% blind figure is why the skill also runs `mutants.py` and `diffcheck.py` and asks for domain-specific cases to be added by hand.

## Traps it's built to catch

Each of these looks like a harmless cleanup:

- `x / 2` ↔ `x // 2`, and `round()`'s banker's rounding
- `if not x` ↔ `if x is None` (`0`, `""` and `[]` are falsy)
- `str.isdigit()` and `isdecimal()` accepting Unicode digits
- `list(gen)` ↔ a lazy generator
- `dict.fromkeys` dedupe ↔ `set()` (order lost)
- mutable default arguments
- error-message wording (`sum()` and a manual loop raise different messages)
- short-circuit order, side-effect order and input mutation
- float summation order and `-0.0`
- inverted clamp bounds, renamed keyword parameters

## Quick start

The tools themselves are stdlib only. `pytest`, `ruff`, `hypothesis` and `libfaketime` live in a Docker runner that **has no network access**, so a missed mock fails loudly instead of calling something live.

```bash
# 1. Build the runner (base image, or base + your project's dependencies)
docker build -t isomin-runner docker/
docker/isomin-build my-runner pyproject.toml

# 2. Self-test: known answers, fails if any tool stops catching what it should
docker/isomin-docker isomin-runner $PWD/selftest selftest/selftest.py

# 3. Triage: profile and find the hot module
docker/isomin-docker my-runner $PWD triage.py /work/orig/src --entry pkg.mod:func --entry-args '[3000]'

# 4. Gate a candidate against the original
docker/isomin-docker my-runner $PWD validate.py --orig /work/orig/src --cand /work/cand/src --harness /work/harness

# 5. Final run with benchmark
docker/isomin-docker my-runner $PWD validate.py --orig /work/orig/src --cand /work/cand/src --harness /work/harness \
    --bench pkg.mod:func --bench-args '[3000]'
```

`validate.py` verdicts: `PASS` · `FAIL` (behavior diff, parse error, new lint warning) · `NO_EVIDENCE` (zero tests ran) · `HARNESS_UNSTABLE` (the original disagrees with itself between runs; fix seeding or clocks first).

Full flags, harness conventions and pitfalls are in **[docs/USAGE.md](docs/USAGE.md)**.

## Toolbox

| File | Role |
|---|---|
| `triage.py` | Metrics, risk and secret scan, profile, hotspots, recommended mode |
| `scaffold_harness.py` | Static first-draft harness; lists what it skipped in `SCAFFOLD.json` |
| `autofix.py` | Ruff fix groups, each validated, reverted on failure |
| `validate.py` | The gate: golden-master diff, parse, lint delta, size delta, benchmark with a noise-band claim |
| `mutants.py` | Mutation testing scoped to the changed lines, with a control run so a broken setup can't score 100% |
| `diffcheck.py` | Original vs candidate in fresh processes over a large input space |
| `iso_cassette.py` | Replay-only HTTP fixtures, so code that calls an API can be validated offline |
| `record_fixtures.py` | Records cassettes against a real system. **Human-run only**; the skill never calls it |
| `iso_pytest_plugin.py` · `iso_common.py` | The `observe` fixture, network guard and shared metrics |
| `templates/report/` | Executive report generator |
| `corpus/` | Known-answer trap cases and the eval scorer |
| `SKILL.md` · `PLAN.md` | The skill's run order, and the binding rules and roadmap |

## Use it as a Claude skill

`SKILL.md` is the skill entry point. It walks Claude through intake, triage, golden master, transform, gate, harness strength, benchmark and report, and sets the verdict wording: **"equivalent" is never written on judgement alone**. To use it with Claude Code, put the repo folder in your skills directory (for example `~/.claude/skills/isomin/`) and ask Claude to shorten or speed up some Python.

Guardrails the skill follows:

- Never runs code that touches networks, tenants, services or LLM APIs live. It uses mocks and replay-only cassettes.
- Never prints secrets; it reports location and type only.
- A gain inside the benchmark noise band is reported as "no measurable change", and the change is dropped if it adds code.

## Status and limits

- **Python only (v1).** PowerShell, Shell and JS get analysis only, with no rewrite.
- HTTP replay covers the `http.client` layer (urllib). `requests` and `urllib3` are untested; `httpx`, `aiohttp` and async clients are blocked, not replayed.
- Classes, async functions and `*args` aren't scaffolded automatically.
- An unattended pipeline (gather → plan → apply, with a per-run AI-cost ledger) is designed in `PLAN.md` Part C and planned for v2.

## Prior art

Codeflash, CrossHair `diffbehavior`, Hypothesis `--equivalent`, mutmut and vcrpy each cover part of this job. Isomin wraps the ideas into one gated workflow with a hostile-input corpus. The comparison is in [docs/USAGE.md](docs/USAGE.md#prior-art-considered-2026-12-04).

## License

MIT. See [LICENSE](LICENSE).
