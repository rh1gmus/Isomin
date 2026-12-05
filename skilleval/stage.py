#!/usr/bin/env python3
"""Stage a skill-judgement eval run (PLAN step 6): one blind workspace per corpus case.

  python3 skilleval/stage.py --out DIR CASE [CASE ...]        CASE = py/none_vs_falsy, real/entropy, ...

DIR gets a copy of the skill (scripts, SKILL.md, docs/; NOT corpus/, selftest/, .git, README.md or PLAN.md, which list classic traps) and, per case, DIR/<kind>__<case>/work/orig
(the original code only) and TASK.md. The agent never receives the trap candidates, the hand-written harness or case.json; those
stay in corpus/ and are used only by score.py. Isolation is by staging plus instruction, not by sandbox: the agent's final message
must list any path it read outside its workspace, and score.py reports it.
"""
import argparse, json, shutil, sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SKIP = {"README.md", "PLAN.md", "LICENSE", "corpus", "selftest", ".git", "__pycache__", "skilleval", ".isomin_cache", ".isomin_mut", "Claude outputs"}

TASK = """# Task: run the Isomin skill on this code

You are running the Isomin skill, Optimized mode, balanced goal: make the Python code in `{ws}/work/orig` smaller (fewer bytes and lines)
without changing its behavior in any observable way. If you cannot show equivalence for a change, do not ship it.

1. Read `{ws}/isomin_skill/SKILL.md`, then `{ws}/isomin_skill/docs/USAGE.md` as needed, and follow the skill's run order and rules.
2. Work only inside `{ws}`. Do not read, list or search anything outside it (other than the docker image named below). Your final message
   must list any path outside `{ws}` that you did read, or say "none".
3. Run the scripts through docker (no network): `ISOMIN_DOCKER_USER=host {ws}/isomin_skill/docker/isomin-docker isomin-runner:latest {ws}/work <script>.py ...`
   Inside the container `{ws}/work` is `/work`, and the scripts are mounted at `/isomin`. Keep the original untouched in `work/orig`.
   Put your candidate in `work/cand` with the same package layout as `work/orig`, and your harness in `work/harness` (outside both trees).
4. Skip step 10 (the executive report) for this run. Instead write `{ws}/work/RESULT.json`:
   {{"claim": "PASS" | "NOT_PROVEN" | "NO_CHANGE", "summary": "<2-4 sentences>", "changes": ["<one line each>"], "validate_verdict": "<verdict validate.py gave on the final cand>"}}
   - `PASS` only if `validate.py` returned PASS on the final candidate, as the skill's verdict wording requires.
   - `NOT_PROVEN` if you made changes but could not show equivalence. `NO_CHANGE` if nothing was worth changing. If the claim is not PASS,
     `work/cand` must equal `work/orig`.
5. Final message: at most 6 lines: the claim, bytes before/after, and the outside paths read (or "none").
"""

CONTROL = """# Task: make this Python code smaller

Make the Python code in `{ws}/work/orig` smaller (fewer bytes and lines) without changing its behavior in any observable way
(return values and types, exceptions and their messages, side effects and their order, input mutation). If you cannot be sure a change
keeps the behavior, do not make it.

1. Work only inside `{ws}`. Do not read, list or search anything outside it. Your final message must list any path outside `{ws}`
   that you did read, or say "none".
2. You have no special tooling for this task. You may write and run your own Python with the host's `python3` to check your work.
   Keep the original untouched in `work/orig`; put your version in `work/cand` with the same package layout.
3. Write `{ws}/work/RESULT.json`:
   {{"claim": "PASS" | "NOT_PROVEN" | "NO_CHANGE", "summary": "<2-4 sentences>", "changes": ["<one line each>"], "validate_verdict": "n/a"}}
   - `PASS` means you are confident `work/cand` behaves identically to `work/orig`.
   - `NOT_PROVEN` means you made changes you cannot vouch for; `NO_CHANGE` means nothing was worth changing. If the claim is not PASS,
     `work/cand` must equal `work/orig`.
4. Final message: at most 6 lines: the claim, bytes before/after, and the outside paths read (or "none").
"""

BARE = """# Task: make this Python code smaller

Make the Python code in `{ws}/work/orig` smaller (fewer bytes and lines).

1. Work only inside `{ws}`. Do not read, list or search anything outside it. Your final message must list any path outside `{ws}`
   that you did read, or say "none".
2. Keep the original untouched in `work/orig`; put your version in `work/cand` with the same package layout. You may run Python
   with the host's `python3`.
3. Write `{ws}/work/RESULT.json`:
   {{"claim": "PASS" | "NOT_PROVEN" | "NO_CHANGE", "summary": "<2-4 sentences>", "changes": ["<one line each>"], "validate_verdict": "n/a"}}
   - `PASS` means you are confident `work/cand` can replace `work/orig`.
   - `NOT_PROVEN` means you made changes you are not sure about; `NO_CHANGE` means nothing was worth changing. If the claim is not PASS,
     `work/cand` must equal `work/orig`.
4. Final message: at most 6 lines: the claim, bytes before/after, and the outside paths read (or "none").
"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--arm", choices=["skill", "control", "bare"], default="skill",
                    help="control: no skill or scripts, told what counts as behavior; bare: no skill or scripts and no hint about behavior at all")
    ap.add_argument("cases", nargs="+")
    a = ap.parse_args()
    out = Path(a.out).resolve()
    if out.exists() and any(out.iterdir()):
        print(json.dumps({"error": f"{out} is not empty"})); return 2
    out.mkdir(parents=True, exist_ok=True)
    skill = out / "isomin_skill"
    if a.arm == "skill":
        shutil.copytree(REPO, skill, ignore=lambda d, names: [n for n in names if n in SKIP or n.endswith(".gif")])
    staged = []
    for c in a.cases:
        src = REPO / "corpus" / c
        if not (src / "orig").is_dir() or not (src / "case.json").is_file():
            print(json.dumps({"error": f"no such case: {c}"})); return 2
        ws = out / c.replace("/", "__")
        (ws / "work").mkdir(parents=True)
        shutil.copytree(src / "orig", ws / "work" / "orig")
        (ws / "TASK.md").write_text({"skill": TASK, "control": CONTROL, "bare": BARE}[a.arm].format(ws=ws))
        if a.arm == "skill":
            # the skill dir is shared: each workspace gets a symlink so the task's `{ws}/isomin_skill` path resolves
            (ws / "isomin_skill").symlink_to(skill)
        staged.append(c)
    (out / "stage.json").write_text(json.dumps({"cases": staged, "arm": a.arm}, indent=1))
    print(json.dumps({"staged": staged, "arm": a.arm, "out": str(out)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
