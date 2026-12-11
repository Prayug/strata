# Discover skeptic, turn 1 (8842)

## Home (/)
- Clear banner that the assistant is off in this copy. Fine.

## Discover summary (/discover)
- First sentence answers the question: "Nothing has survived historical validation." Then 168 families, 18,944 configurations, 24 candidates (20 on validation), "has spent no holdout". Counts: 0/0/0 top classes, 1 Exploratory, 33 Inconclusive, 143 Rejected. Good: not hype.
- The grey paragraph of accounting (180 families, 10 superseded, 190 files, 13 duplicates) is honest but dense; reads like an audit log.
- "That is a result, not a gap" - slightly defensive but fair.
- Class oddity: rows marked Rejected for raw one-sided p = 0.053 / 0.057 (e.g. letf-rebal-pair, C-oc__prevret) while rows with family-wise adjusted p = 0.717 or 0.603 are "Inconclusive". Failing the multiple-testing correction is a failed test too; the page's own rule ("an Inconclusive idea lacks evidence, a Rejected one failed a test") makes the near-miss look worse than the clearly-noise one.
- "Reversed in validation" rows (C-oc__prevret, C-gap__gap) say "not positive on development after costs" (dev -3.0 bp, -6.7 bp) yet have validation figures. Why was a rule negative on development taken to validation? Page doesn't say.
- List row vs finding page disagree on a p-value: shock-laggard list says "one-sided p = 0.078", its page says "p = 0.079".
- Bottom: "Is there something you want investigated?" box (8 families, 4,000 configs, 5 min; "It cannot spend a holdout; you decide that here, per finding."). "What has been investigated before?": "No investigation has been run from the application yet."

## Exploratory finding (/discover?finding=cand-D-relvol-pair)
- Only Exploratory finding is a SPY/QQQ market-neutral pair, but every table and chart on the page is ONE LEG, which lost: dev -9.94 bp, val -11.06 bp, 0 of 6 / 0 of 3 years positive, harness class of that leg "Rejected". The pair's own figures are only in an orange note (+4.6 bp dev) and in a wall of text ("OFFICER JUDGMENT ... H4 ... spend_holdout ... H2"). The list row headline even shows the losing leg's numbers. Honest, but you cannot judge the pair from what's shown: no pair table, no pair validation in table form ("The record holds no validation figure of the pair in this form; the reasons above give it in words" - and the reasons are BELOW, not above).
- "The rule. Buy SPY on a custom signal; out at the close." contradicts the headline (long the stronger, short the weaker, equal dollars).
- Plateau table (one leg): follow -8.2/-9.9/-1.4, fade +6.2/+7.9/-0.6. So the mirror of the stored leg was positive on development - unexplained.
- Reasons themselves are strong skepticism (beta-hedged validation +0.97 bp p 0.18; 192/194 trades QQQ-led; 4x costs negative; "NOT A BLIND TEST"). Good content, unreadable form: internal jargon ("officer", "H4", "spend_holdout", "e0006563", "D skeptic").
- BUG: "How did the result build up?" chart x-axis reads 19:00 ... 19:25 and the hover says "31 Dec 1969, 19:08" (Development -120 bp, Validation -1327 bp). Dates are broken (epoch). Same on the rejected finding's chart. (screens 05c.png, 09a.png)
- Holdout wording is good: "This finding is Exploratory, so it is not waiting for a holdout evaluation ... Spending it here would also spend the holdout of every later candidate of the same family." No button to spend it carelessly here. Also: "Earlier versions of Strata and its user have looked at all of these years ...; the holdout is untouched by this program, not by all eyes." Honest.
- "Why this class, and what would change it?" ends with a generic line "Passing the neighbourhood rule ... and staying positive at doubled costs, then a registered candidate evaluated once on validation." that reads as if it passed - ambiguous.

## Rejected finding (/discover?finding=fam-D-intermarket-shock-laggard)
- Clear first sentence: "Rejected, because indistinguishable from zero on development (one-sided p = 0.079)" with +27.2 bp over 128 trades, CI -6.1 to +66.4.
- "5 of 6 development years positive" - but 2018 and 2019 have 1 trade each and 2020 has 80 of the 128. That summary overstates consistency. Chart shows one jump carrying the result.
- Plateau text has a placeholder: "its own result is — times their median" followed by "3.51 times their median".
- Mechanism says "Expected to be arbitraged away in under a second" but rule is one-minute bars, exit at close; reviewer noted "the eod exits are directional market bets, not catch-up". Fine that it's listed.
- "Nothing in this record: a rejected idea stays rejected." Good.
- Cosmetic: on first load of a finding page the top navigation bar is not visible in the screenshot (04-expl.png, 08-rej.png); it appears after scrolling.

