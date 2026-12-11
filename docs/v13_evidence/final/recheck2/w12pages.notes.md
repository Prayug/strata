# w12pages: independent check of commit 78ef996's ten page corrections (copy w12pages, 127.0.0.1:8857, offline), 11:54-12:02 PST
A key: BH and placebo now match stats.py placebo() docstring and _validation_bh / LAB.md 107,144-152. Other eight read; not refuted.
B: /api/lab/findings: 5 listed rows with dev_mean_bp>0 and dev_trades<100 not Inconclusive (all Rejected): b1-vix-spike, b1-gap-drive-exhaustion,
   C-gap__gap, b1-monday-red-friday, A1-vol-break; all 5 reasons carry "OFFICER JUDGMENT: First officer's judgment retained (the rules give Inconclusive)". True.
C: 60 bp rows dev "development ±x.xx bp per trade over N trades" vs registry metrics.mean_bp rounded to 2 dp: 60/60 (the 4 named among them).
   14 validation rows vs registry: 14/14. No 1-decimal row left. Options rows: 22/22 dev $ equal (ASCII "-$" vs "−" bp sign: cosmetic, older).
D: E1/E2 records: development figures commissions 163.80/503.99, slippage 1152.57/950.94 -> charged its own. No share text on those pages. A1-pdbreak keeps share text.
E: /results/36bee31938cd, 5adf55412baa, 3ccba5335897 (+9f3845ecbf6d): "May change: a correction made since applies to it." = Library row.
F: DEFECT. /results/ab5231ac3aa7 says "no notebook is recorded for the backtest it checks (3e6abeb525b5)" and "No page draws it".
   app.db messages 477/478 (session 6678a12aab56 "V7 acceptance ...") record run 3e6abeb525b5; /ask/6678a12aab56 Execution tab draws the check
   (0.1635 s, resting target and stop orders) = hires summary. "raw stored record below" is a link to /api/runs/ab5231ac3aa7 (it holds summary).
   No hires backtest config names a session (14 hires checked), so the linked case cannot be seen on this copy.
G: /results/bd7f0d89bc0f: "Run error: interrupted: server restarted while the job was running" / "Where it stopped: session 2021-12-27 (501/1496)" = app.db error/message.
H: Cmd+K "Optimise DEMOX" from / -> /optimize/3301e2916e27 (shows the study); "entry price" -> /ml/272d39f5cf89 (shows the ML run).
I: offline, button disabled "Nothing is sent while offline", "The last check made while online, on 11 Dec 2026, 09:52" = access/alpaca.json run_at 17:52:17Z; 4 requests = list of 4; no "tested ago".
J: plans of 30babe0c4459 and dc7c39b971eb equal (sorted JSON), engine 7.2.4 both, code_fingerprint 6fa72bf246cf7907 vs 5df0ace6f469ee5f.
   Page: "Run again from How often ... (changed: condition 1 ... -1 → -2) (11 Dec 2026, 09:46). Nothing was changed: ..." DEFECT (contradictory: the
   earlier record's question carries "(changed: ...)"; and the code that calculated it differs). 9944ffd314f8: no such sentence (plans differ). OK.
Random 10 (5 /results, 5 /r): all drew content, no page errors.
Server pid stopped; nothing listening on 8857.
