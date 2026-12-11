# /discover — the research record (final build, sandbox copy on :8850)

Walked 09:43–09:55 PST. All work read-only except one click on "Run it again" (refused by the server; registry still 20,230 lines).
Scripts in this folder: count.py, merge.py, order.py, check.py (own reading of lab/*.jsonl, findings/*.json, program.json),
ov.mjs, fv.mjs, sec.mjs, kb*.mjs, ovf.mjs, e2s.mjs. Screenshots in this folder and f/.

## Headline figures vs my own reading of the lab folder
Page: 168 families, 18,944 configurations, 24 candidates, 20 evaluated on validation, no holdout spent, 177 findings (190 files, 13 merged),
20,230 evaluations, 180 families named, 10 superseded families, 2 with no finding (E2-options-structures/probe-straddle, smoke), 2 superseded candidates,
classes 0/0/0/1/33/143.
Mine (program.json family renames applied, superseded = source registry_live_repo_code_SUPERSEDED): identical on every count.
Merge groups (family + spec hash of each split's evaluation + class + figures): 13 pairs, the same pairs the page merges.
Order: 177 rows checked against (reversed in validation, class rank, dev trades < 100): 0 breaks; 9 reversed rows last; every class label = file's class.

## Figures: page vs registry (own reading of registry.jsonl)
cand-D-relvol-pair (leg e0006563 / e0007060), cand-A2-qqq-noise-band (e0001711 / e0002125), cand-A1-spy-vix-fade (e0002227 / e0002240),
cand-C-spy-after-down-day (e0001647 / e0001664), cand-A1-qqq-firstcandle (e0001060 / e0001068): trades, net, 2x, 4x, win rate, excess over drift,
worst day, 95% interval, evaluation id: 90 of 90 equal. Pair table vs sensitivity.pair_*: equal. Noise band per-year bars: 9 of 9 equal.
Options (cand-E2-spy-ironfly-6): units wrong, see D2.

## Timings (goto -> answer visible)
Overview: 871 ms, again 821 ms. Findings first open 1.3–2.4 s (relvol 2.4 s, noise band 2.3 s, firstcandle 2.3 s), again 0.81–0.84 s.
At 1100x700: 0.83–0.86 s.

## Defects
D1 serious, V13. "Run it again" on any finding: "Not everything reproduced; see below. A2-timeofday/e0001711: Method Not Allowed" (and e0002125).
  POST /api/lab/rerun/A2-timeofday%2Fe0001711 -> 405. Merged ids carry "team/eNNN"; route `@router.post("/rerun/{evaluation_id}")` (lab_api.py ~616)
  does not take a slash. Also the record is read-only, yet the button is offered and the lede says "Each rerun is recorded in the registry";
  "Under what assumptions?" says "“Run it again” above reproduces it from this page." Owner reads that the finding did not reproduce.
D2 serious, V13. Options findings (22 rows, e.g. /discover?finding=cand-E2-spy-ironfly-6): "Net per trade, after costs —", "95% interval +7.24 to +38.06 bp",
  "over its 241 sessions it ended at +5475 bp". Registry: net_usd 5,475.05, "average $30.42 a trade" — the vector is dollars; the page labels dollars as bp
  (and "1 bp is $1 per $10,000"). Also "It does not stay positive at doubled costs on development, so it cannot be more than exploratory" with no 2x figure,
  and "Against the drift: ... — per trade ... (interval +7.2 to +38.0 bp)". Cause: lab_api._split_figures / _cumulative bootstrap vec[0] whatever the asset.
D3 annoying, V13. List rows of validated options candidates say "not validated" (cand-E2-spy-ironfly-3, -6, cand-E1-qqq-0dte-follow, cand-E1-spy-0dte-follow);
  their pages show validation 226/236/145/104 trades. rowWords uses val_mean_bp only.
D4 annoying, V13. Read-only is said only at the question box, after all 177 rows. Top of page says nothing. The section lede still invites
  ("Describe an idea ... within 8 families, 4,000 configurations and 5 min of calculation"). Reason: "this copy's lab record is a merged program record:
  it can be read but not added to, so no evaluation can be recorded here (research is evaluated in a team's registry and merged again)" — jargon, and
  no instruction the owner can follow (V13_REPORT.md says: quit Strata, move data/lab aside; the page does not). Box and send button disabled: correct.
D5 annoying, V13. V13_REPORT.md tells the owner: Open "SPY/QQQ relative-volume pair" and "QQQ noise band" first. No row has these names. Search
  "SPY/QQQ relative-volume pair" -> "No finding matches. Clear the search or choose every class." "QQQ noise band" -> 4 rows, the right one 3rd.
D6 annoying, V13. Three candidates whose validation was attempted and refused (access.jsonl "aborted", registry validation row status "failed") read
  "It was not taken to validation." / "not validated": cand-B2-spy-vwapband-touch, cand-C-spy-prevret-custom, cand-F-iwm-logit-1000.
  Only B2 mentions the refusal, in a failure-mode line.
D7 annoying, V13 (record text shown verbatim). Overview and finding pages carry internal notes: "OFFICER JUDGMENT", "first officer" (33x on overview),
  "skeptic", "H2", "H4", "review M1", "spend_holdout", "check_custom fix", "DSR", "deflated Sharpe", file paths "fixes/A-engine-backtest.md",
  "review/engine/REVIEW.md" (44 ".md" on overview). Options answers repeat the PROVISIONAL paragraph twice. Longest list row note 1,802 characters.
D8 annoying, V13. "What would change it" is generic: noise band (1,050 trades) "More trades on development (at least 100)..."; relvol pair (already a validated
  candidate, pair 5/5 neighbours, +3.64 at 2x) "Passing the neighbourhood rule ... staying positive at doubled costs, then a registered candidate evaluated once on validation".
D9 annoying, V13 page. Back from a finding: list at the top (scroll container 7,814 -> 0) and class filter reset to every class.
D10 cosmetic, V13. Noise band rule: "between 09:31 and 15:30" while the signal's own setting is from 30 (10:00); words.ts customWords uses entry.from, not params.from.
D11 honest-but-awkward. Noise band failure mode "validation could not be evaluated because of a harness defect" beside a recorded validation (544 trades).
D12 honest-but-awkward. fam-A1-breakouts-A1-vol-break: "Rejected, because 78 trades on development (fewer than 100); OFFICER JUDGMENT: First officer's judgment retained (the rules give Inconclusive)".
D13 cosmetic, V13. Overview never says "simulated"; "bp" undefined on overview (defined on finding pages).
D14 cosmetic. 1100x700: options split table's Validation column cut off (table scrolls 1059/1036).
D15 cosmetic. A merged duplicate opened directly (fam-A2-timeofday-a2-noise-band) does not say it is shown as one row with cand-A2-qqq-noise-band; the "also recorded as" id is plain text.
D16 cosmetic. Pair rule lists "the legs' evaluations e0007056 and e0007057" (no team prefix) while the table shows the leg D-intermarket/e0006563 (same spec, another evaluation).
D17 cosmetic. Finding heading is the whole hypothesis plus "CANDIDATE RULES: ..." in display type; 8 titles start lower-case; ">=" symbols.

## Checked fine
Question box and send button disabled with the reason; no investigation listed ("No investigation has been run from the application yet").
No holdout figure anywhere; every holdout section says not waiting / no candidate; holdouts_spent 0 = no holdout access in access.jsonl.
Chart dates: development 4 Jan 2016–31 Dec 2021, validation 10 Jan 2022–31 Dec 2024; cumulative axes 2016–2024; options splits undated, said in words.
No claim of an edge; finding pages say "This is what the recorded history did under these rules; it is not a forecast."
Keyboard: skip link, nav, filter, search, then row links in order; focus ring visible; Enter on a row opens it; Escape does nothing (no dialog).
1100x700: no page-level horizontal overflow on overview or findings.
