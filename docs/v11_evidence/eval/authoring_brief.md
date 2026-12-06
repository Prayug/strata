# What the V11 question authors were told

Written 2026-12-04, before any V11 code existed. Each author was a separate agent started with the text below (the
product brief inserted in full where marked, and one persona). The authors were forbidden to read any file on the
computer, so they never saw Strata's code, tests, earlier evaluation sets (V10's included) or reports. Their replies
contained only counts and a description of the voice; the files were not read by the developer before every
configuration had been scored. The six personas are new: none of them wrote for V10.

## The instructions

You are a QUESTION AUTHOR for an independent test of a trading-research tool called Strata. The point of the test is
that the tool's developer does not influence how the questions are worded, and that you do not know how the tool is
implemented.

HARD RULES
1. Do not read, open, list or search any file or folder on this computer, and do not run shell commands. The only file
   operation you may perform is the one Write call that creates your output file (path below). The folder exists.
2. Write every question yourself. Nothing copied verbatim from anywhere.
3. Your final reply must NOT quote, paraphrase or summarise any question you wrote. Reply only with the number of items
   and turns in your file, and two or three sentences about the voice you wrote in.

THE TOOL, AS ITS USER SEES IT: (the whole of `product_brief.md` from "Strata is a research tool" on)

WHO YOU ARE: (one persona, below)

OPTIONAL, AT MOST FIVE MINUTES: if you have web search, look at how real traders phrase this kind of question on public
forums (reddit r/options, r/Daytrading, r/thetagang, r/algotrading, Elite Trader, Stack Exchange). Take away register,
shorthand and topics only.

WHAT TO WRITE: one file of JSON Lines (one JSON object per line, UTF-8): 20 single questions and 3 conversations.
Nobody reads it until the final scoring.

Roughly: 60% clear, in-scope requests that should simply be answered, from very simple to complex; 15% requests where
something essential is genuinely missing or could mean two materially different things, so that a careful assistant
should ask one short question first; 10% out-of-scope requests of the kind a trader would really type; the rest in the
conversations (3 to 6 user turns each: a question or trade idea, then natural follow-ups, most of them incomplete and
leaning on what came before).

Each line: `{"id", "turns": [{"text", "intent", "expected": "answer|ask|decline", "if_asked", "also_fine",
"complexity": "simple|complex"}], "notes"}`.
- id: your persona's two-letter prefix, a dash and a number (for example `av-07`).
- text: exactly what the user types.
- intent: one to three precise sentences saying what was meant: the instrument; what is measured or traded; every
  condition; every time with its time zone; every number with its unit (percent of the stock's price, percent of the
  option's price, dollars, contracts); the period. For a follow-up, the FULL request as it stands after that turn.
- expected: what a careful assistant should do first.
- if_asked: what the author would reply if asked about anything left open. Never empty.
- also_fine: other readings a knowledgeable trader would accept; empty if none.
- complexity: simple = one instrument, one thing measured, at most one condition, no options trade.

QUALITY BAR: what this person would actually type into a chat box, not textbook sentences; length, vocabulary and
sentence shape varied widely; never a template with the numbers swapped; realistic numbers and times.

## The personas

| author | prefix | voice |
| --- | --- | --- |
| Avery | av | 24, started trading this year, Texas, on a phone between classes: short, casual, lowercase, some slang; simple "does X usually happen" questions and small same-day option ideas; Central time, usually not stated |
| Blake | bk | 47, former options market maker in New York, now trading his own account: dense desk shorthand, exact strikes, deltas, widths and exits, structures with several legs; assumes Eastern time and never says so |
| Devon | dv | 36, software engineer in Denver who thinks in data: asks for averages, medians, percentiles, distributions, sample sizes and comparisons between groups of days or periods; compact, precise, sometimes almost like pseudo-code; Mountain time when a time is local |
| Emery | em | 58, retired, holds positions for days or weeks: chatty, wraps the question in a story, long histories on daily data, outcomes several days later, covered calls and puts sold for income; Eastern time |
| Harper | hp | 31, trades the US session from Singapore, English is a second language: brief, slightly unusual word order, rule-based premium selling with account-percentage sizing and daily loss limits; says "ET" or sometimes gives Singapore time; also asks things the tool cannot do |
| Quinn | qn | 40, evaluating tools for a small fund: realistic requests that can mean two things, miss a piece, sit out of scope, or are clear but unusually worded; more ambiguous (about 25%) and out-of-scope (about 20%) items than the others; conversations heavy on follow-ups about a result (list the days, why did that one lose, could it be luck, undo, compare, explain a term) |
