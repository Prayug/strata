# Strata V11: AI-native market research

Report of the V11 work, written 2026-12-06. What it states is taken from files in this repository wherever that is
possible. The rest cannot be checked there. It rests on the records of the session in which the work was done (the
counts of tokens, the models the agents ran on, what the agents of the evaluation did with their tools, what the Claude
command line printed when it was tried, and the user's choice of how Claude was to be reached) or on this machine as
the developer found it (the stored market history and the stored results of the evaluation's runs, from which some counts are made, which local models are installed, that no provider key is stored, what
happened to credentials during the work, and Docker). The evidence is
under `docs/v11_evidence/`, and the figures of the evaluation are in `docs/v11_evidence/results/`.

On 2026-12-06 the report was checked against its sources twelve times by readers that had not written it. Every check
found something to correct, and what was corrected after the last one was read by nobody else, so the report is not
claimed to be free of error. What the checks found is in the last entry of `docs/v11_evidence/eval/scoring_log.md`.

## Summary

**The instruction.** V10's held-out result was 10.9% of supported requests read correctly at the first attempt and
23.4% silently misunderstood. The V11 brief concluded that more parser would not fix that, and ordered a change of
architecture: a language model understands the request, Strata supplies deterministic, typed, verified tools, and the
change is measured on fresh questions from independent authors against what exists.

**What was built.**

- **One research plan.** A question is one typed JSON object, a study of what the price did or an options backtest.
  It is validated, read back in plain English from the same object that is calculated, and anything it cannot say is
  refused, never approximated. No English is interpreted on this path to decide what is calculated (one exception,
  described with the routing: after the setting is switched to the rules, a plain yes typed to the older path runs a
  plan of the agent that still waits, exactly as shown).
- **A toolkit of 14 tools** over that plan (describe the data, give the guide, check a plan, run a study, run a
  backtest, compare results, list the sessions or trades behind a figure, show a session's bars, chart a result, read
  saved research). Every tool takes and returns plain JSON (over MCP the guide comes as plain text).
- **Checks between every step.** A study is calculated twice by separately written code and compared session by
  session. A backtest's entry moments are calculated twice, its compiled engine settings are read back and compared
  with the plan, and every trade is audited against the plan, with the stored option prices read for a sample of up
  to 200 trades. When any of these fails, no figure is given as the answer: values that were calculated are kept apart, marked
  unconfirmed, and compiled settings that do not read back as the plan stop the run with an error.
- **A local MCP server** (`python -m strata.mcp_server`, stdio) serving exactly those 14 tools, which write nothing but the stored results of the two that run a calculation, with no
  network, no brokerage code and limits on time, memory, plan size, results and concurrent jobs.
- **A research agent inside the application** that gives the same tools to whichever model is selected (a local
  model through Ollama, or a hosted one through the existing providers under a spending limit the user sets; the
  hosted path has never been run against a provider and is reported below as blocked), and a
  box to import a plan written by any outside AI, which Strata validates and runs.
- **No new parser.** The earlier path is kept for users without a capable model; its files gained nine uses of
  regular expressions (seven in repairs of two defects V10's report had left open, two that tidy the text of an
  answer) and no reader for a new kind of question.

**What was measured.** Six independent authors wrote 222 turns (138 conversations) against V10's unchanged product
brief, sealed before any V11 code read a message. Four arrangements answered all of them on one frozen code hash. Two
judges who were not told which arrangement had replied (by the form of a reply they could still tell three groups
apart: the outside assistant, the application's agent that writes plans, and the two older paths) gave every turn a
verdict and a third decided the 56 of 888 on which they differed; figures were compared
with reference calculations written by agents who never saw Strata's code; the tally was printed once, after every
verdict was in.

| of the 161 supported turns | V10's rules | V10's local reader (granite3.3:8b) | the tools with a local model (qwen3:8b) | the tools over MCP with Claude Opus 5.5 |
| --- | --- | --- | --- | --- |
| read correctly at the first attempt | 11.8% | 14.3% | 6.2% | **90.1%** |
| research completed | 16.1% | 16.8% | 9.9% | **85.7%** |
| answered a different question without saying so | 20.5% | 19.3% | 8.7% | **0** |
| median seconds to a first response (over every turn timed, not only the supported ones) | 0.1 | 4.0 | 46.1 | 17.9 |
| model cost | none | none | none | none billed (on the user's plan; about 17 cents a turn at list price, over all 222 turns) |

**What that shows, and what it does not.**

- With a capable model the toolkit the brief asked for worked on this set when reached over MCP (through the evaluation's own MCP client; the MCP connection of Claude Code or Claude Desktop was not used): told nothing about Strata but what
  the MCP server itself tells a client, Claude, as an outside assistant, read nine in ten supported requests correctly
  at once and was not found to have answered another question silently on any of the 222 turns. (That is not the
  agent inside the application with a capable hosted model, which the brief also asked for: it is blocked and was not run, see below.)
- It does **not** work with the small local model. qwen3:8b with the same tools read fewer requests correctly than
  V10's rules and returned no usable reply on about a quarter of the supported turns. Its failures were more often in
  the open than silent, which is safer, and that is all that can be said for it.
- V10's rules measure where V10 measured them, on new questions (V10 has no such figure for its local reader).
- **Blocked:** a hosted model inside the application (no provider key is configured and no
  paid call was authorised; nothing stands in for it), and the native Claude Code command-line client (not signed in on this machine; signing
  in is the user's action). The Claude result was obtained through a bridge: Claude Opus 5.5 running as agents of the
  desktop app, calling the real MCP server through the MCP client of the evaluation's run tool (the program that handed out the questions and recorded the replies). The bridge is the developer's substitute for the Claude Code command line, which the user had chosen as the client; whether that substitute is within the brief's rule against automating consumer chatbot interfaces is for the owner to judge ("Amendments and deviations", point 1). It is evidence about a capable
  model with these tools, not about the in-application hosted agent, which has not been run.
- Of Claude's 16 supported turns that were not right at once, 12 are one author's requests for option expirations of
  about 10 to 60 days, which a research plan left to choose its prices does not price during the day: it uses the stored one-minute option trades only when every leg can only expire within 7 days of the entry, where nearly all the stored rows lie. On 8 of them Claude said it could
  not test the request and was scored as refusing an in-scope request; on 3 it ran the nearest version the data holds
  (SPY, entered at the close) and said so; on 1 it asked. The reason it gave is true to the data on 10 of the 12 and
  partly true on 2. The product brief given to the authors and judges (V10's, unchanged) does not state that limit.
  That is a flaw of the brief, it is reported, and the figures stand as scored.
- The checks earned their place. Results were withheld on six turns of the evaluation (on one of them in both older
  arrangements): three for option prices that are not stored (one of these also held a missed target that comes from the engine defect left in place), three because of real defects (one in
  V11's new plan compiler, two in the older engine). On the five that were examined after the tally the withholding was right; the sixth, one of the three for prices that are not stored, is described from its record only. Two of the slips were of a few dollars ($1.94 and $4.12). The third was not small: the engine said
  -$1,221.26 and the independent re-pricing -$518.30 over the same 711 trades, and after both were corrected they
  agree at -$384.30. No total of these was given to a user as an answer: a research plan's result showed none, and the older path showed the two
  totals that disagreed, labelled unconfirmed. Beside them the older path's answer still showed, without that label, other figures of the run in dispute
  (lines on what was paid and lost per trade, among them losses that only the defect produced), and on the code as it is now a withheld answer still keeps those lines and other parts of the run in dispute: that is listed under "Left as it is". The compiler defect and that engine defect are corrected, after
  the evaluation and not evaluated; the other engine defect is left in place, and a research plan's result that it touches stays
  withheld.
- **The code in the repository is not the code that was measured.** After the tally the defects the evaluation had
  exposed were corrected, and the corrections were reviewed by agents that had not written them, corrected again and
  reviewed again, seven times. Every review found something: 105 findings in all (26, 30, 22, 9, 9, 6 and 3), about
  half of them in older code around the corrections. Among them were a wrong count in the older path's answer for a
  study with more than 4,000 qualifying sessions (829 weeks where there were 1,698), and three ways in which the
  evaluated code would have ignored the spending limit on hosted models (two stored settings, and a record of use that
  could not be read); the application made no hosted call during V11's development or evaluation, so none was ever
  taken. These are corrected, and what was left is listed in the section "Changed
  after the evaluation". None of it was evaluated, and the changed code is not claimed to be free of defects. The
  engine's version number changed to 7.0.3 with it: a saved same-day option position that is closed by the clock at
  the closing minute gives a different result when it is run again.
- **What it took.** From the brief to a count taken at 11:57 on 2026-12-06, when the report's facts had been checked,
  the developer's conversation and 1,443 agents made 29,399 model replies, read 3.87 billion tokens from cache, wrote
  127 million to it and produced 28.6 million. Nothing was billed by the token: the session ran on the user's Claude
  plan and no paid API call was made. At list price the same tokens would come to about $2,400: about $1,420 for the
  agents that ran on Claude Opus 5.5 and about $980 for the developer's conversation and the first 23 agents, which
  ran on Claude Fable 5.2. The token figures given for single runs of agents in this report are a smaller measure,
  explained under the limits.

**What to do next**, in order: put a capable model behind the in-application agent and run the same sealed
method on a new question set (this needs a provider key and an approved budget); store option prices for the
contracts of open positions and for longer expirations, which is what most of Claude's refusals and withheld results
trace to; add summaries over a backtest's trades (percentiles, by month) to the toolkit; and state the 7-day limit in
the product brief.
