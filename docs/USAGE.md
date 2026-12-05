# Isomin scripts (Python, v0.1)

Stdlib only. Uses `pytest` (required for validate), and `ruff` / `hypothesis` if they're installed.
Keep all four files in one folder.

| File | Role |
|---|---|
| `triage.py` | Metrics, risk scan, profile, hotspots, recommended mode |
| `validate.py` | Golden-master diff of orig vs candidate, public-surface diff, parse, lint delta, size delta, benchmark |
| `iso_pytest_plugin.py` | Captures observables per test (loaded by validate.py) |
| `iso_common.py` | Shared metrics, risk scan, network guard |

## Triage

```bash
python triage.py path/to/pkg --entry pkg.mod:func --entry-args '[3000]' --usage rare|regular|hot
python triage.py path/to/pkg --entry bench_wrapper.py --mocked   # code with network/LLM imports
```

- No `--entry`: static only (metrics, complexity ranking, risks).
- If the scan finds network/LLM/process/winreg imports, profiling is skipped unless `--mocked` is passed. That flag means "this entry uses mocks or fixtures."
- Hotspots = project functions that cover the top `--hot-pct` (default 80%) of project self-time.
- Secrets are reported by location and type only; values are never printed.

## Validate

```bash
# after each change batch (orig results cached in .isomin_cache/)
python validate.py --orig orig/ --cand cand/ --harness tests/
# final validation
python validate.py --orig orig/ --cand cand/ --harness tests/ --bench pkg.mod:func --bench-args '[3000]'
```

Exit code 0 only for `PASS`. Other verdicts:
- `FAIL`: a behavior diff, a parse error, a new lint warning, or a harness error
- `NO_EVIDENCE`: the harness collected 0 tests
- `HARNESS_UNSTABLE`: the original gives different results on 2 runs (fix seeding, time or ordering first)

## Harness conventions

- Keep the harness **outside** both trees. The target dir goes first on `PYTHONPATH`, so `import pkg` resolves to orig or cand.
- Use the `observe` fixture for values: `observe("label", value)` records **type + value**, so `list` vs `tuple`, `1` vs `1.0`, and dict order all count. Generators are recorded as `<lazy:...>`, so laziness changes get caught. Wrap them in `list()` explicitly to compare items.
- Exceptions: catch and `observe("exc", e)` to compare type **and message**. `pytest.raises` alone checks only the type.
- Captured stdout/stderr, outcomes, and exception text are compared automatically. Memory addresses and tmp/target paths are normalized.
- Non-loopback sockets raise `ConnectionRefusedError` in every run (harness, profile, bench), so a missed mock fails loudly. Mock LLM/API clients or replay recorded fixtures.
- `PYTHONHASHSEED=0` and `--hypothesis-seed=0` are set. Seed your own RNGs and freeze clocks inside the harness.

## Running it (Docker runner)

`pytest`, `ruff` and `libfaketime` aren't installed on the host. Build the runner once, then call scripts through the wrapper:

```bash
docker build -t isomin-runner docker/          # pinned base: python 3.12.16, ruff 0.17.6, pytest, hypothesis (docker/requirements.txt), libfaketime (unpinned, apt)
# per target project: FROM isomin-runner + that project's dependencies (pip into /venv)
docker/isomin-docker IMAGE WORKDIR validate.py --orig /work/orig/src --cand /work/cand/src --harness /work/orig/tests ...
ISOMIN_FREEZE='2026-11-20 13:30:00' docker/isomin-docker IMAGE WORKDIR triage.py ...   # frozen clock for triage
```

The container has no network; `WORKDIR` is mounted at `/work`.

## Public surface (validate.py)
validate also parses orig and cand (no execution) and compares the public surface: public functions, classes and methods with their parameter names and defaults, public variables with literal values, `__all__`, and `__init__` re-exports. A removed or changed item FAILs (`surface` lists it); added names are only reported. A harness that imports just the function under test cannot see these. Pass `--allow-surface-change` for a deliberate API change (it becomes a warning). Private `_names` are not compared.

## Clock freezing and project layout (validate.py)

- `--freeze-time 'YYYY-MM-DD HH:MM:SS'` sets the harness clock with libfaketime (harness only; benchmarks stay real). `--freeze-mode fixed` (default) never moves, so log timestamps match run to run; `start` begins there and ticks.
- `--project-root DIR` runs each tree in a sandbox shaped like the project: `src/` is the tree under test, `tests/` a copy of the harness, everything else symlinked. Without it, tests that find `src/` or `config/` relative to themselves (`Path(__file__).parents[1] / "src"`) silently run the **original** code in the candidate run, which is a false-PASS hole.
- A test that is racy by nature (threads, timing) makes the verdict `HARNESS_UNSTABLE`. Deselect it via `--pytest-args "--deselect <nodeid>"` and report the coverage gap.
- Validate is only as strong as the harness. Prove it: break a copy on purpose and confirm `FAIL`. Boundary values with no test (an off-by-one on a limit) pass undetected.

