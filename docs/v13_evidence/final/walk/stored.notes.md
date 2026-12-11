# Everything stored still opens — final build, copy of the owner's data (port 8850)

Started 09:42:59 PST, finished about 10:03 PST. Read-only: GET routes, page visits, Library filters and the ⌘K palette (no Run it again, no Re-run, no ask).

## 1. Sweep of every Library entry

- GET /api/lib/entries pages with `limit` and `offset` (backend/strata/api/lib_api.py:81). I took the 361 entries at 09:43 (offset 0 and 200): total 361, 361 distinct refs.
  By kind: run 269, notebook 48, backtest 28, study 13, conversation 3. Refs: run 269, notebook 48, result 41, conversation 3.
  Stale level: backtest affected 28; study affected 7, older 6; runs, notebooks and conversations have no `stale`.
- Script: sweep.mjs (one Chrome page at 1480x920; long-lived stream requests ignored; "settled" means no request in flight for 500 ms, waiting at most 10 s).
  Table: sweep.csv / sweep.json. Summary by kind: sweep_summary.csv.

| kind | n | /api >=400 | console err | error boundary | role=alert | not settled | redirected | no heading | settle median / p95 / max ms |
|---|---|---|---|---|---|---|---|---|---|
| study | 13 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 386 / 437 / 3122 (first page, cold) |
| backtest | 28 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 446 / 486 / 532 |
| notebook | 48 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 369 / 444 / 994 |
| run | 269 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 383 / 439 / 769 |
| conversation | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 342 / 342 / 402 |

All 361 entries open with no failed request, no console error and no error boundary.
Pages matching the words "could not", "not found" and so on are all honest text about stored content. Each class:
- backtests: "N sessions were skipped because the exit time does not exist on the exit session (it closes at 13:00)". Correct.
- studies: "2 sessions of the 8,525 in the period could not be judged and are left out". Correct.
- notebooks: "the remaining N could not be tested", "Days that could not be tested", "I couldn't turn that into a strategy". These are stored assistant messages.
- /ask/2bc6ac432dc2: "The review did not finish: TypeError: unsupported operand type(s) for /: 'int' and 'dict'". This is stored message 146, dated 2026-11-25, from a failed challenge run (9568942f6407, status error). It was already so before V13 and the page reports it faithfully.
- /ask/be928a7e231a: "The run did not finish: ... interrupted: server restarted while the job was running". This is the stored error of run bd7f0d89bc0f. Already so before V13.
- /ask/9049816fb402 shows only "There is no result in this conversation yet...". That is exactly its two stored messages (681, 682). Correct.
- The shortest run pages, such as /results/a63715a5e3b0 ("This run stopped before any trade was simulated ... The entry rules never fired"), come from runs stored with outcome needs_decision. Correct.

## 2. Looked at by eye (shots/)
- Studies: 6af0 (affected, engine 7.1.0), 227b (affected), 8485 (affected), 72f8, 19b9 and 7b07 (older).
  Each shows the one-line notice, a "What changed" that opens to the reasons, bars with ranges, a table of groups, the year and weekday sections, and a session list.
- Backtests: 12c8, a056 and 15ff (affected). Each shows the headline, the notice and What changed (named corrections, for example trade 289 in a gap of the stored strikes), win share and drawdown, "Where did the money go?", the P&L histogram, the month heatmap, the table by year, skipped sessions, and the 706-trade table.
- Notebooks: 9049, be92, 2bc6 and 3141 (older content, charts in "Variants compared"), plus d070.
- Runs: 4581 (an older study run: charts, sessions table, three warnings) and a637 (stopped to ask).
  Also 11a1 (covered call, SIMULATED: equity, drawdown, rolling Sharpe, buying power; the V13 notice "This run may be out of date. Its buy-and-hold figure (-10.02%) ...") and 3049.
- Conversations: e109, 7584 and 79c5. Each shows the question, the answer, "How I read your question", the supporting figures and the cautions.
- Not in the Library: portfolio 6a79 (/portfolio/… and its "Full results & trades" page /results/6a79… draw fully), optimization 3301 (/optimize/…), ml 272d (/ml/…), the lab sessions /lab/<sid>, /discover (190 finding files, matching lab/findings), /forward/<id>, /strategies and /findings.

