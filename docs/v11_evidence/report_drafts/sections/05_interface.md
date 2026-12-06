## The interface

V11 adds no new workspace. A question typed in the box on the first screen opens a notebook at `/ask/<id>`, the same page
V8 introduced, and the research agent's replies are drawn in it beside the older ones. The V8 answer-first layout is kept:
the answer in words first, then a few figures, one picture, the limits and where to go next, with the same three detail
levels (Answer, Explore, Technical details).
<!-- sources: frontend/src/main.tsx:15; frontend/src/main.tsx:42; frontend/src/pages/v8/Home.tsx:27-32; frontend/src/pages/v8/data.ts:54-58; frontend/src/pages/v8/NotebookPage.tsx:5-8; frontend/src/pages/v8/Notebook.tsx:73-107; frontend/src/pages/v8/Answer.tsx:1-5; frontend/src/pages/v8/Answer.tsx:122; docs/V8_REPORT.md:11-15; docs/V8_REPORT.md:30 -->

### An answer, in order

| on screen | what it holds | written by |
| --- | --- | --- |
| headline | the result record's own headline sentence (the headlines of several results joined) | the application, from the stored result |
| supporting sentences | for a study: the period and its number of sessions, how many sessions met each condition, how many could not be evaluated, and a comparison, baseline or interval; for a backtest: the period tested, how many sessions met the entry conditions and how many trades were opened, and how the options were priced; at most four for one result | the application |
| "Why it matters" | the model's explanation, kept only if every number in it was returned by a tool in this turn or typed by the user (but for the gaps of that check given under "The in-application agent"); otherwise dropped | the model, checked by the application |
| figures | at most six, all shown (as evaluated, five of the six were shown; an answer of the older path shows its first five); a figure with sessions behind it is a button that opens them in a side sheet | the application |
| verification line | what was checked, in the words of that kind of result: "The two calculations agree" (a study), "All checks passed" or, when no trade was opened, "The entry moments agree" (a backtest), "Not independently verified"; an answer on several results whose checks say different things shows a line for each. As evaluated the line read "Fully verified", "Partly verified" or "Not independently verified", as an answer of the older path still does | the application |
| one chart | the first chart of the results shown, of the shape the `chart_data` tool chose (bars, grouped bars, histogram, lines, table, or none) | the application |
| "What this cannot tell you" | the notes of the result record, at most eight | the application |
| "Where to go next" | the model's follow-up questions, at most four kept, each with its reason (a reason that states a number no tool returned is dropped, with the same gaps); a click asks one | the model, checked by the application |
<!-- sources: frontend/src/pages/v8/Answer.tsx:19-33; frontend/src/pages/v8/Answer.tsx:136-182; backend/strata/ai/toolagent.py:11-13; backend/strata/ai/toolagent.py:39; backend/strata/ai/toolagent.py:550-606; backend/strata/ai/toolagent.py:1257-1310; frontend/src/pages/v8/Notebook.tsx:356; frontend/src/pages/v8/PlanChart.tsx:1-3; frontend/src/pages/v8/PlanChart.tsx:306-314; frontend/src/pages/v8/Viz.tsx:484; backend/strata/plan/toolkit.py:1055-1099 -->

Under the answer comes the plan it ran, headed "How this was read". The model's step-by-step trace, the model's name, its
token counts, cost, seconds and number of calls, and the plan as JSON (with a Copy button) are behind one disclosure, "How
it was worked out: the steps, the model and the plan as data", closed by default. While a turn runs, one line says which
step the agent is on ("asking the model", "running run_study").
<!-- sources: frontend/src/pages/v8/PlanCard.tsx:78-133; frontend/src/pages/v8/PlanCard.tsx:183-192; frontend/src/pages/v8/Notebook.tsx:196-201; frontend/src/pages/v8/Notebook.tsx:311; backend/strata/ai/toolagent.py:811-815; backend/strata/ai/toolagent.py:958; backend/strata/ai/toolagent.py:990; backend/tests/test_v11_toolagent.py::test_the_progress_line_and_a_local_model_through_the_loop -->

### The plan on screen