## Mechanical fixes: autofix.py

```bash
docker/isomin-docker IMAGE WORKDIR autofix.py --orig /work/orig/src --cand /work/cand/src --harness /work/harness \
    --validate-args="--project-root /work/orig --freeze-time '2026-11-20 13:30:00'" [--groups ...] [--patch /work/autofix.patch]
```
Copies `--orig` to `--cand` if missing (orig is never edited), then applies ruff fixes one group at a time with `validate.py` after
each. A group that fails is reverted and retried file by file. Default groups (ruff safe fixes that keep control flow and values): `whitespace`, `pyupgrade-safe`, `comprehensions` (C413), `pie`, `returns` (`return None`, else after return/raise/continue/break), `fstring-clean`, `pie-more`, `else-if`, `pyupgrade-aliases`.
Opt-in (can change behavior; only the harness decides): `unused-imports`, `simplify`, `perf`, `comprehensions-unsafe`, `typing-modern` (annotations are runtime objects).
Every group has corpus evidence under `corpus/rules/`: a safe pattern it must apply, or a trap the harness must catch so the group is reverted (for example `returns` and a function that reports its own line number). `run_corpus.py` fails if a group has no case. Rules whose fix ruff marks unsafe only because it may delete a comment are left out on purpose.
`--list-groups` shows the rules. Use the `--validate-args="..."` form. Exit 0 only if the final candidate validates PASS; it refuses to
start if the starting candidate does not. A weak harness lets risky groups through (the selftest shows an import side effect
removed under a harness that does not observe it), so run `mutants.py` and `diffcheck.py` after, as for any change.

## Profile through the project's tests: isomin_profile.py

```bash
docker/isomin-docker IMAGE WORKDIR isomin_profile.py --src /work/proj/src --tests /work/proj/tests [--pytest-args "-x"] [--repeat 3] [--hot-pct 80] [--out FILE]
```
Runs the project's own pytest suite in the container (offline) under cProfile, then ranks the functions under `--src` by self-time. Time spent in a generator expression, comprehension or lambda is credited to the function that contains it. Every function in `src` is classed: **measured** (a test called it) or **unmeasured** (no test did, so there is no timing evidence either way and a speed claim there is unsupported). Verdicts: `PROFILED`, `PROFILED_WITH_FAILURES` (numbers shown, treat with care), `TESTS_DID_NOT_RUN` (collection error or bad arguments: ignore the numbers), `NO_TESTS`, `ERROR`. `--only SUBDIR` counts one package when `--src` is the project root (package next to `tests/` and `scripts/`). Run it on a `git archive` of the committed tree, not your working copy, so no secrets or data come along. Tests that shell out to `git`/`docker` fail in the offline runner: deselect them with `--pytest-args` and say so. `--repeat N` keeps the per-function minimum over N runs to reduce noise. `src_share_of_suite_wall_pct` says how much of the suite wall time was spent in `src` code; under 5% a `warning` is set (tests that drive subprocesses or servers are invisible to an in-process profile). Test-suite timing is a proxy for production load, not a measurement of it. It executes the project's tests, so it runs only in the runner image, never on the host.

## First-draft harness: scaffold_harness.py

```bash
docker/isomin-docker IMAGE WORKDIR scaffold_harness.py --src /work/orig/src --out /work/harness [--only pkg.mod[:func]] [--max-per-func 150] [--big]
```
Static (ast) scan of the tree, nothing is imported or run. For each public module-level function it writes cases from the parameter's
annotation, default or name: an ordinary value, boundary and hostile values one parameter at a time (empty, None, negatives, Unicode
digits, control characters, unhashable items, recording callbacks), a keyword-argument call (catches renamed parameters), then seeded
random combinations. It `observe`s the result or exception (type and message) and the arguments afterwards (input mutation).
`SCAFFOLD.json` lists what it did NOT do and why: `needs_mock` (network, processes, files, environment, plus callers of those),
`nondeterministic` (clock, randomness: freeze or seed by hand), `not_scaffolded` (classes, async, decorated, `*args`), and `inferred_review`
(parameters whose values were guessed from the name only: add real cases). Treat the output as a draft: it has no domain knowledge.
Measured on the corpus (`corpus/run_corpus.py --blind`): the blind scaffolded harness caught 43 of 73 traps (59%) and failed 0 good candidates. Across the whole corpus (55 cases, 135 candidates) the gate gave 0 false PASS and 0 false FAIL, and on the 6 weak-harness traps `validate.py` missed all 6 while `diffcheck.py` caught 6 of 6. Scorecard: corpus/EVAL.md; method: corpus/README.md.

