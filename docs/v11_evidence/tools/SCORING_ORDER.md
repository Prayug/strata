# The order of the scoring, step by step

This is the order in which the sealed run is scored, with the exact commands. It was written before any sealed turn
was reconciled, judged or compared, from the instructions the tools were corrected to (`scoring_review/`). Its steps
were run end to end on a practice root three times by the agent that put the last round of corrections together, and
by the developer after each of the two sets of corrections made by hand. The conditions decision D12 added (the lock,
the random names, the audit before anything is collected) were tried with real calculators on practice questions
before the sealed calculators ran, and with each other role's agents before that role's sealed agents run. The rules of judgment it applies (D1 to D12 and their additions) are in
`eval/scoring_log.md`; every step taken is entered there when it is taken.

## Names

| name | what |
|---|---|
| `PY` | `<repo>/backend/.venv/bin/python`: the interpreter the calculators are given, by its full path |
| `TOOLS` | `<repo>/docs/v11_evidence/tools` (the workflow scripts in `TOOLS/wf`, the lock in `TOOLS/guard`) |
| `ROOT` | `<repo>/docs/v11_evidence/heldout_run`: the sealed run |
| `DATA` | `<repo>/data`: the folder that holds `market/datasets` (read only) |
| `S` | the session's scratch folder (the harness tells every agent of the session of it) |
| `IN` | `S/v11/inbox`: where the agents' folders are made (outside the repository and outside `ROOT`) |
| `P` | the folder in which the harness keeps each workflow run's records (`P/<run id>`) |
| `REC` | `<repo>/docs/v11_evidence/eval/agents`: the audit's records (counts only) |
| `AUD` | `S/v11/audit`: the audit's details files and printed counts (the details are not opened before the tally) |
| `OUT` | `S/v11/tally`: where the tally's files are written (outside `ROOT`) |

The four configurations, always named in this order: `rules reader-local tools-local tools-claude`.

Every tool is run as `PY -B TOOLS/<tool>` with `PYTHONDONTWRITEBYTECODE=1` set; the audit and the count across sides
as `PY -I -B` (`-I` does not read that variable). No `__pycache__` is left in `TOOLS`.

## What holds throughout

1. Nothing that holds a sealed question or an answer to one is opened, printed or searched before the tally has been
   printed: not the packets, not the batches, not a program, a note, a verdict file, a `trouble.txt`, a `.why.json`,
   a details file of the audit, an agent's record, nor anything under `ROOT/_judging`, `ROOT/_numbers`, `IN` or the
   folder of the first round set aside. The tools print counts, batch names, folder names and reasons of form only,
   and that is all that is read.
2. The machine is quiet while a tool runs reference programs (steps 2, 4 and 8): no model loaded, no build, no test
   run. The code freeze is checked before each step, and before every lock (`zsh S/v11/freeze/check.sh` prints
   "code OK (frozen)"; the lock closes that folder).
3. Every run of agents is a NEW run of its workflow, never a resumed one (a resumed run returns the earlier agent's
   answer). The model is "opus" for every agent; the effort is "medium" for calculators and "high" for judges,
   reconcilers and comparers. The scripts refuse anything else.
