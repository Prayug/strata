# What changed after the evaluation

The evaluation ran on a frozen copy of `backend/strata` (170 files, listed with their hashes in
`../results/frozen_code_files.sha256`). The tally was printed at 23:10:44 on 2026-12-05 (local time) and the freeze
ended there. This folder is the record of everything changed in the repository after that moment. None of it was
evaluated.

| file | what it is |
| --- | --- |
| `changes.diff` | every changed line, as a unified diff |
| `changed_files.md` | the files of `changes.diff` with their line counts; a data fixture is listed there by name and hash and is not printed in the diff |
| `reviews.md` | every finding of the reviews of these changes, with what was done about it |
| `tests_on_frozen_code.md` | the tests added after the evaluation, run against the frozen copy: which of them fail there, which is what a test of a correction should do |
| `reproductions.md` | the before and after of each corrected calculation on the stored history, from the developer's own runs, with the commands |
| `engine_and_repricing.json` | the figures behind the first table of `reproductions.md` |
| `inputs/` | the engine configuration and the two plans those runs used; they are the ones of the evaluation's turns `avery/av-22#3`, `emery/em-20#1` and `devon/dv-08#1` |
| `scripts/make_diff.py` | wrote `changes.diff` and `changed_files.md` |
| `scripts/verify_diff.py` | applies `changes.diff` in reverse to a copy of the repository's files and compares what comes out with the frozen copy and with the copy of the tree taken before the first change |
| `scripts/engine_and_repricing.py` | runs the engine and the independent re-pricing on one configuration and compares them trade by trade |
| `scripts/older_path_close_check.py` | runs one configuration through the older lab's own check of a result and prints what it says of the exits at the close |
| `scripts/capped_study.py` | runs the older lab's study that has more qualifying sessions than its stored list keeps, and prints what its answer counts |
| `scripts/spend_guard_probe.py` | stores a price, a limit or a table of prices that cannot be used and prints whether the spending guard still refuses; it asserts nothing, and was run against the code as evaluated and against the code as it is now |
| `session_tokens.md` | what the work took, in tokens, from the brief to the final checks: the developer's conversation and every agent, by model; the rounds after the evaluation one by one; and what the "subagent tokens" of the scoring log and the report measure |
| `scripts/session_tokens.py`, `scripts/round_tokens.py` | made the counts of `session_tokens.md` from the desktop application's records of the session, which are not in the repository |
| `final_suite_by_file.md` | the last run of the whole backend test suite on the code as it is now, test file by test file: how many tests ran, passed and were skipped |
| `scripts/suite_by_file.py` | made that table from the run's record, which is not in the repository |
| `wf/` | the scripts that set the reviewing and the correcting agents their tasks, in the order they ran. `0a` and `0b` are the two runs of the first corrections (the four gaps; the defects the evaluation exposed), copied here after the report's statements had been checked against their sources; `1` to `8` are the reviews and the rounds that followed. The last three take the list of changes to review as an argument, which is the `.args.json` beside each. Folders of the developer's machine are replaced by `<scratch>`, `<repository>` and `<home>`, and in the last two one pronoun for the developer was replaced by "the developer's"; nothing else differs from what ran |
| `report_checks/` | the script of each check of the report against its sources (`N_..._check.js`) and what its readers returned (`N_..._check.returned.json`), copied from the desktop application's record of each run, with the folders of this machine replaced by placeholders |

## How `changes.diff` was made

`scripts/make_diff.py` compares two things.

- `backend/strata` as it is now with the frozen copy the evaluation ran on. The frozen copy was unpacked from the
  archive made at the freeze; its files have the hashes of `../results/frozen_code_files.sha256`.
- Every other file of the repository that was modified after the tally with a copy of the whole tree taken at 23:31
  on 2026-12-05, before the first change. A file that copy does not hold is new.

Left out: this evidence folder (its own later files are named in the report and in the scoring log), the report
itself (`docs/V11_REPORT.md` and its appendix, which describe the changes and are not among them), the data folder,
installed packages, build output and caches.

One file in the diff is not a change anyone made: `benchmarks/frontend.jsonl` gains a line of timing each time the
browser tests run, written by a test that is older than V11.

The diff can be checked without the two copies: applied in reverse to the repository, it gives back files of
`backend/strata` whose hashes are those of `../results/frozen_code_files.sha256`. `scripts/verify_diff.py` does that,
and with the two copies it also compares every other file the diff names. Run on 2026-12-06 at 11:54, on the diff as made again
after the last correction of a user document: all 170 files of the list, and the 39 files outside `backend/strata`,
came back as they were.

## How the changes were checked

The changes were made in rounds. In each round one agent wrote a correction and another, which had not written it,
reproduced the before and the after with a program of its own and looked for what the correction had broken or
missed. Every round of review found something, and about half of what was found was older than the changes
themselves. `reviews.md` lists every finding. The last three reviews were of small corrections the developer made
directly, with no correcting agent. Two of those three corrections were found wrong by the review that followed
them, and the third lacked a test; that test was added, and it is the one thing here that nobody else has looked at.

`reproductions.md` holds the developer's runs of the corrected calculations, made after the corrections were
finished. The stored history is the developer's own market store as it ended on 2026-11-27; it is not part of the
repository.

A review that finds nothing more would not show that nothing is left, and these reviews did not reach that point.
