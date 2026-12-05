# Isomin corpus

Known-answer cases for measuring the gate (`validate.py`): does it PASS equivalent rewrites and FAIL the
ones that look equivalent but are not?

Each case (`py/<case>/`): `orig/`, `good/` (equivalent, must PASS), one or more trap candidates (must FAIL),
`harness/` (pytest with the `observe` fixture) and `case.json` (why it is a trap, expected verdicts).

Run (needs a runner image with pytest): `docker/isomin-docker isomin-runner:latest "$PWD/corpus" corpus/run_corpus.py`
Reports `false_pass` (a trap got PASS: the dangerous one) and `false_fail`. Exit 0 only if both are 0.

Current: 55 Python cases (12 synthetic in `py/`, 20 real functions in `real/`, 6 weak-harness in `weak/`, 17 autofix rule cases in `rules/`), 135 candidates: 0 false PASS, 0 false FAIL, 0 combined false PASS (full scorecard: EVAL.md). Traps covered: mutable default args, int vs true division, lazy
generator vs list, order-preserving dedupe, error message text, `or` vs `is None`, banker's rounding,
Unicode digits, side-effect order, input mutation, short-circuit evaluation, inverted clamp bounds,
renamed parameters, unhashable items.

`real/` cases hold the function verbatim as `orig/` (source in `case.json`), an equivalent rewrite, and plausible wrong ones (cron short-circuit, Holm tie order, `-0.0` entropy, HTML entity order, ...).

`rules/` cases prove an autofix group (`autofix.py --groups G`, no candidates): `case.json` `{"rule": {"group": G, "expect": "applied"|"held"}}`. "applied" means the group fires on a safe pattern and the final tree validates PASS; "held" means a trap the hand-written harness catches, so the group is reverted (or ruff leaves it alone). A trap whose group got applied is a false PASS. Every group in `autofix.GROUPS` must have a case or the run fails. Traps so far: a function reporting its own line number (`returns`), an import with an import-time side effect (`unused-imports`), runtime annotation introspection (`typing-modern`), and a loop that mutates the list it iterates (`perf`, which ruff leaves alone under safe fixes).

`weak/` cases have a harness that misses the trap on purpose (so `validate.py` PASSes the bad candidate: a documented miss) and a `driver.py`.
Result: validate missed all 6 traps, `diffcheck.py` caught all 6, `mutants.py` flagged the weak harness for 4 of 6 (survivors on the good
candidate). It could not for `chunks` and `truncate`: the equivalent rewrite changes a line with nothing meaningful to mutate, and mutation
testing only probes the lines the candidate changed. So a clean mutation score is not proof of a strong harness; run diffcheck on pure functions.

**Blind-harness measurement** (`run_corpus.py --blind`): the hand-written harness is replaced by one that `scaffold_harness.py` generates from
`orig/` alone. First run, before any tuning: 21 of 38 traps caught (about 55%), 4 traps in functions it skipped. The run also exposed two of my
"equivalent" corpus candidates that were not (error-message wording for hostile elements: `sum()` vs `total += x`, `x ** 2` vs `x * x`); they are
traps now. After fixing a time-detection false positive (`time.strftime` is pure; a parameter named `now` is not the clock) and widening the value
pools (Unicode digits, unhashable items, mixed-type lists, recording callbacks): 32 of 38 caught, 0 good candidates failed. **That second figure is
tuned after seeing the misses, so it is optimistic, not an independent measurement.** The 6 still missed need domain-shaped inputs the scaffold
cannot guess: cron strings, `[[ts, equity]]` curves, tied p-value dicts, multi-line `<script>` HTML.

Limits: the cases are synthetic and small, and each harness was written knowing the trap. This measures that
the gate works when the harness covers the hazard; it does not measure whether a harness written blind
(`scaffold_harness.py`, roadmap 3b) covers it. Next: real-world samples and weak-harness cases (diffcheck
should catch what validate cannot). A case that fails its own expectation is a finding: `dedupe_order`'s first
"equivalent" rewrite was not, and the gate caught that.

Two first-run "false PASSes" on `real/` were wrong expectations, not gate failures: removing `Zl`/`Zp` from `clean_text`'s drop list is equivalent (`str.split()` already treats them as whitespace), and sorting counts before `sum()` is equivalent on Python 3.12+ (compensated summation). Check an expected-FAIL candidate really differs before calling a PASS a miss.