The plan is shown as a list of labelled parts, each a short piece of ordinary English produced by the plan renderer, not
by the model: Instrument, Period, "Only sessions where", "What is measured", and for a trade Entry, Position, Leg, Exit,
Size, Costs, Prices and others. What the request did not say is listed under "Your request did not say, so this was
filled in" (for an imported plan, "The plan states these assumptions:"). Conventions (what a session is, which bars or
prices are used) follow in small type, then how far the result was verified.
<!-- sources: frontend/src/pages/v8/PlanCard.tsx:18-22; frontend/src/pages/v8/PlanCard.tsx:157-170; backend/strata/plan/render.py:932-955; backend/strata/plan/render.py:1273-1298; backend/strata/plan/result.py:342-346; backend/strata/ai/toolagent.py:1238-1247 -->

Each part can be clicked and rewritten in the user's own words. The words go to the server as the message, with a
`plan_edit` naming the part's place in the plan, its old text and the message the plan came from. The server tells the
model which part was rewritten, as what, and the whole plan as it was, and asks it to change only that part and show the
plan again before running it. The user's edit never runs directly: the turn is marked to wait, so whatever plan the model
writes comes back as a waiting plan, under the line "Here is how I read that. Run it?" and headed "Before I run this",
with every part whose text differs from the plan before marked "changed" and the line "You changed one part. Check every
part before it runs: a change to one part does not confirm the others." Run executes exactly the stored JSON of that plan,
with no model call; Discard drops it and says "Discarded: that plan was not run." A typed reply while a plan waits goes to
the model, which either runs the waiting plan as it is or writes a new one; a run the model asks for while a plan waits
does not run but becomes the new waiting plan. The old plan is then folded to one line, "Replaced by the changed plan that
follows; this one was not run.", with a link to show it.
<!-- sources: frontend/src/pages/v8/PlanCard.tsx:28-64; frontend/src/pages/v8/PlanCard.tsx:148; frontend/src/pages/v8/PlanCard.tsx:195-215; frontend/src/pages/v8/PlanCard.tsx:23-25; frontend/src/pages/v8/data.ts:28-33; backend/strata/ai/toolagent.py:44; backend/strata/ai/toolagent.py:841-864; backend/strata/ai/toolagent.py:729-738; backend/strata/ai/toolagent.py:879-897; backend/strata/ai/toolagent.py:1060-1072; backend/strata/ai/toolagent.py:1203-1229; backend/tests/test_v11_toolagent.py::test_plan_edit_rewrites_one_part_and_nothing_runs_until_confirmed; backend/tests/test_v11_toolagent.py::test_yes_typed_runs_the_waiting_plan_and_a_correction_shows_it_again_with_what_changed; backend/tests/test_v11_toolagent.py::test_a_decline_and_a_discard -->

Plans also wait when the setting "New research starts in" is "Review before running", and when the model itself proposes
rather than runs. Before any plan is shown for a go-ahead it passes the plan check, which now also applies the backtest
compiler's own refusals, so a go-ahead is not asked for a plan the compiler refuses before it has looked for entries (one refusal, more than
10,000 sessions that meet the entry conditions, still comes only from the run).
<!-- sources: backend/strata/ai/toolagent.py:855-856; backend/strata/ai/toolagent.py:1064-1067; backend/strata/ai/toolagent.py:1097-1101; backend/strata/ai/toolagent.py:926-933; frontend/src/pages/Settings.tsx:164-166; backend/tests/test_v11_toolagent.py::test_review_mode_shows_every_plan_first --> <!-- from the developer: the check_plan change (fact 8a) -->

A plan written elsewhere can be pasted under More, "Import a plan…". The text is sent as written to `/api/plan/check`.
A plan that cannot be calculated lists each problem with its path and the line "Nothing was calculated. Correct the
places listed above and check the plan again."; Add to notebook stays disabled. A valid plan is shown in parts first;
once added it waits in the notebook as "An imported plan, waiting for your go-ahead", with a reason saying it was written
outside the notebook.
<!-- sources: frontend/src/pages/v8/Notebook.tsx:341-355; frontend/src/pages/v8/PlanCard.tsx:218-281; backend/strata/api/plan_api.py:76-90; backend/strata/ai/toolagent.py:922-939; backend/tests/test_v11_toolagent.py::test_import_a_valid_and_an_invalid_plan -->

### Other replies