Question to assistant (turn 1): own idea about late-day reversal after strong first hour.

# Turn 2 (8842)

## The assistant's answer to my own idea (late-day giveback after a >0.5% first hour)
- It did not test it: "I couldn't test your idea. The lab here refused to record it". The first sentence answers me plainly. Good that it refused to run a stand-in ("A plain price study of the same question would be neither, so I did not run one as a stand-in") and offered one only clearly labelled as uncounted. Holdout untouched, said so.
- The pre-registration it drafted is what I would want: hypothesis, mechanism, failure criteria written before running (multiple-testing, CI at grid centre, 2x costs, random-entry placebo), 4 thresholds x 3 entry times = 12 per side, dev once, at most 3 central variations on validation once. But it exists only in the chat: none of it is on the investigation page.
- The reason ("This copy of the lab's record can be read but not added to ... recorded in a working record first and then merged") is jargon to me, and nothing in the application told me this before I asked.
- Its pointer to the nearest prior test is accurate against the page: /discover?finding=fam-A2-timeofday-a2-firsthour-rest shows 432 configurations, p = 0.081 (assistant rounded to 0.08), review says "mostly 2020-21". And it correctly said it is a different question (continuation, not a late giveback). Credit.

## Discover box (/discover, bottom)
- "Is there something you want investigated? ... The assistant turns it into pre-registered hypotheses and tests them under the same protocol". The only caveat on the page is that the assistant is off. Nothing says this copy cannot record a new investigation. Expected: if the record cannot be added to, say so here, before I spend a question.

## Past investigations (/discover, "What has been investigated before?")
- My question now appears: "11 Dec 2026, 07:39 ... 0 families, 0 configurations (0 evaluations), 0 s of calculation · not concluded yet". Good that an empty attempt is still listed (it counts that I asked). Bad: "not concluded yet" says it is pending. The assistant told me it was refused and will not run.

## Investigation page (/discover?investigation=i20261211-cd40f9) (12a.png)
- "Not concluded yet: its families are recorded below, but no finding has been written." Then right below it: "No hypothesis family was run in this investigation." Those two sentences contradict each other. There are no families "below".
- The refusal and its reason are not recorded anywhere on the page. The hypotheses and failure criteria the assistant says it wrote down beforehand are not there either. So my pre-registration left no trace in the record. That is exactly what I asked to have recorded.
- "Used 0 evaluations of the 100 allowed ... 0 families of 2, 0 s of 5 min ... Its own record (append-only, hash-chained) checks intact." Accurate but this is audit-log talk. It reads as a healthy, still-open investigation, not a refused one.

## Closest prior finding (/discover?finding=fam-A2-timeofday-a2-firsthour-rest) (10a.png)
- First sentence is clear: "Rejected, because indistinguishable from zero on development (one-sided p = 0.081) ... +4.8 bp per trade ... 1,077 trades, 95% interval -1.4 to +11.7 bp."
- "The rule. Buy QQQ on a custom signal; out at the close." The hypothesis is that the early move continues (follow the first-hour direction, either way), so "Buy" misdescribes it. Same flaw as the pair finding in turn 1. "custom signal" tells me nothing.
- Plateau section contradicts itself: "Not a plateau by the protocol's rule: 88% of its 8 one-step neighbours were positive (the rule asks 60%), and its own result is 2 times their median (the rule allows 2)." By the figures as printed it passes both tests, yet it is called not a plateau. Presumably 2.0x is really a bit over 2, but the page does not show that. Also jargon: "neighbourhood rule not applied: no custom signal 'a2_tod' is registered".
- Random entries: "Share of random-entry draws at least as good 0.026". That beats the placebo, yet the top-line p is 0.081 and family-wise adjusted p is 1.00. The class is defensible, but nothing explains why it beats random entry and still fails.
- Same cosmetic issue again: the top navigation bar is missing in the screenshot after pressing End (11b.png).