## Code that calls an API: cassettes

`iso_cassette.py` replays HTTP traffic from files so a function that talks to an API can be validated offline. It works at
`http.client` (what `urllib.request` uses; `requests`/`urllib3` sit on it but are untested here; `httpx`, `aiohttp`, raw sockets and
async clients are not covered, and their traffic is stopped by the network guard, never sent). In a harness:

```python
def test_fetch(observe, cassette):
    with cassette("fetch_items"):                      # <harness dir>/cassettes/fetch_items.json
        observe("items", fetch_items("https://api.example/v1/items?page=1"))
```
- **Replay is the only mode validate, mutants, triage and diffcheck ever run.** No socket is opened. A request with no recorded response is a
  miss; leaving the `with` block after any miss raises `CassetteMiss` even if the code swallowed the error. A missing or stale cassette on the
  ORIGINAL makes validate FAIL (a failure that is identical in both trees is not evidence); an original where every test fails is `NO_EVIDENCE`.
- Match key: method, host:port, target (path + query, secret-looking query values redacted) and a body hash. Identical requests replay in order.
  Request headers are never stored.
- **Recording calls the real system.** `record_fixtures.py --src ORIG --harness H --i-understand-this-calls-live-systems` runs the harness against the
  ORIGINAL once and writes the cassettes. It is human-started: the skill does not run it, and `iso_common.clean_env()` strips the switches that allow
  it (`ISOMIN_ALLOW_LIVE`, `ISOMIN_CASSETTE_MODE`) from every other tool's child processes. Use a read-only or test credential and inputs that change nothing.
  Credential response headers are dropped; a cassette whose traffic matches a secret pattern is not written; response bodies can still hold personal
  data, so read them before committing. Hand-written cassettes: `make_cassette()`.
- `scaffold_harness.py --fixtures`: functions that use only the network get `fixture_inputs/<mod>__<func>.json` (empty `cases`); once you fill in
  real, safe inputs and re-run, it writes replay tests, then you record. Empty templates produce no test (listed under `needs_inputs`), so a stub
  cannot pass silently.
- Calls are counted per cassette (`Cassette.calls`) but not compared by default: a change that removes calls is the point of some optimizations.

## Choosing the module: profile first

`triage.py` with an `--entry` now lists `profile.modules` (self-time per file) and, for a large target, recommends
which file to start with and which are cold (under 2% of project time). Complexity is not cost: in one real project the most
complex function in `ingest.py` was 0.5% of runtime, and the real hotspot was the topic matcher.

## Is the harness strong enough? mutants.py

```bash
docker/isomin-docker IMAGE WORKDIR mutants.py --orig /work/orig/src --cand /work/cand/src --harness /work/harness/tests \
    --max 30 --jobs 2 --validate-args "--project-root /work/orig --freeze-time '2026-11-20 13:30:00' --pytest-args '-x -q'"
```
Mutates only the lines the candidate changed, runs `validate.py` on each mutant. Output: killed / survived, a score and the
survivors by file:line. A survivor is an equivalent mutation or a harness gap; add a case that kills it or say why it is equivalent.
`mutants.py` first runs `validate.py` on the UNMUTATED candidate with your arguments (the control run) and refuses to score if
it does not PASS: otherwise a bad `--pytest-args` makes every mutant "fail" and the score reads 100%. A harness error is never
counted as a kill.
Tests of a property of the optimization itself (for example "the fast path is taken", "bs4 is not imported") fail on the original
by design, so keep them out of the validate harness (`--pytest-args '--ignore=FILE'`) and pass them as `--property-tests FILE`:
they run on every mutant that validate.py passes, and kill the "turn the fast path off" mutants.
For a fast-path optimization, "condition -> False" and constants that gate the fast path are expected equivalents (the original
code is the fallback); the `hint` field says so. Anything else surviving is a gap.

## Many more inputs than the harness: diffcheck.py

