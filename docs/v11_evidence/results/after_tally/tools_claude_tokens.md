# Model use of the `tools-claude` run, counted from its agents' transcripts

The run tool records no tokens for an outside assistant (`results/tally.out`: "an outside assistant's are stated by its
client"). The client here was the desktop application whose agents played the assistant. With every model reply of an
agent it records the usage the model reported. `scripts/wf_tokens.py` sums that over the agents of the two workflow runs
that made up the sealed `tools-claude` run: 56 assistant agents and 56 simulated users (two rounds over 28 shares of the
conversations), then 3 assistant agents and 1 simulated user for what was left. Its print, first taken on 2026-12-04 at
12:59 and taken again on 2026-12-06 with the same figures:

```
assistant: agents 59, model replies 797, input 1,594 + cache write 3,110,160 + cache read 59,647,165, output 461,778; models {'claude-opus-5-5': 797}
user: agents 57, model replies 168, input 336 + cache write 1,163,677 + cache read 7,257,170, output 28,997; models {'claude-opus-5-5': 168}
```

So the assistant's side took 797 model replies, 62,758,919 tokens in (59,647,165 of them read from cache) and 461,778
out, every reply from `claude-opus-5-5`. The simulated users are not part of the configuration; they are listed because
they were paid for in the same way.

The transcripts are the application's own files and are not in the repository, so this count cannot be made again from
the repository alone.

## What the assistant's tokens would cost at list price

Nothing was billed: the agents ran on the user's Claude plan. For comparison with a hosted model paid by the token, the
list prices of Claude Opus 5.5 are $4 per million input tokens and $20 per million output tokens; a cache read is $0.20
per million; a cache write costs 1.25 times the input price when kept 5 minutes and 2 times when kept an hour (the Claude
API reference bundled with the client, `shared/models.md` and `shared/prompt-caching.md`, read on 2026-12-04 and again on
2026-12-06).

| | tokens | cache kept 5 minutes | cache kept 1 hour |
| --- | --- | --- | --- |
| input, not cached | 1,594 | $0.01 | $0.01 |
| cache write | 3,110,160 | $15.55 | $24.88 |
| cache read | 59,647,165 | $11.93 | $11.93 |
| output | 461,778 | $9.24 | $9.24 |
| all | 63,220,697 | $36.72 | $46.05 |
| a turn (222 turns) | | 16.5 cents | 20.7 cents |

This is an estimate from token counts, not a measured cost. Which of the two cache prices would apply depends on the
client. An agent of the in-application kind, which sends one conversation at a time, would not have the same share of
cache reads: here each agent served several conversations in one context.
