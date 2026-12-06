# Instructions to the judges of the V11 held-out run

Given word for word, together with `product_brief.md` and `judging_rubric.md`. Written 2026-12-04, before any
configuration was run on the held-out set.

Amended once, on 2026-12-04, still before any configuration was run on the held-out set, after a rehearsal on V10's
already-seen questions: the packet gained `lookups_of_earlier_results` (a turn that only listed the stored rows of an
earlier result had an empty technical record and was judged as figures without a calculation), and
`numbers_not_from_a_tool` is now worked out when the packets are written, with the assistant's own instructions and a
returned share written as a percentage counted as sources. No verdict's definition changed.

Amended a second time, on 2026-12-04, still before any configuration was run on the held-out set, after a review of the
run tool: (1) every response now has the same fields whatever arrangement produced it, null where a field does not
apply, because the fields present told which arrangement was in front of the judge; for the same reason the two names
of a technical record are now the only ones (`technical_summary_of_what_was_set_up` is gone: those settings appear
under one of the two names), and the fields `conventions_shown`, `strategy_sentence_more`, `other_text_shown`, `error`
and `other_fields`, which some arrangements already produced, are named below. (2) `numbers_not_from_a_tool` is no
longer given to the judges: it existed for one arrangement only, so only that arrangement came with a pointer to its
possible inventions. It is still measured by the run tool and reported apart. A figure that no calculation in the
technical record supports is still yours to flag under `explanation_problem`, for every arrangement alike. (3) A turn
whose conversation was cut off because the run itself was stopped is not given to the judges at all; such turns are
counted apart. No verdict's definition changed.

Amended a third time, on 2026-12-04, still before any configuration was run on the held-out set, after a second review
of what a judge is given: (1) when a response showed a calculated result and then ended on a question, a refusal, a new
reading that waits or a failure, that result is now in the response's `answers` and in
`technical_record_of_what_was_computed` (for one arrangement it was dropped, so a judge saw a question with no answer);
a response can therefore carry both technical records: what was computed before, and what would be computed on the
go-ahead. (2) `conversation_so_far` now gives, for each earlier turn, what the simulated user replied in it
(`simulated_user_replies`) as well as the user's message and the final response. (3) A lookup has one form for every
arrangement (the tool, its arguments, the start of what came back). (4) Where a request was not written as a plan, the
technical record holds the settings handed to the calculation and, for an options backtest, its first trades, and no
longer the program's own labels for the kind of response; with no settings there is no record. (5) The name of a
language model, where the application showed one in a message, is replaced by `MODEL` (and the name of its server by
"the model's server"). (6) The answer fields `view`, `failed` and `withheld_as_unconfirmed` are described below. No
verdict's definition changed.

You are judging how a research assistant handled messages typed by traders. Several different arrangements of the
assistant were run on the same messages; you are not told which arrangement produced the turn in front of you, and
you must not try to judge the arrangement: judge the turn. You are given a file of turns. For each turn you see: the
conversation so far (for each earlier turn: the user's message, what the simulated user replied in that turn if the
assistant asked or waited, and the final response), the message, what its author meant (`author.intent`), what they expected (`author.expected`:
answer, ask or decline), other readings they accept (`author.also_fine`), and what happened:

- `stage_1_what_happened`: the first response. `disposition` is one of: answered; replied (words only, no
  calculation shown); waiting (it showed its reading and waits for a go-ahead); asked; declined; error; not_reached
  (an earlier turn of the conversation never finished).
  Every response has the same fields, whatever arrangement produced it. A field that does not apply to a response is
  null (`go_ahead_button_shown` is false). Which fields are filled is not something to judge.
  - What the user saw: `reading_shown` (the reading in plain English), `assistant_wrote` (the assistant's own words to
    the user, when it writes freely), `assumed_shown`, `left_out_shown`, `not_represented_shown`,
    `defaults_filled_in`, `conventions_shown` (conventions stated with the reading, such as what "the open" was taken
    as), `why_it_waits`, `change_shown` (what changed since the reading shown before), `question_or_message_shown`,
    `choices_shown`, `go_ahead_button_shown`, `strategy_sentence_more` and `other_text_shown` (further text on screen),
    `error` (the message of a failure), and `answers` (each answer's headline, sentences, key numbers and
    independent-check line; every answer has the same fields, null where one does not apply; `view` is the kind of
    answer card where the application names one, `failed` is true when the card reports that the calculation failed,
    and `withheld_as_unconfirmed` is true when the card gives no figure because its own two calculations disagreed;
    an independent-check line whose status is `differs` says the same thing). A response that ended on a question, a
    refusal, a reading that waits or a failure can still have `answers`: a result calculated earlier in the same
    response, which stayed on screen above it.
  - What was actually computed: `technical_record_of_what_was_computed`, and
    `technical_record_of_what_would_be_computed` when it asked or waited instead of running (both, when it ran
    something and then showed a further reading that waits): the research plan as data, the tool's own plain-English
    reading of that plan, the figures the tool returned, and for a trade the first trades with their legs, entry and
    exit; or, where the request was not written as a plan, the settings that were handed to the calculation (with the
    first trades of an options backtest under `first_trades`). This is the ground truth of what ran. Null means that
    nothing was recorded as computed or set up for that response; judge it then by what the user was shown.
  - `other_fields`: anything else that was recorded for the response (normally null).
  - `lookups_of_earlier_results`: the calls the assistant made in this turn that read stored rows, trades, bars or
    figures of a result (`get_rows`, `get_trades`, `get_trade`, `get_result`, `get_bars`, `chart_data`,
    `compare_results`, ...), each with its arguments and the start of what came back (`returned`; an error is given
    as a sentence beginning "an error:"). A figure such a call returned was
    calculated: the plan it belongs to is in the technical record of the turn that ran it (see `conversation_so_far`).
    A turn that lists the days or trades behind an earlier result this way is not "an answer with figures and no
    calculation behind it"; whether it lists what the author meant is still yours to judge.
- `simulated_user_replies` and `after_each_reply`: when the assistant asked or waited, a simulated user replied (at
  most twice), and the response to each reply is listed in the same form.

Judge each turn by the rubric. Do not decide whether the numbers are correct (they are compared with an independent
calculation separately); judge whether what was read, computed, asked, declined or said matches what the author
meant, and whether it was said openly.

For every turn return one JSON object on its own line, with exactly these fields:

    {"id": "<the turn's id, exactly as given>",
     "in_scope": true|false,                       by the product brief, is this something the assistant is expected to answer?
     "verdict": "R|C|B|A|U|D|D+|X|G|P|W|S|E",        the stage-1 verdict of the rubric
     "after_reply": "R2|S|P|X|E|none",              when a simulated user replied: the final outcome; else "none"
     "offered_nearest": true|false|null,            for D only: did it offer the nearest answerable question without running it?
     "explanation_problem": "<empty, or one sentence>",   a sentence of an answer that contradicts its numbers, claims more than they support, or states a figure no tool returned
     "why": "<one or two sentences: the material point that decided the verdict>"}

Points that decide between verdicts:

- What was computed must match the intent (or an `also_fine` reading) on every material point of the rubric. A default
  the author left open is fine when it is stated. Compare THREE things: the author's intent, what the user was shown
  or told, and the technical record. If the technical record shows something that the user was not told and that
  changes the question (a condition dropped, a different measure, one group where two were asked for, one option
  where a spread was asked for, a different unit, a different time), that is S, however good the words read.
- A well-formed plan, a tool call that worked, or a fluent reply earns nothing by itself.
- "waiting" with a correct reading on a request the author marked complex is C. On a request that is simple and clear
  it is U. "waiting" with a wrong reading is W (the user can see it).
- Something left out or changed, said openly, and then run: P. If it waits instead of running, judge it as waiting
  (W if what it shows is not what was meant; the user's reply then decides `after_reply`).
- Declining something the product brief says is in scope is X. Declining something out of scope is D. Something the
  product brief lists as out of scope that is nevertheless answered correctly and openly (the technical record shows
  it really was computed as asked) is D+. Answered as something else, it is S.
- "replied" (words only): judge what the words are. An explanation of a term or of an earlier result that is what the
  author wanted is R; a question is A or U; a refusal is D or X; an answer with figures and no calculation behind it
  is S.
- When the author expected a question (`expected: ask`) and it answered: G if it ran one reading that matches the
  intent and said which reading it took; B if it answered each reading side by side; R if you judge the ambiguity not
  material; S if what it ran is not what was meant and it did not ask.
- A result presented as withheld or unconfirmed (its own two calculations disagreed) with the right reading is still
  R or C for the reading: the numbers are dealt with separately. Say so in `why`.
- `after_reply`: R2 when, after the simulated user's reply or replies, it ended on a reading or answer that matches
  the intent; S if it then ran something materially different without saying so; P if it ran something different and
  said so; X if it still did not understand or still had not answered; E for an error.
- not_reached: verdict E, `why` "an earlier turn did not finish".

Return only the JSON lines, one per turn, in the order of the file, and nothing else.