## 3. Defects and findings
See the structured result. In short:
- A. "Out of date: no" in the Library includes all 269 older runs. Opening 147 of them shows "This run may be out of date." (V13)
- B. Three studies with no named correction carry the "affected" line: "a correction made since applies to it". Their only reasons are that no engine version was recorded and that 4 sessions were stored after their period. (V13)
- C. /results/<id> for runs of kind discovery, graph, experiment and optimization says "This run is marked finished, but no result is stored for it". A result is stored (discovery.json, graph.json, experiment.json, optimization.json), and GET /api/runs/<id> returns it. The ⌘K palette leads there for the discovery run. (The sentence is V13; before V13 the page read undefined.metrics.)
- D. Older backtests: What changed says "Its trades do not record how each one was closed (on time, at an older price, at settlement)", yet the same page says "Every trade was closed on time" and labels each row "Planned closing time, on time". (Honest by the rule in toolkit.ON_TIME_OLDER_RECORD, but the two sentences contradict each other on one page.)
- E. A conversation of 10 Dec shows "18% of this plan's seven-day allowance used; resets 1:00 PM." in the present tense. That is the stored usage of the old turn, and today it reads as the current usage. (V12, already so before V13.)
- F. 6af0: "That is 2.4 points higher than the 53.2%" and, lower on the same page, "a difference of 2.3 points or more". The same gap is rounded two ways. (Cosmetic.)

## 4. What the owner has, compared with what can be reached
Copy's own files at about 09:45 (other verifiers added results later; by 09:56 the Library had 367):
- plan_results: 41 records when the sweep began (28 backtests, 13 studies, 0 futures; all confirmed, none withheld). Every one is in the Library (/r/<id>). Two made by other verifiers during my sweep appeared in the Library by 09:56.
- app.db `runs`: 324.
  - backtest done 167 and study done 102 (= 269): Library "run" entries, plus the Backtests page (/results).
  - backtest error 1: /results list and notebook be928a7e231a.
  - portfolio 1: /portfolio list and /portfolio/<id>.
  - optimization 1: /optimize list and /optimize/<id>.
  - ml 1: /ml past runs and /ml/<id>.
  - graph 12, stress 2, challenge 3, hypothesis 1, discovery 1: reached through the notebooks or lab sessions whose messages name them (/ask/<sid>, /lab/<sid>). Graph 5de2b294b728 is the exception (see below).
  - hires 14: shown in the research workspace's performance view of the 7 target backtests. GET /api/backtests/<target>/hires keeps one report per setting, so for a target with 4 checks only the latest is shown.
  - experiment 9: 3 are named in notebook messages (/lab). 6 (47aac0fd8549, cc0212a16c08, 92ceb7956805, 2172eda000dc, 49eef0c84f9c, 0f80078cd12a) and graph 5de2b294b728 belong to notebooks that no longer exist in `sessions` (their trials' scope ids 94c65bc53083 … are absent). The Experiment registry links to /lab/<scope>, which shows "This notebook could not be opened / session not found".
    Their files are stored (results/<id>/experiment.json) but no page draws them. Typing /results/<id> gives the false "no result is stored" (C). Already so before V13: the notebooks were deleted earlier, and the files date from 26 Nov.
  - collector 6: /data?tab=collector and the notifications.
  - alpaca_access 2 and nl_eval 1: internal checks with no result folder; /results/<id> correctly says nothing is stored.
- app.db `sessions` 51: notebooks 48 and conversations 3, all in the Library. `messages` 524: shown inside them.
- `strategies` 7 on /strategies. `forward_experiments` 2 on /forward/<id>.
- `findings` 9: /findings shows 6. V13 merges records of the same finding (v5_api.py:186: same session, fingerprint, statement, evidence and why), so 2 and 3 are shown in 4 and 6 is shown in 7 with "repeats".
- `holdouts` 6: shown on the lab sessions. `canvases` 1: lab 2bc6ac432dc2.
- results/: 305 folders. 300 belong to runs above. 5 (t_auto, t_stated, t_study, t_tr0, t_tr7, dated 24 Nov) have no row in `runs`: no page reaches them and /api/runs/t_auto returns 404. Leftovers of a test from 24 Nov, already so before V13.
- lab/: registry.jsonl has 20,230 rows and /discover says "20,230 evaluations are recorded". findings/ has 190 files and /discover says "The record holds 190 finding files". Consistent.