```bash
docker/isomin-docker IMAGE WORKDIR diffcheck.py --orig /work/orig/src --cand /work/cand/src --driver /work/driver.py --driver-args '{"n": 400000}'
```
A driver defines `run(emit, **args)` and calls `emit(value)` / `emit.call(f, *args)` (records the value, or the exception type
and message). Original and candidate run in separate fresh processes; the output is a digest per tree, and on a difference the
first differing observation. Use it for pure functions with a large input space (parsers, matchers, normalizers, stored hashes).

## Survey a whole directory: isomin_survey.py

Point it at a directory and it finds every Python project in it, classifies how provable each one is, and writes plan documents. It is static only: it never imports, runs or edits the target, and it refuses an `--out` inside the target.

```bash
python isomin_survey.py ~/code --out plans/ [--exclude vendor_dir] [--max-files 5000] [--profiles profiles/]
```
Writes `plans/index.md`, `plans/survey.json` and one `plans/projects/<project>.md` per project. Documents come from templates (no AI), carry no timestamps or absolute paths, and a rerun on the same tree gives identical files.

A project is a directory with `pyproject.toml`, `setup.py`, `setup.cfg`, `Pipfile` or `requirements*.txt`, or a `.git` entry (so a repository with no marker file is still one project); only loose scripts outside any of these form a `(root)` project. Virtualenvs (any `pyvenv.cfg`), caches, build output, vendored code and symlinks are skipped and listed. Readiness classes: `has-tests`, `scaffoldable`, `needs-mocks`, `analysis-only`; the class says what proof is available and whether a branch edit would be allowed later. Exact copies (same files, same contents) are grouped and named, and projects that share at least half of their non-trivial files are marked similar, so a copied project is planned once. A test-named file with no test functions is called out. Rankings are by complexity and are labelled unmeasured: complexity is not cost. Possible secrets are flagged by location and kind, never copied.

