# Isomin eval (2026-12-05, python 3.12.16, ruff 0.17.6)

Tool-level scorecard over `corpus/`. No Claude calls. Reproduce: `docker/isomin-docker isomin-runner:latest "$PWD/corpus" corpus/eval.py --out /work/eval_latest.json --md /work/EVAL.md`

| Measure | Result |
|---|---|
| Cases / candidates | 55 / 135 |
| Gate: false PASS (a trap got PASS) | **0** |
| Gate: false FAIL (a good candidate did not PASS) | 0 |
| Weak-harness traps passed by validate AND diffcheck | **0** |
| Weak-harness traps validate missed, diffcheck caught | 6 |
| Blind scaffolded harness: traps caught (generated from orig alone, private functions included) | 43 of 73 (59%); cases not scaffolded: none |
| Blind scaffolded harness: good candidates failed | 0 |
| Autofix groups with corpus evidence | 14 of 14 |
| Autofix rule cases: safe patterns applied / traps held | 13 / 4 (of 17) |
| autofix ended PASS | 55 of 55 cases |
| autofix changed code / bytes saved | 9 cases / 292 bytes |
| Wall time (gate / blind / autofix / total) | 606.5s / 375.7s / 407.5s / 1389.8s |

Blind misses: real/b64_lenient:bad_no_validate, real/clamav_detections:bad_no_strip, real/clamav_detections:bad_prefix_no_sep, real/clamav_detections:bad_unanchored_end, real/clamav_summary:bad_first_wins, real/clamav_summary:bad_rsplit, real/clamp_temperature:bad_catch_all, real/clamp_temperature:bad_swapped_order, real/cron_matches:bad_eager, real/daily_returns:bad_first_of_day, real/daily_returns:bad_zero, real/holm_adjust:bad_no_running_max, real/holm_adjust:bad_tiebreak, real/host_in_scope:bad_no_len_check, real/host_in_scope:bad_no_rstrip, real/host_matches:bad_case, real/host_matches:bad_empty_label, real/host_matches:bad_endswith, real/md_inline:bad_link_first, real/md_inline:bad_quote_true, real/nikto_classify:bad_info_last, real/nikto_classify:bad_med_before_high, real/norm_company:bad_no_boundary, real/norm_title:bad_keep_seniority, real/strip_html:bad_no_dotall, real/title_level:bad_ascending, real/title_level:bad_lead_substring, real/title_level:bad_no_lower, real/when_ts:bad_day_no_zero, real/when_ts:bad_no_z

**Not evaluated:** the skill's own judgement (change selection, harness writing, reading results, verdict wording); size and runtime reduction of rewrites authored by Claude (autofix only here); AI cost and wall time of a skill run (no Claude calls were made); an agent that has not seen the corpus traps working through SKILL.md.
