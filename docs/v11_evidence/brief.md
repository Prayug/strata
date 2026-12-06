<!-- The V11 brief, word for word as the user gave it on 2026-12-04. Kept here so that the report can be checked against it. -->

Strata V11 — AI-Native Market Research
Continue developing https://github.com/Prayug/strata.
V10 established that the existing natural-language approach does not generalize.
On 175 supported, previously unseen requests:

* 10.9% were understood correctly on the first attempt.
* 18.3% were understood correctly including clarification.
* 23.4% were silently misunderstood at some point.
* Only 13 of 26 independently audited price-history answers agreed.

We have spent several versions expanding custom parsers, semantic checks, interpretation layers, and fallback mechanisms. The held-out results demonstrate that continuing this approach is not sufficient.
Change the architectural direction.
1. Stop expanding the custom language parser
Do not add thousands of additional lines of regex, sentence patterns, keyword matching, or special-case interpretation logic.
Preserve the existing financial engines, historical datasets, independent verification systems, visualizations, and saved research.
The objective is to separate language intelligence from quantitative computation.
A capable language model should understand the user's request. Strata should provide deterministic tools that perform the requested research.
Do not require the model to rewrite the user's question into a sentence that another parser recognizes.
2. Turn Strata into an AI-accessible research toolkit
Expose the existing capabilities through a small, composable collection of strongly typed tools.
Illustrative tools:

* Get available historical data.
* Retrieve historical market observations.
* Define an event or condition.
* Filter historical sessions.
* Measure subsequent price movements.
* Calculate historical frequencies.
* Compare two groups of sessions.
* Analyze historical price paths.
* Find the time of a historical event.
* Construct an options strategy.
* Run a backtest.
* Inspect trades.
* Compare strategy variants.
* Verify a calculation.
* Generate a visualization.

Use existing implementations wherever possible.
Avoid creating a separate tool for every possible English question.
Tools should be composable enough to investigate new combinations of events, conditions, time windows, outcomes, and securities without modifying the language parser.
3. Implement an actual AI research agent
The model should receive the user's question, conversational context, available tools, and historical data capabilities.
It should be able to:

1. Understand the question.
2. Determine the necessary calculations.
3. Ask a focused clarification if necessary.
4. Construct a structured research plan.
5. Execute the relevant tools.
6. Inspect their results.
7. Verify the calculations.
8. Explain the answer.
9. Generate an appropriate visualization.
10. Continue the investigation through follow-up questions.

For example:
"When SPY is down at noon, how often does it recover by the close?"
The agent should identify the noon condition, select sessions where price is below the opening price, measure the closing price against the open, and calculate the historical frequency.
There should be no requirement for a hardcoded sentence pattern matching that exact question.
4. Build a composable query representation
Create one authoritative representation of:

* Instruments.
* Historical periods.
* Observations.
* Time references.
* Conditions.
* Comparisons.
* Measurements.
* Outcomes.
* Position definitions.
* Entry and exit rules.

Every interpreted condition must survive compilation into the calculation.
A validated plan must not be converted into an engine configuration that silently drops fields.
Add explicit checks between the research plan, compiled configuration, selected historical observations, and final answer.
Independently verifying the same incorrect interpretation is not sufficient.
5. Expose Strata through MCP
Investigate implementing a local Model Context Protocol server that exposes the research tools to compatible AI clients.
The goal is to allow an external AI assistant to investigate Strata's historical market data and execute validated backtests without depending on Strata's existing natural-language readers.
Support:

* Discovering available research tools.
* Inspecting historical data coverage.
* Running market studies.
* Running validated options strategies.
* Inspecting existing research.
* Retrieving historical trades.
* Returning structured numerical results.
* Retrieving evidence and visualization data.

Keep tools read-only with respect to brokerage accounts.
Restrict filesystem access, execution time, memory usage, query scope, and concurrent jobs.
Never expose provider credentials to an AI client.
Do not implement live trading.
Document connection instructions and actually test the integration with a compatible client if available.
6. Preserve the free workflow, but evaluate capable models
Previous experiments established that the available small local models do not reliably understand the full range of research questions.
Continue supporting Ollama and free local operation.
However, investigate the performance of capable hosted models through the existing provider architecture, with an explicit user-approved spending limit.
Do not make paid calls without approval.
If hosted credentials are unavailable, report that the relevant evaluation is blocked. Do not substitute mocked success or claim that another small-model experiment proves the architecture works.
Also provide a manual structured-plan import mechanism so an external AI can generate a research configuration that Strata can validate and execute.
Do not scrape or automate consumer chatbot interfaces to circumvent API access.
7. Make unsupported requests genuinely safe
If the user asks for a butterfly, do not run a single call.
If the user asks for a comparison, do not merge both comparison groups into one condition.
If the user asks for an average, do not calculate a probability.
If a condition cannot be represented, stop and explain the limitation.
Never substitute a supported calculation simply because it produces a result.
Require full confirmation after materially changing an uncertain interpretation. A correction to one condition does not confirm every other condition.
8. Keep the interface intuitive
Preserve the V8 answer-first experience.
The application should feel like a conversational research assistant, not a financial dashboard.
Show:

* The direct answer.
* The historical observations supporting it.
* One useful visualization.
* Important limitations.
* Contextual follow-up questions.

Allow the user to inspect and edit the research plan in ordinary English.
Keep advanced tools and financial statistics accessible but secondary.
Do not create another version-specific workspace.
9. Fix numerical reliability before trusting answers
Investigate every discrepancy in the V10 independent audit.
Ensure that:

* Every condition is actually applied.
* Time windows match their descriptions.
* Historical return anchors are correct.
* Denominators include the correct observations.
* Comparisons retain their separate groups.
* Option strategies preserve their actual structure.
* Risk explanations reflect the real maximum possible loss.
* Numerical results correspond to the user's original request.

If independent calculations disagree, withhold the result as unconfirmed rather than presenting it as reliable.
10. Measure the new architecture objectively
Use the V10 failures as a permanent regression set.
Before implementing the replacement, establish a fresh evaluation set using independent question authors.
Compare:

* Existing deterministic interpretation.
* Existing local-model interpretation.
* Direct structured tool planning with a local model.
* Direct structured tool planning with a capable hosted model, if authorized.
* Research completion after clarification.

Use identical questions and datasets for each configuration.
Measure interpretation accuracy, actual numerical correctness, silent failures, unsupported requests, latency, and model cost.
Do not reward producing valid JSON if the underlying question was misunderstood.
Do not claim improvement from passing previously seen questions.
Final objective
Strata should become a powerful historical market research engine that AI assistants can use.
Its value should come from the actual market dataset, deterministic options backtester, flexible research tools, interactive visualizations, and independently verifiable calculations.
Stop trying to recreate a general-purpose language model through custom parsing.
Build the best tools for a language model to use instead.
