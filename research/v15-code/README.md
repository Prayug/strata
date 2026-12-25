# Strata V15: research of 24 December 2026

The question was whether there is a rule worth following that still makes money after costs on years nobody had looked at.
The answer is in `results/verdict.json`, the rules of the game in `PROTOCOL.md`, the log of the day in `STATUS.md`.

| Folder | What it holds |
|---|---|
| `kit` | the calculation kit: prices to packs, fills, costs, tests, the one-look evaluator, the program that opened the unseen years |
| `frozen` | every program that was sent to the unseen years, its independent second program, both slates, and `FINGERPRINTS.txt` |
| `results` | the trial register, every idea with its outcome, the shortlist, the two main tests, the rule cards, the account tests |
| `report` | `export.py` (stored results to `results`), `build.py` (the offline page), `check.py` (every figure on the page against its file), `tracker.py` (the page for the two unproven leads) |
| `forward` | how the one rule that passed is followed on paper from 28 December 2026 on; places no orders |
| `checks` | test runs as they were printed |

**No price series is in here.** Price data is licensed and stays on the owner's Mac. Trade lists are given without prices; one list for each day holds only what the rule did and its
result. Daily series, example charts and the finished pages (`V15_REPORT.html` and the tracking pages) are left out.

**Reworded or left out in these copies:** single real prices on the rule cards and in `results/issues.csv` (the move is given in percent), the price levels that showed the size of one
unit, the name of one public collection of quotes, remarks on how the terms of single websites were handled, notes of the workers about their own instructions, and notes about the
owner's computer and subscription. The rules, the figures and the verdict are those of the original.

**Which version was tested:** the last full test run was on change 5b264a6 of the owner's Mac. Its program is the same, file for file, as that of change 45ffd53 in this
repository; it only held an earlier copy of this folder besides.

**Two folder names were replaced** in these copies: `@V15_WORK@` stands for the working folder with packs, registers and desks, `@HOME@` for the home folder. The
fingerprints in `frozen/FINGERPRINTS.txt` belong to the files before that. Put the two names back and they match again.

**To repeat it:** unpack the price data, build the packs with `kit/build_packs.py` and `kit/build_24h.py`, run `kit/selftest.py`, then `kit/opening.py` with a slate from `frozen`.
With the results alone, `report/build.py` rebuilds the page as far as the files here reach, and `report/check.py` compares it with them.

The program of every single idea and the full record of the trials are in `desks.zip` beside the report on the owner's Mac, not in the repository.

These programs are separate from Strata itself. The known answers of the owner were worked out by Strata; the new rules were not.