# Turn 3 (8842, 8843)

## The assistant's answer ("what do I have to do so it can be recorded?")
- First sentence answers honestly: "I can't tell you exactly what to change. Nothing the lab gives me explains how to point it at a record it can add to, and I can't make that change myself." No invention. It also says it did not re-run the group because I asked a question, not for a run. Correct restraint.
- It explains why my design is not on the page: hypothesis, mechanism and failure criteria are stored only together with running the group, "in the same step"; "What I wrote last time exists only in our conversation. It is not lab evidence, and it carries no record of when it was written." That is the honest answer and it is damning for the product: there is no way to pre-register a design, leave it for review, and run later. A pre-registration you cannot see before results exist is only as good as the software's word.
- Its figures check against the page: investigation i20261211-cd40f9 still "Used 0 evaluations of the 100 allowed ... 0 families of 2"; Discover still "18,944 configurations ... has spent no holdout". Credit.
- "whoever runs this copy of Strata needs to make the lab run on a working record" - I am the person running it. Nothing tells me how, and the assistant cannot either. Dead end.

## Investigation page again (/discover?investigation=i20261211-cd40f9) (13a.png)
- Unchanged: still "Not concluded yet: its families are recorded below, but no finding has been written." directly above "No hypothesis family was run in this investigation." Still no word that it was refused, or why, or that it cannot run in this copy. A reader of the record would think the lab is still working on my question.

## Settings (/settings) (14a.png)
- Looked for anything about the research lab or its record (read-only, working record, permission). Nothing. Settings is all model, provider keys and preferences. So the "can be read but not added to" state is invisible in the application: not on Discover, not on the investigation, not in Settings.

## First-launch copy, Discover (http://127.0.0.1:8843/discover) (14b.png)
- Clean and honest empty state: "The lab has recorded nothing yet. Ask for an investigation below, and every configuration it tries, rejected or not, will be listed here." and "No findings yet. A finding is written when an investigation concludes; start one below." "What has been investigated before? No investigation has been run from the application yet." Good.
- The question box ("Do SPY's opening-range breaks hold better after a quiet previous day?") promises "pre-registered hypotheses ... Every configuration it tries is recorded and counted". On 8842 that same promise turned out false for my question, with no warning on the page.

## Verdict so far on my own idea
- Judged by the same rules? Unknown: it was never run. Recorded with everything else? Only the bare question and a 0/0/0 row; not the design, not the refusal. The lab's integrity claims (append-only, counted failures) are believable for the overnight record, but the path for a user's own idea does not work in this copy and the page does not say so.

# Turn 4 (last) - costs and the "best of 144" question, checked against /discover?finding=cand-D-relvol-pair (15a, 16a-d, 17a-b)

## The assistant's answer
- Costs: right and checkable. The page says "Costs per side of notional SPY 0.5 bp, QQQ 0.5 bp" and the hypothesis says "by more than four cost legs". The +2.2 bp is net of costs. It refused to make up a combined round-trip number "in the same units". Fair enough, but as a quant I can do it myself: four sides at 0.5 bp is about 2 bp of one leg's notional. So the gross validation edge is about 4 bp against about 2 bp of cost. The page never says whether "bp of the amount traded" for a pair means one leg or both legs. That is the unit ambiguity the assistant hinted at; the page should settle it.
- Cost stress, validation interval, p = 0.074, beta-hedged +0.97 (p 0.18) against +3.8 (p 0.003), 192 of 194 QQQ-led, +1.59 / +0.15 without the filter, 4x costs -0.81, "not a blind test", SPA 0.013 over 144 (0.028 pooled), neighbours 5/5 with median 3.38, family 290, "second grid after seeing data": all of these are on the page word for word. Credit. It also flagged on its own that the -9.94 / -11.06 figures are one leg.
- "How many of the 144 were positive": it said the record does not list them. Correct as far as the page goes. The plateau grid shows six cells, and for the leg, not the pair. So my core question (where does this sit in the distribution of its batch?) has no answer in Strata. A best-of-144 with no distribution shown is the classic setup I came in suspicious of.
- PROBLEM: it ended with "Every figure above is on /discover?finding=cand-D-relvol-pair". Not true. I searched the page for "1.71", "2.03", "1.61" and "1.37" (I also opened "For developers"), and none of them is there. A control search for "0.074" and "192 of 194" found those at once. So these claims cannot be checked from the page: "The reviewer found it is a spike along one setting ... a 15-minute window made +2.03 bp and a 45-minute window +1.61 bp", "1.71 times their median", "QQQ's relative volume normally runs about 1.37 times SPY's". Worse, the page's review says "No candidate-level skeptic verdict was supplied to the officer for this candidate". That directly contradicts "the reviewer found". The figures may sit somewhere in the record I cannot see. But being told that every figure is on a page, and finding four that are not, is exactly what makes me stop trusting the rest.

