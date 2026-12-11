# w7-assistant (users r2 BACKEND pass, "assistant" key): what was done

Files edited: backend/strata/plan/{toolkit,library,compare}.py, docs/MCP.md (also documents stale.level and uncommon), tests/test_v13_fix4_assistant_r1.py,
tests/test_v13_fix4_assistant_w5.py, tests/test_v13_rs_results.py (updated to the corrected instructions, with a comment), new tests/test_v13_fix7_assistant2_r2.py.
Tests are SYNTHETIC records. Sandbox for reproduction: $S/sandbox/asst2-r2 (a cp -Rc copy of users2/plan_results, no market folder).

## Review-pass patches applied first
- w7-words patch 1: EXIT_KINDS legend (toolkit.py) now says the pre-7.2.3 "reach not recorded" case and the 7.2.4 "never carried out" case.
- w7-words patch 2: `exit_unfilled` on get_trades rows (toolkit `_trade_row`, from insight.unfilled_exit) and on the library trade
  row (library.trade_row, from exit_detail's `unfilled_price_exit`; None on older records).
- w7-tools13 patch 2: the `lab` tool's words ("the holdout's figures are never given to you: only the user spends it, on the findings page").
- w7-assistant patch 3: docs/MCP.md "Changed code" row (worker check before every job; data changed during a run).
- Tool list size still < 24,000 (test_v13_int_tools passes).

## A9: re-run provenance (real)
1. "Each claims to be a re-run of the other". Reproduced on the users' records with the snapshot code (snap_r2): 10 results had the
   subtitle "the same plan as X, run again", all 10 in 5 mutual pairs (0356e5685318/bca850192365, 09541381a8ba/323563aff661,
   35320e290857/7299c407bfaa, 5d035b108081/7938e842d0b7, 6af032d47cd7/76f7f97cc1f7). Root: library._sibling picked an identical plan
   regardless of time. Change: an identical plan is a sibling only when stored EARLIER (created, then id). After: 5 such subtitles, none
   mutual. Test test_only_the_later_of_two_identical_runs_says_it_is_the_same_plan_run_again: FAILS without the fix (seen, in a scratch copy).
2. "Re-runs made with a button are labelled 'Made in one session of the website's research assistant'". Root: the page's
   /api/plan/run and the website's assistant share one toolkit (origin via "website"), so nothing told them apart. Change: Toolkit.made_by(who)
   (thread-local context) writes `origin.by` = "page" on results stored inside it; library._source_of gives source_label
   "you, from a page of this website" (source stays "website" so today's page mapping does not break); group note/label
   "Made by you, from a page of this website." Test test_a_result_run_with_a_button_on_a_page_is_not_said_to_be_made_by_the_assistant
   (new functions: fails without). TAKES EFFECT only with the plan_api.py patch below (PATCHES FOR OTHERS 1); earlier records are unchanged
   (not recorded, nothing guessed).
3. NOT done: the re-run title from the changed plan's reading. The "(changed: ...)" title is built on the page
   (frontend resultActions.ts changedQuestion, the library page engineer's file) and stored as the question; the server has no short
   reading field to give (render.py is the studyback engineer's). Left for the owner / library engineer.

## C-3 `stale.level` (real; B1)
toolkit.with_stale_level / stale_with_level (read plan/affected.py's facts_of + stale_of_facts, not edited): "affected" when
engine_reasons holds more than its version sentence (a named correction applies, including "May be affected: ..."), or when sessions
were stored after an open-ended period (running it again would change it); "older" when only the version sentence. Used by
library.stale_of (Library entries, cards, result view, short view) and the toolkit (get_result, list_research). Users' sandbox: 137
older, 32 affected (no market folder, so no data-added sentences there). Tests: stale level unit + from a stored record (fail without:
functions absent).

## C-4 compare `uncommon` / `uncommon_words` (real; A5)
Reproduced: compare 155f0c393fc0,ecba5283709e (708 shared sessions) had no server word on the one session only the original traded,
and the pair verdict said "made exactly the same on every one, so there is no difference to test". The phrase "no session made a
difference" is the PAGE's (Compare.tsx:399, comparepage engineer), not the server's. Change (compare.py): view() returns
`uncommon` = [{id, label, sessions, net, dates (first 5)}] (sessions outside the ones all compared results traded; with two results,
the sessions only that one traded) and `uncommon_words`; the pair gains `alone` {a:{sessions,net}, b:{...}} and its "exactly the
same" verdict adds "Their totals differ only by what was traded alone: ...". compare_results (toolkit) carries uncommon/uncommon_words.
After, on the users' pair: uncommon = [{155f0c393fc0, "gross", 1 session, $535.00, 2025-03-31}]; words: "Outside the 708 sessions all
of them traded, gross traded 1 session that not all the others did (on 31 Mar 2025), for $535.00. On the shared sessions they made the
same, so their totals differ only by these." ($738 - $203 = $535: consistent.) Tests: pair verdict (FAILS without, seen) and uncommon.
No stored figure changes.

## C-6 `batch` (real; A10)
library.result_view gains `batch` = {"size": the call's settings, "stored": members stored, "compare": "/compare?ids=..."} (confirmed
backtests of the same run_backtests call, at most 12, nearest in the call's order, always including this one; None when fewer than 2).
Users' sandbox: 072f04881969 -> size 12, stored 12, compare of all 12. Test with synthetic heads (fails without: function absent).
The "Neighbouring settings were not run" sentence is in plan/insight.py (the words engineer's): PATCHES FOR OTHERS 2.

## Instructions (B2 / lead item 6)
INSTRUCTIONS point 5: "Asked for a short answer or just the number, give at most three sentences: the answer, its main limit, its page.
Say any statistical term you use in plain words. ... Link the result's `page` (...), but never say a figure is on a page." The old
"Every figure you quote must be on a page you link" is removed (it invited claims about pages the assistant cannot see). 4,854 bytes
(< 5,000 pinned). Updated the two tests that pinned the old sentence (test_v13_fix4_assistant_r1, _w5) to the new rule, with a comment.

## A18 (titles / comparison names): NOT done
Comparison names come from a batch label or the question (compare.view); naming from the plan needs a short plan reading the server does
not have (render.py, not mine) and a page change in the same pass. Not started.

## Stored results affected
None: no figure, trade or count of a stored result changes (new fields and words only). No affected.py entry needed.

## Tests run
- tests/test_v13_fix7_assistant2_r2.py: 8 passed (2 seen failing without the fix in $S/asst2_neg; the other 6 test new functions).
- Instructions/tool-list related: test_v13_fix4_assistant_r1, _w5, test_v11_toolagent, test_v11_mcp, test_v11_toolkit, test_v13_int_tools,
  test_v11_posteval_withheld: all passed (in the tree).
- Related set, 22 files, in a scratch copy ($S/asst2_run; test_v11_mcp, test_v11_toolkit, test_v12_lib_api, test_v12_library, test_v12_tools,
  test_v12_compare, test_v13_fix_b_compare, test_v13_fix_b_batch_next, test_v13_fix4_assistant_r1/_w5, test_v13_fix6_reporting,
  test_v13_fix7_tools13_review2, test_v13_fix7_words_exits, test_v13_int_tools, test_v13_rs_results, test_v13_fix3_stats_pairs,
  test_v11_toolagent, test_v11_posteval_withheld, test_v11_posteval_exit_basis, test_v13_int_b, test_v13_fix7_assistant_identity, the new file):
  438 run, 424 passed, 13 skipped, 1 failed: test_v13_rs_results' exact `stale` dict lacked the new `level`; updated (adds
  "level": "affected", with a comment), then test_v13_rs_results 14 passed.
- `.venv/bin/python -c "import strata.api.app"`: ok.

## PATCHES FOR OTHERS
1. backend/strata/api/plan_api.py (needed for A9 provenance to take effect; owner of plan_api.py):
   OLD:
```
    out = safely(go)
    return kit._answer(out["record"]) if "record" in out else out
```
   NEW:
```
    by = getattr(kit, "made_by", None)  # a person's button on a page, not the website's assistant (users r2 A9)
    with (by("page") if by else contextlib.nullcontext()):
        out = safely(go)
    return kit._answer(out["record"]) if "record" in out else out
```
   and OLD:
```
    if req.question:
        args["question"] = req.question
    return _tool(_kit().call(name, args))
```
   NEW:
```
    if req.question:
        args["question"] = req.question
    kit = _kit()
    with kit.made_by("page"):  # a person's button on a page, not the website's assistant (users r2 A9)
        return _tool(kit.call(name, args))
```
   (add `import contextlib` at the top). The fill job's run-again (`_start_fill_job`) is also a page action: wrap its toolkit run the same way.
2. backend/strata/plan/insight.py ("words" engineer), C-6: the finding must not say neighbouring settings were not run when they were:
   OLD:
```
    chosen = _choices(record)
    if chosen:
        out.append(_finding("choices", "plain", "One setting of the rule",
```
   NEW:
```
    chosen = _choices(record)
    ob = (record.get("origin") or {}).get("batch") if isinstance(record.get("origin"), dict) else None
    of = ob.get("of") if isinstance(ob, dict) and isinstance(ob.get("of"), int) else 0
    if chosen and of > 1:  # run as one of several settings together (users r2 A10, C-6): its neighbours WERE run
        out.append(_finding("choices", "caution", "One of several settings",
                            f"This is one of {of} settings run together ({'; '.join(chosen)}). If it was picked as the best of them after "
                            "seeing the results, part of its result is likely luck: the best of many looks good by chance. Compare them "
                            "all before reading much into this one.", {"choices": chosen, "batch_size": of}))
    elif chosen:
        out.append(_finding("choices", "plain", "One setting of the rule",
```
3. frontend (library page engineer), optional: `source_label` "you, from a page of this website" arrives with source "website"; the
   page may show it instead of MAKER_WORDS.website when present.

## Browser tests affected
None changed or run: no page file changed. New fields are additive (stale.level, uncommon, uncommon_words, batch on the result view,
exit_unfilled on trade rows, alone on pairs). The pair verdict text gains a sentence only when one result traded sessions the other did not.