| reply | what it looks like |
| --- | --- |
| withheld result | a red box above the headline that says the result is withheld and why: "Withheld: the two calculations do not agree" for a study, how many checks failed for a backtest ("Withheld: 2 checks failed"), and for an answer on several results how many of them are withheld, with a line for each of those (as evaluated the box was headed "The independent check disagrees with this answer", as it still is on an answer of the older path); the headline begins "Withheld"; the sentences say that the two calculations disagree and where they first differ (for a backtest, how many of its checks failed and, for the first two, which); when every result of the answer is withheld, no figures and no chart; the unconfirmed values are shown only under the technical details, below a line that says they are not an answer; the plan card says "Withheld" |
| refusal | the model's reason, plain text, no headline; sentences of it that state a number no tool returned are dropped (with the same gaps); after plans the model could not get right, a note says the decline may be the model's difficulty |
| question from the agent | the question, with its options as buttons; a click sends the option as the reply |
| error | "No answer was made" in red, then the reason. When nothing was calculated in the turn, the message of a stopped turn says "Nothing was guessed." and then what to do (for example "Ask again, perhaps in other words."); a result calculated earlier in the turn is shown above it and the message says it stands as shown |
<!-- sources: frontend/src/pages/v8/Answer.tsx:128-135; backend/strata/ai/toolagent.py:609-634; backend/strata/ai/toolagent.py:1250-1251; backend/strata/ai/toolagent.py:1263-1264; backend/strata/ai/toolagent.py:1306; backend/strata/plan/result.py:353-358; backend/strata/plan/backtest.py:1268; frontend/src/pages/v8/PlanCard.tsx:66-69; backend/strata/ai/toolagent.py:1118-1135; frontend/src/pages/v8/Notebook.tsx:182-188; backend/strata/ai/toolagent.py:1108-1117; frontend/src/pages/v8/Notebook.tsx:96-101; backend/strata/ai/toolagent.py:1175-1181; backend/tests/test_v11_toolagent.py::test_a_withheld_result_gives_no_figure; backend/tests/test_v11_toolagent.py::test_the_tool_call_limit_keeps_a_result_already_calculated -->

Errors include: no tool-capable model set up (with where to choose one), a model that cannot be used (for example no
spending limit), a per-message limit reached (model calls, tool calls, seconds), three unusable tool calls in a row, too
many plans that could not be used, and a plain reply that stated figures no tool returned. A request the server refuses
outright (a Run on a plan that is no longer waiting) appears as a toast.
<!-- sources: backend/strata/ai/toolagent.py:848-854; backend/strata/ai/toolagent.py:951-962; backend/strata/ai/toolagent.py:983-1000; backend/strata/ai/toolagent.py:1016-1019; backend/strata/ai/toolagent.py:1166-1169; backend/strata/ai/toolagent.py:881-882; backend/strata/api/plan_api.py:38-44; frontend/src/pages/v8/data.ts:22-26 -->

### Settings

| setting | values | effect |
| --- | --- | --- |
| Who reads your requests (`llm.provider`) | Automatic, built-in only, or one provider | Automatic picks the first hosted provider with a key; a local Ollama model is used only when chosen here |
| How a question is answered (`ai.engine`) | Automatic, The research agent, The built-in readers | Automatic uses the agent when the active model can use tools |
| Hosted-model spending limit (`llm.spend_limit_usd`) | US$ per 30 days, default 0 | at 0 no hosted model is called; when the estimate reaches the limit, calls stop. Settings shows the amount used against the limit (added after the evaluation) |
| New research starts in (`ai.exec_mode`) | Quick research, Review before running | review makes every plan wait |
<!-- sources: frontend/src/pages/Settings.tsx:13-17; frontend/src/pages/Settings.tsx:130-166; backend/strata/ai/llm.py:540-555; backend/strata/ai/toolagent.py:94-102; backend/strata/ai/llm.py:125-161; backend/tests/test_v11_toolagent.py::test_a_hosted_model_with_no_spending_limit_gives_the_error_message -->

A local model counts as tool-capable only if its server lists tools among its capabilities. On this machine no hosted
provider key is configured, so the agent can only run with a local model chosen explicitly; the hosted path was not
called. Since the evaluation the Settings page shows, under the field for the limit, the amount used against it (or that
the amount could not be read) and names any model costed without a usable price; as evaluated it showed none of that,
although the server computed the amount. Its "Model usage (last 30 days)" panel lists calls and tokens, not dollars.
<!-- sources: backend/strata/ai/toolchat.py:54-67; backend/strata/ai/llm.py (status, spent_usd); frontend/src/pages/Settings.tsx:20-52 (SpendUsed) and its use under the field for the limit; frontend/e2e/zz_v11_settings.spec.ts; docs/v11_evidence/post_evaluation/changes.diff (frontend/src/pages/Settings.tsx) --> <!-- from the developer: no hosted key, no paid call (fact 2) -->