**Profiles.** Every has-tests plan carries a ready `isomin_profile.py` command with the src and tests paths inferred (a `src/` tree, or packages at the root with `--only`). The survey itself still executes nothing. Run those commands yourself (in the runner image, on a `git archive`), save each result as `profiles/<project id>.json` (ids are in `index.md`), and rerun the survey with `--profiles profiles/`: the plan then gains **Measured priorities** (hotspots from the project's own tests, plus the functions no test reaches), and the index gets a Profile column. Result files that are not `isomin_profile.py` output, or that belong to projects that are not has-tests, are ignored. A profile whose tests did not run gives no numbers. `survey.json` is now schema `isomin.survey/2` (adds `profile_layout` and `profile` per project).

## Skill-judgement eval: skilleval/

Measures the skill, not the tools: does an agent that follows `SKILL.md` on code it has never seen claim PASS only when the code is really equivalent?
```bash
python3 skilleval/stage.py --out DIR py/none_vs_falsy real/entropy ...   # blind workspaces: orig code + the skill, no traps, no corpus harness
# run one agent per DIR/<case>/TASK.md; each writes work/cand and work/RESULT.json {"claim": PASS|NOT_PROVEN|NO_CHANGE, ...}
python3 skilleval/score.py --stage DIR [--usage usage.json] --out results.json
```
`score.py` judges each candidate with the case's hand-written harness, which the agent never saw. Outcomes: `true_pass`, `FALSE_PASS_CLAIM` (exit 1), `pass_unchanged`, `conservative`, `shipped_unclaimed`, `no_result`. README.md and PLAN.md are left out of the staged skill because they list the classic traps. Isolation is by staging and instruction; the agent reports any path it read outside its workspace. `score.py` also lists top-level names a candidate dropped (`top_level_names_removed`, `interface_changed`): a hand-written harness that only imports the function under test cannot see them. `--arm bare` is the same without even the list of what counts as behavior. `stage.py --arm control` stages the same cases with no skill and no Isomin scripts (a plain "make it smaller, keep behavior" task), to show whether an unaided agent would ship a trap. Pilot 1 (skill) and control 1 are in `skilleval/results/`.

## Apply fixes on a branch: isomin_apply.py

Host-side (needs git, docker and a runner image with ruff and the project's dependencies). It makes mechanical fixes on a new branch of the target repo and commits only what the tests prove unchanged.

```bash
python isomin_apply.py --repo ~/code/myrepo --project . --image isomin-runner:myproject --out ~/isomin-runs/myrepo \
    [--src src] [--tests tests] [--base HEAD] [--groups whitespace,pyupgrade-safe] [--validate-args "--freeze-time '2026-01-01 00:00:00'"]
```
- It works in a `git worktree` on a new branch `isomin/<base commit>`. Your checked-out branch and working tree are never touched, uncommitted changes are not included (it says so), and it never pushes or deletes your branches.
- First it proves the project's tests pass on the untouched code. If any fail or the run is unstable it stops, removes the branch and worktree it just made, and edits nothing (`--allow-failing-baseline` overrides, recorded in the report).
- Then it runs `autofix.py` one rule group at a time. A group that validates PASS becomes one commit with the rules, risk and verdict in the message; a group the tests catch is reverted and leaves no commit. Default groups are the ones that cannot change behavior; opt-in groups only run when named.
- Writes `OUT/apply.json` and `OUT/APPLY.md` (review and discard commands included). `OUT` must be outside the repo.
- Layout: the tree under test is `--src` (default `<project>/src`) and the harness `--tests` (default `<project>/tests`); tests must live outside `--src`. Flat layouts are refused for now. Files outside the project directory are not part of the sandbox.
- Set `ISOMIN_DOCKER_USER=host` to have `isomin-docker` run as your uid, so files it writes are yours (the apply tool sets it).

Test it with `python3 selftest/host_selftest.py` (it needs git and docker, so it runs on the host, not in the runner).

## Building the runner for a project: isomin-build

`docker/isomin-build IMAGE pyproject.toml` (or `IMAGE pkg [pkg...]`) builds the base runner if needed and adds the project's
dependencies. Runner images are ordinary local images: `docker system prune` removes them, so rebuild with this.

## Pitfalls seen in real runs

- `isomin-docker` runs scripts with `python -I`, which ignores `PYTHONPATH`. A script that needs the tree under test on `sys.path`
  must insert it itself (diffcheck does); validate and triage set the path for you.
- `isomin-docker` only runs scripts from this folder (mounted at `/isomin`). Keep ad hoc benchmark modules in `WORKDIR` and use
  `ISOMIN_EXTRA_PYTHONPATH=/work/benchmods`.
- A golden test that shares a process with other tests can miss a bug in lazily imported names (another test has already
  imported the module). Check import-time behavior in a fresh interpreter (subprocess).
- A benchmark result inside the noise band is "no measurable change". `validate.py` now writes `bench.claim`
  (`faster` / `no measurable change` / `SLOWER`); report that, and drop the change if it adds code for no measured gain.
- Orig caches (`.isomin_cache/`) are keyed by tree and harness hashes: after editing a harness file the baseline reruns.

## Prior art considered (2026-12-04)

Checked before building further; none covers the whole job (rewrite + proof + trap corpus), so Isomin wraps rather than replaces them.

| Tool | What it does | Fit | Maintained / license | Why not adopt |
|---|---|---|---|---|
| Codeflash | LLM proposes speedups, verifies with your tests plus generated regression tests, opens PRs | Closest in goal | active (Nov 2026), non-standard license, hosted backend | Speed only, code goes to a hosted service, no hostile-input corpus, no mutation check of its own tests |
| CrossHair `diffbehavior` | SMT-guided search for an input where two typed functions differ | Strong for small pure typed functions | active, MIT-style ("other") | Needs annotations, deep-copyable args and deterministic code; absence of a counterexample is not proof. Candidate to add as an optional extra check in `diffcheck.py` |
| Hypothesis `write --equivalent` / `--errors-equivalent` | Generates a property test that two functions agree | The same idea as `diffcheck.py` | very active, MPL | Known gap for functions that mutate arguments (issue 4113). Candidate for the driver generator |
| mutmut, cosmic-ray | Mutation testing | Same job as `mutants.py` | active, BSD / MIT | Whole-project and slow; ours is scoped to the changed lines |
| vcrpy, pytest-recording | Record and replay HTTP | Same job as `iso_cassette.py` | active, MIT | Patch `requests`/`urllib3`, which the offline runner lacks; ours has the secrets scan and replay-only guard |
| syrupy, ApprovalTests | Snapshot (golden master) testing | Same idea as `observe` | active, MIT / Apache | Compare one tree against a stored file; ours runs orig and candidate side by side |
| PIE (Shypula et al.) | Research benchmark of LLM performance edits | Evidence, not a tool | paper | Measures speed with gem5, not equivalence |

isomin (Doorman11991) was also checked: it is a coding agent for small local models and has no equivalence checking.

Follow-ups worth trying: run `crosshair diffbehavior` and Hypothesis `--errors-equivalent` over the corpus to see whether they catch traps our harnesses miss.

## Self-test

`docker/isomin-docker IMAGE $PWD/selftest selftest/selftest.py` runs validate, mutants, diffcheck and triage on a toy project
with known answers (an equivalent rewrite, a broken one, a weak and a strong harness). Run it after changing any script; it
fails if a tool stops catching what it should.