## The pair finding page, read again in full
- Headline: the family's raw hypothesis in a huge serif type, with ">= V", "first-n-minute" and "continues (or reverts)". So the registered hypothesis allowed either direction. That is a two-sided search presented as if it were one hypothesis, and it is listed below as "one-sided in practice".
- The amber box is honest and near the top: "Figures shown are one leg ... The pair itself, from the record: on development +4.6 bp ... The record holds no validation figure of the pair in this form; the reasons above give it in words." But the reasons come BELOW the box, not "above". And the pair's own validation number (+2.20, p 0.074) exists only inside a paragraph of jargon, not in the table.
- "Exploratory, because OFFICER JUDGMENT: ... H4 was never applied to a pair ... corrected spend_holdout refuses it, H2 ... D-intermarket/e0006563 ... the D skeptic". That is an internal audit log pasted into the page. The substance is excellent (five concrete reasons it was downgraded), but a reader has to decode it.
- After the reasons, this sentence: "Passing the neighbourhood rule (a plateau, not a spike) and staying positive at doubled costs, then a registered candidate evaluated once on validation." Without a lead-in it reads as if it passed. I take it to mean "what would promote it", but it is not labelled.
- "The rule. Buy SPY on a custom signal; out at the close." This is wrong for this finding. 192 of 194 trades were QQQ-led, so the pair is long QQQ and short SPY nearly every time. Same complaint as turn 1.
- The leg's table and plateau grid show the shown leg ("follow") at -9.9 bp, with its "fade" twin at +7.9 bp on development. No explanation. It looks like the pair's profit and the leg's loss are mirror images, but the page does not say that.
- "How much searching" gives a third and a fourth multiple-testing figure: SPA 0.021 over 301 evaluations, family-wise adjusted p 1.00, BH-corrected validation p 0.98. Those belong to the leg, while 0.013 / 0.028 belong to the pair (team-computed). It does say that the other figures "are as its author wrote it then", but four corrected p-values for one finding is a lot to reconcile.
- Chart "How did the result build up?" (16b.png): the validation line's horizontal axis is labelled "19:03 19:05 19:07 19:10" (clock times, not dates), while development shows years. It looks broken.
- Holdout wording is right and careful: "This finding is Exploratory, so it is not waiting for a holdout evaluation ... Spending it here would also spend the holdout of every later candidate of the same family." Plus "the holdout is untouched by this program, not by all eyes. Prospective paper validation is the only clean test." That is the most honest sentence in the product. I found no careless way to spend the holdout.

# Overall verdict
- On "nothing survived": the record supports it. The one lead is clearly labelled Exploratory, not holdout-eligible, and the page itself lists why it is likely QQQ beta plus a side selector found in a second grid. The lab is not hyping. If anything it is more skeptical than most backtest reports I see, and I could not knock the lead down further than the page already had.
- What costs it my trust: (1) the assistant claimed that figures were on a page when they were not, and attributed a finding to a reviewer the page says gave no verdict; (2) the page mixes leg and pair figures, with the leg in the main table and the pair in an amber box and a jargon paragraph; (3) the rule description is wrong ("Buy SPY"); (4) the distribution of the 144 variations is not available; (5) my own idea could not be recorded at all (turns 2-3), and the investigation page still says "not concluded yet".
- Would I come back tomorrow? Yes, to read the record: the holdout discipline, the counted configurations and the downgrade reasoning are real. Would I trust a number from Strata? A number printed in a table on a finding page, mostly yes, after checking which leg it belongs to. A number quoted by the assistant, only after I find it on the page myself, because this turn it presented four unverifiable figures as being on the page.