### Browser tests

`frontend/e2e/zz_v11.spec.ts` runs the built application against the seeded fixture store with a scripted test model that
answers from a script the test writes; the tools and the notebook are real.

| test | what it checks |
| --- | --- |
| (a, b, f) a direct answer with its plan; a figure opens its sessions; a part of the plan rewritten waits, then runs | headline, figures and chart; the plan card with four parts, "same" verification, the filled-in assumption; no plan JSON until the disclosure is opened, then the trace and the JSON; a figure opens a table of sessions; the period rewritten as "from 2022 on" comes back waiting, live, with only the period marked changed; Run gives a new answer and the waiting card stops being live |
| (c) a clarifying question is answered with a button | the question and an option button; the answer for that option |
| (d) what cannot be done is declined, with the reason | the reason shown, no headline |
| (e) a plan written elsewhere is imported, checked, added and run | an invalid plan lists problems and cannot be added; a valid one is shown, added as an imported waiting plan, and run |
| (g) a backtest says what was checked for a backtest; an answer on two results shows each one's own check (added after the evaluation) | the plan card and the check line of a backtest's answer read "All checks passed", with the sentence of a backtest and not that of a study; an answer on two backtests shows one check line per result |
<!-- sources: frontend/e2e/zz_v11.spec.ts:1-10; frontend/e2e/zz_v11.spec.ts:60-66; frontend/e2e/zz_v11.spec.ts::(a, b, f) a direct answer with its plan; a figure opens its sessions; a part of the plan rewritten waits, then runs; frontend/e2e/zz_v11.spec.ts::(c) a clarifying question is answered with a button; frontend/e2e/zz_v11.spec.ts::(d) what cannot be done is declined, with the reason; frontend/e2e/zz_v11.spec.ts::(e) a plan written elsewhere is imported, checked, added and run; frontend/playwright.config.ts:1-3; frontend/playwright.config.ts:36-43 --> <!-- a passing run: the browser tests were run on the code as it is now on 2026-12-06 (55 passed; "Tests" gives the run) -->

Two more files were added after the evaluation. `frontend/e2e/zz_v11_states.spec.ts` drives a withheld study and a
withheld backtest (each said to be withheld and why, with no figure and the plan still shown; the backtest's
unconfirmed net result is checked to be absent from the whole answer; for the study, the headline is checked to hold
neither of the two values at the first difference and the answer not to hold them in the form "X against Y";
and the line under the technical details that says the values there are not an answer is checked), a
model that fails, Discard and review mode; `frontend/e2e/zz_v11_settings.spec.ts` drives the spending line of the
Settings page.

Not covered in the browser: a typed correction that replaces a waiting plan, the step line while a turn runs, the
Explore level of an agent answer, the limits and follow-up sections (the script supplies a follow-up but nothing checks
it), the Settings controls other than the spending limit (the tests set the provider and the engine through the
settings route), a real model of any kind, and narrow screens. Several of these are covered by backend tests of the
agent, not by the browser. As evaluated, the four tests (a) to (e) were all there was: a withheld result, an error,
Discard, review mode, a backtest answer and an answer on several results were not driven in a browser.
<!-- sources: frontend/e2e/zz_v11.spec.ts:32-34; frontend/e2e/zz_v11.spec.ts:60-66; frontend/playwright.config.ts:29; backend/tests/test_v11_toolagent.py::test_a_withheld_result_gives_no_figure; backend/tests/test_v11_toolagent.py::test_a_decline_and_a_discard; backend/tests/test_v11_toolagent.py::test_review_mode_shows_every_plan_first; backend/tests/test_v11_toolagent.py::test_yes_typed_runs_the_waiting_plan_and_a_correction_shows_it_again_with_what_changed; backend/tests/test_v11_toolagent.py::test_the_progress_line_and_a_local_model_through_the_loop; backend/tests/test_v11_toolagent.py::test_a_backtest_answer_and_two_results_in_one_message -->