4. Every inbox root (one for each side of the calculators, one for the reconcilers, one for the comparers, one for
   each judges' letter) has a name of ten random hex characters, from
   `PY -c "import secrets; print(secrets.token_hex(5))"`. A judges' letter's root lies under a parent of its own with
   such a name too: `IN/<ten hex>/<ten hex>`. An agent is told its own folder and nothing else.
   Its instructions tell it to begin every command with `cd <its folder>/work &&` (a judge: its folder), never to go
   to another folder, and to use neither the scratch folder nor `/tmp`.
5. Agents work under the lock, and every run of agents is audited before anything of it is collected (see "A run of
   agents").
6. A tool's exit code 2 means "more work of the ordinary kind" (its last lines say which). Exit code 1 means a refusal
   or something a person must look at; nothing is forced past it. A batch that comes back a third time, a `CONFLICT`,
   a `STOP`, or a line beginning `D11:` is decided in the scoring log before anything else is done.
7. No tool is given `--rehearsal`, `--without-numbers`, `--allow-unfinished`, `--allow-different-questions`,
   `--allow-missing-reference`, `--sample` or `--source` on the sealed run.

## A run of agents

    zsh S/v11/freeze/check.sh
    zsh TOOLS/guard/lock.sh S <the inbox root of each role that is about to work>
    Workflow(TOOLS/wf/<script>, {...})        one new run or several, as the step says; wait until every one has ended
    zsh TOOLS/guard/unlock.sh S
    PY -B TOOLS/guard/closed_check.py S <the same roots>         (nothing was made at the closed levels meanwhile)
    PY -I -B TOOLS/guard/run_audit.py <role>_<n> <the role's inbox root> <calc|reconcile|compare|judge> <run id> [<run id> ...]
    PY -I -B TOOLS/guard/cross.py A=AUD/<side A's details> B=AUD/<side B's details> --inert S

`run_audit.py` (with `S`, `REPO`, `PY`, `TOOLS`, `P`, `REC` and `AUD` in the environment) composes the audit's command
and nothing else:

    PY -I -B TOOLS/agents_audit.py P/<run id> [P/<run id> ...] --folder "<the role's inbox root>/{batch}" \
        --allow DATA --allow PY --forbid <every other folder lying directly in IN> --forbid <repo>/docs --forbid S/v11/sealed \
        --record REC/<role>_<n>.json --details AUD/<role>_<n>.details.json  > AUD/<role>_<n>.out

The two `--allow` prefixes are given for the calculators, the reconcilers and the comparers, who read the price files
and run the interpreter. A judge is allowed nothing but its own folder. (This order's first writing gave every role's
audit the two prefixes; the judges' audit was made stricter on 2026-12-05, after the practice run of the judges and
before any sealed judge ran. The calculators' and reconcilers' sealed audits were run by hand with the command above.)

While the lock is on, the scratch folder, the level below it, `IN`, the roots given and every folder between `IN` and
a root can be neither listed nor written; every other folder and every file at those levels, `ROOT`, the folder of
the sealed questions and `REC` are closed altogether. No tool runs while it is on. The workflow scripts are launched
from the repository's copies.

The audit prints counts by class and the labels of the agents with something in a flagged class; its record gives
the number of agents, the model id the name "opus" resolved to and the effort each agent ran at, and these are entered
in the log. The count across sides is run for the calculators (sides A and B) and for the judges (letters A, B and C,
each letter's details under its own name); it prints counts and labels, never a path.

What the counts decide (rule 5 of D12, as it stands in the log; the details files are not opened):

- an agent with anything in `forbidden`, `other` or `inbox_root`, or whose records were not all read: its batch is
  set aside unread and done again by a fresh agent in a folder made anew;
- two agents of different sides (of different letters, for judges) that the count across sides puts in a pair: both
  batches are set aside unread and done again;
- anything else flagged (`above`, `elsewhere`, `relative`) stands; its counts are entered in the log, and the details
  are read after the tally and reported.

Setting a batch aside: its folder is moved, unopened, to `S/v11/set_aside/<role>_<batch>_<k>/` (a folder the lock
closes); the tool that made the folders is run again on the same root and makes the missing folder anew (a judge's
under a new name); the fresh agent works in a new run, under the lock, and is audited like any other.

## The reference set (steps 1 to 4; they need no configuration's answers and are done first)

Before step 1 (done; see the log): the first round of calculators was audited for information and set aside unread
(D12), and the conditions above were tried on practice questions.

1. Both sides are calculated: `PY -B TOOLS/numbers_inbox.py calc ROOT IN/<hex A> A` and `... IN/<hex B> B`, then, as
   runs of agents, new runs of
   `Workflow(TOOLS/wf/eval_numbers.js, {mode: "calc", inbox: "IN/<hex A>", batches: [...], data: "DATA", python: "PY", model: "opus", effort: "medium"})`
   (one side per run, at most ten batches per run; one run of each side works at a time). After the audit
   and the count across sides: `PY -B TOOLS/numbers_inbox.py calc-collect ROOT IN/<hex A> A` (and `... IN/<hex B> B`),
   until each says complete.
   - `TO_DO_AGAIN <batches>`: fresh calculators in a new run of agents, then this step again.
   - `DIFFERS <batches>`: a later file differs from the one already taken. No fresh calculator: decided in the log
     (`--replace <batch>` takes the later file; otherwise it is moved out by hand, unopened).
   - `CONFLICT: <batch>`: look at that folder's listing (names and sizes only), then this step again.
2. `PY -B TOOLS/numbers_reconcile.py ROOT --python PY`. Its last line says what is next:
   - "finish step 1": step 1.
   - "to fresh calculators" (a program did not run, does not run with the period, ignores it, or was refused; once per
     turn and cause, D6): `numbers_inbox.py calc` for both sides, fresh calculators on the new batches (`A90`...,
     `B90`...) as a run of agents, step 1's collecting, then this step again.
   - "to the reconcilers" (the two sides differ, D4, D4a, D4b, D4c): step 3.
   - "the set is fixed" (exit 0): step 5 onwards.
   - `STOP: a program did not end within 600 seconds, twice` (D2c): run it again when the machine is quiet;
     `--slow-is-failure` only if the same thing happens again.
3. `PY -B TOOLS/numbers_inbox.py reconcile ROOT IN/<hex R>`, then reconcilers as a run of agents:
   `Workflow(TOOLS/wf/eval_numbers.js, {mode: "reconcile", inbox: "IN/<hex R>", batches: ["reconcile_01", ...], data: "DATA", python: "PY", model: "opus", effort: "high"})`,
   then `PY -B TOOLS/numbers_inbox.py reconcile-collect ROOT IN/<hex R>` (`TO_DO_AGAIN`: fresh reconcilers).
4. `PY -B TOOLS/numbers_reconcile.py ROOT --python PY --apply`, read as step 2. A decision "none" beginning BOTH WRONG
   sends the turn once more to two fresh calculators (D6); a decision made on a file that was replaced since does not
   count (D6c) and the turn is listed again. Repeated until "the set is fixed". The hash of `reference.json` and the
   counts by source it prints are entered in the log. From then on the reference set does not change.

## Judging and comparing (they wait until every conversation of every configuration has ended and is exported)

5. `PY -B TOOLS/judge_split.py ROOT 12 rules reader-local tools-local tools-claude --max-bytes 150000`.
6. Letter A, then letter B, one after the other (D10). For each letter:
   - a root of its own under a parent of its own: `IN/<ten hex>/<ten hex>`;
   - `PY -B TOOLS/judge_inbox.py make ROOT <root> A` prints the folders after `FOLDERS`;
   - judges as runs of agents, new runs of at most 24 folders each:
     `Workflow(TOOLS/wf/eval_judge.js, {inbox: "<root>", batches: [<folder names>], counts: {<folder>: <turn files>}, model: "opus", effort: "high"})`
     (the audit's `--folder` is `"<root>/{batch}"`; the count across letters is run from letter B on);
   - `PY -B TOOLS/judge_inbox.py collect ROOT <root> A`. `TO_JUDGE_AGAIN <folders>`: fresh judges (a new run of agents),
     collect again. A file with reply-form faults only is given to a fresh judge once; if the second judge's file has
     the same faults it is taken and recorded (D3), unless it is not a fresh judge's (D3c, D3d). A line beginning
     `D11:` is a stop (D11a): that folder is given to no judge until it is decided in the log. When collect refuses
     because a folder was touched or is missing, the folders it names are moved away, `make` is run again, and collect
     is run once more before any folder is handed to a judge.
   - `make ... B` only when `collect ... A` has exited 0.
7. `PY -B TOOLS/judge_third_split.py ROOT 12 --max-bytes 150000`, then letter C as in step 6 (its own root and parent).
   When the first two judges differ nowhere, it says so and letter C has nothing to do.
8. `PY -B TOOLS/numbers_packets.py ROOT 12`, `PY -B TOOLS/numbers_inbox.py compare ROOT IN/<hex C>`, comparers as runs
   of agents:
   `Workflow(TOOLS/wf/eval_numbers.js, {mode: "compare", inbox: "IN/<hex C>", batches: ["cmp_01", ...], data: "DATA", python: "PY", model: "opus", effort: "high"})`,
   then `PY -B TOOLS/numbers_inbox.py compare-collect ROOT IN/<hex C> --python PY`.
   - `TO_DO_AGAIN`: fresh comparers. A `REFERENCE FAILED` note is checked by running the program again with the
     note's bounds (D2, D2a, D2b): it fails, the mark is taken and counted apart; it runs, fresh comparer.
   - `STOP at cmp_NN` (D2b, D2c): the interpreter, the price files or the machine; put right, then again.

## The tally (the first time any figure of a configuration is printed)

9. From a folder outside `ROOT`: `PY -B TOOLS/judge_tally.py ROOT --out OUT/rows.json --summary OUT/summary.json`.
   It refuses, with a sentence and no figure, while anything is missing (a turn not judged twice, a judged turn
   without a numbers mark, a measures row of the wrong kind).
10. `PY -I -B TOOLS/tally_crosscheck.py ROOT OUT/summary.json OUT/rows.json --python PY --keep OUT/crosscheck` must
    exit 0 (every key of the summary and every row recomputed from the root's own files, and compared with two tallies
    written separately from the registered documents: every difference explained by a documented choice). Only then
    `PY -B TOOLS/report_tables.py OUT/summary.json --rows OUT/rows.json` gives the report's tables.

After the tally the details files of the audits and the folder of the first round set aside may be opened, and what
they show is reported.
