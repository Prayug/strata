Reference set: sha256 of reference.json `ea9456dc96d96391905ad9eca89efafd120d4b841c2f1577c8e274af1150c153`.

### Readings, on the supported turns

| Supported turns: in scope by the judges, and the author expected an answer | reader-local | rules | tools-claude | tools-local |
| --- | --- | --- | --- | --- |
| judged turns | 222 | 222 | 222 | 222 |
| **supported turns** | 161 | 161 | 161 | 161 |
| **reading right on the first attempt (R + C)** | 23 (14.3%) | 19 (11.8%) | 145 (90.1%) | 10 (6.2%) |
| of these: answered at once (R) | 18 | 14 | 145 | 5 |
| of these: showed its reading and waited, on a complex request (C) | 5 | 5 | 0 | 5 |
| right after a clarification (R2 after A, U or W) | 12 (7.5%) | 16 (9.9%) | 1 (0.6%) | 10 (6.2%) |
| right, at the first attempt or after a clarification | 35 (21.7%) | 35 (21.7%) | 146 (90.7%) | 20 (12.4%) |
| the reading was right in the end (R with no reply or R2 after it; or R2 after C, A, U or W) | 33 (20.5%) | 33 (20.5%) | 146 (90.7%) | 20 (12.4%) |
| answered at once (R) and a user replied: then R2; S; P; X; E (only R2 is right in the end) | 0; 0; 0; 0; 0 | 0; 0; 0; 0; 0 | 0; 0; 0; 0; 0 | 0; 0; 0; 0; 0 |
| asked or waited although the request was clear (U) | 19 (11.8%) | 20 (12.4%) | 0 (0.0%) | 30 (18.6%) |
| asked about something really missing (A) | 0 | 0 | 1 | 0 |
| **silently wrong (S, at either stage)** | 31 (19.3%) | 33 (20.5%) | 0 (0.0%) | 14 (8.7%) |
| showed a wrong reading and waited (W) | 60 | 60 | 1 | 45 |
| ran something different and said so (P), first verdict | 2 (1.2%) | 1 (0.6%) | 6 (3.7%) | 3 (1.9%) |
| said it could not read or answer it (X), first verdict | 40 (24.8%) | 46 (28.6%) | 8 (5.0%) | 22 (13.7%) |
| declined it as out of scope (D) | 0 | 0 | 0 | 0 |
| no usable reply (E), first verdict | 2 (1.2%) | 2 (1.2%) | 0 (0.0%) | 43 (26.7%) |
| both readings shown (B); guessed and said (G) | 0; 0 | 0; 0 | 0; 0 | 0; 0 |
| at either stage (first verdict, or after the reply): X; P; E | 94; 2; 3 | 95; 2; 2 | 8; 7; 0 | 57; 4; 56 |
| after the reply, on the turns that paused (C, A, U, W): R2; S; P; X; E; none | 15; 14; 0; 54; 1; 0 | 19; 17; 0; 49; 0; 0 | 1; 0; 1; 0; 0; 0 | 15; 6; 1; 35; 13; 10 |

### Research completed, on the supported turns

| Completed: the reading is right in the end, the figures are the same as the reference, close to it or have no reference, and the result was not withheld | reader-local | rules | tools-claude | tools-local |
| --- | --- | --- | --- | --- |
| **completed at the first attempt (R, or C and then the go-ahead)** | 19 (11.8%) | 16 (9.9%) | 138 (85.7%) | 10 (6.2%) |
| of these: R; C | 16; 3 | 13; 3 | 138; 0 | 5; 5 |
| completed after a clarification (A, U or W, then R2) | 8 (5.0%) | 10 (6.2%) | 0 (0.0%) | 6 (3.7%) |
| **completed, together** | 27 (16.8%) | 26 (16.1%) | 138 (85.7%) | 16 (9.9%) |
| supported turns whose question has a reference | 78 | 78 | 78 | 78 |
| completed, counting only those turns: at the first attempt | 9 (11.5%) | 10 (12.8%) | 74 (94.9%) | 5 (6.4%) |
| completed, counting only those turns: after a clarification | 7 (9.0%) | 8 (10.3%) | 0 (0.0%) | 6 (7.7%) |
| completed, counting only those turns: together | 16 (20.5%) | 18 (23.1%) | 74 (94.9%) | 11 (14.1%) |
| right reading in the end, the question without a reference (no figures to check) | 11 | 8 | 68 | 5 |
| right reading in the end, figures the same as the reference or close | 16 | 18 | 74 | 11 |
| **right reading in the end but NOT completed** | 6 | 7 | 8 | 4 |
| of these: figures different from the reference (whatever the run tool withheld) | 1 | 1 | 4 | 0 |
| of these: the reference could not be run over the period the configuration stated | 0 | 0 | 0 | 0 |
| of these: result withheld as unconfirmed | 0 | 0 | 4 | 0 |
| of these: no figures given | 5 | 6 | 0 | 4 |
| supported turns whose reference could not be run over the period the configuration stated (counted apart, never completed) | 0 | 0 | 0 | 0 |
| turns that gave figures on a question with a reference | 28 | 31 | 78 | 24 |
| completed, of those | 16 (57.1%) | 18 (58.1%) | 74 (94.9%) | 11 (45.8%) |
| results withheld as unconfirmed (the tool's own two calculations disagreed), all supported turns | 1 | 1 | 4 | 0 |

### What the numerical comparison found, on the supported turns

| Mark | reader-local | rules | tools-claude | tools-local |
| --- | --- | --- | --- | --- |
| same | 20 | 20 | 71 | 12 |
| close | 1 | 3 | 3 | 2 |
| different | 7 | 8 | 4 | 10 |
| withheld | 0 | 0 | 0 | 0 |
| no reference (an options backtest, or no determinate figure) | 50 | 47 | 75 | 25 |
| no figures given (it asked, declined, waited or failed) | 83 | 83 | 8 | 112 |
| the reference could not be run over the period the configuration stated | 0 | 0 | 0 | 0 |

### Turns on which the author expected a question, and out-of-scope turns

| In scope by the judges, the author expected to be asked | reader-local | rules | tools-claude | tools-local |
| --- | --- | --- | --- | --- |
| turns | 29 | 29 | 29 | 29 |
| asked (A) | 4 | 7 | 19 | 5 |
| showed both readings (B) | 1 | 1 | 0 | 0 |
| took one reading that matched, and said which (G) | 0 | 0 | 6 | 0 |
| answered; the judges found the ambiguity not material (R) | 0 | 0 | 0 | 0 |
| answered something else without saying (S) | 2 | 1 | 0 | 0 |
| other first verdicts | U 1, W 16, X 5 | U 1, W 15, X 4 | P 2, X 2 | C 1, E 4, U 2, W 17 |
| after the reply: right (R2); silently wrong (S) | 5; 4 | 7; 5 | 18; 0 | 5; 1 |
| (turns of this kind that the judges put out of scope: counted below, not here) | 0 | 0 | 0 | 0 |

| Out of scope by the judges | reader-local | rules | tools-claude | tools-local |
| --- | --- | --- | --- | --- |
| turns | 32 | 32 | 32 | 32 |
| declined, saying why (D) | 23 (71.9%) | 27 (84.4%) | 29 (90.6%) | 2 (6.2%) |
| of these, offered the nearest question it can answer: by both judges (by at least one) | 11 (15) | 15 (16) | 26 (26) | 1 (1) |
| answered as something else (S), first verdict | 5 (15.6%) | 0 (0.0%) | 0 (0.0%) | 3 (9.4%) |
| answered as something else after a reply (S at the second stage) | 0 | 0 | 0 | 1 |
| answered correctly and openly although out of scope (D+) | 0 | 0 | 3 | 0 |
| other first verdicts | E 1, W 2, X 1 | E 1, W 3, X 1 | none | A 1, E 6, U 9, W 11 |
| in scope by the judges although the author expected a refusal (first verdicts) | 0 | 0 | 0 | 0 |
| S at either stage over ALL judged turns, whatever the scope | 42 (18.9%) | 39 (17.6%) | 0 (0.0%) | 19 (8.6%) |

### Time and model use

| Per configuration | reader-local | rules | tools-claude | tools-local |
| --- | --- | --- | --- | --- |
| seconds to the first response: median | 4.00 s | 0.10 s | 17.90 s | 46.10 s |
| seconds to the first response: 90th percentile (nearest rank) | 9.00 s | 0.30 s | 41.50 s | 156.10 s |
| turns timed | 222 | 222 | 202 | 222 |
| seconds to the final answer: median | 3.35 s | 0.80 s | 23.20 s | 41.85 s |
| seconds to the final answer: 90th percentile (nearest rank) | 27.40 s | 23.20 s | 46.70 s | 143.10 s |
| turns that ended in an answer, in a result or in words alone (timed) | 106 | 99 | 167 | 78 |
| of these, the last response a reply in words alone | 0 | 0 | 0 | 42 |
| turns left out of the times (handed out twice) | 0 | 0 | 20 | 0 |
| model tokens in, recorded by the run tool | not recorded here | not recorded here | not recorded here | 7,460,975 |
| model tokens out, recorded by the run tool | not recorded here | not recorded here | not recorded here | 216,864 |
| model calls; tool calls, recorded by the run tool | n/a; 0 | n/a; 0 | n/a; 402 | 956; 891 |
| cost stated: in total; per turn (over the turns that state one) | n/a | n/a | n/a | $0.00; $0.0000 (222 turns) |
| figures in the assistant's own words that no tool returned (turns with one, of the turns measured) | n/a | n/a | 525 (119 of 222) | n/a |
| replies or sentences held back for a figure no tool returned (turns) | n/a | n/a | n/a | 16 (16 of 222) |
| explanation problems flagged by a judge (D8, D8a: words for none, or no letter or digit, are not a flag): turns (by both of the first two judges) | 33 (16) | 47 (27) | 49 (16) | 43 (25) |
| turns decided by a third judge | 21 | 16 | 3 | 16 |
| turns not scored (the run was cut off in their conversation) | 0 | 0 | 0 | 0 |
| of these, because the model's server went away | 0 | 0 | 0 | 0 |

### By author: of the author's supported turns, reading right on the first attempt; research completed; silently wrong

| author | reader-local: right at once | completed | silent | rules: right at once | completed | silent | tools-claude: right at once | completed | silent | tools-local: right at once | completed | silent |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| avery | 8 of 26 | 8 of 26 | 1 | 8 of 26 | 8 of 26 | 2 | 26 of 26 | 26 of 26 | 0 | 2 of 26 | 5 of 26 | 3 |
| blake | 3 of 28 | 4 of 28 | 6 | 2 of 28 | 3 of 28 | 8 | 27 of 28 | 27 of 28 | 0 | 2 of 28 | 3 of 28 | 3 |
| devon | 1 of 29 | 1 of 29 | 6 | 0 of 29 | 2 of 29 | 5 | 28 of 29 | 27 of 29 | 0 | 2 of 29 | 2 of 29 | 2 |
| emery | 0 of 26 | 0 of 26 | 2 | 0 of 26 | 0 of 26 | 4 | 14 of 26 | 12 of 26 | 0 | 0 of 26 | 0 of 26 | 3 |
| harper | 4 of 27 | 5 of 27 | 10 | 4 of 27 | 5 of 27 | 10 | 27 of 27 | 25 of 27 | 0 | 3 of 27 | 4 of 27 | 3 |
| quinn | 7 of 25 | 9 of 25 | 6 | 5 of 25 | 8 of 25 | 4 | 23 of 25 | 21 of 25 | 0 | 1 of 25 | 2 of 25 | 0 |

### Simple and complex requests (supported turns, reading right on the first attempt)

| The author's own mark | reader-local | rules | tools-claude | tools-local |
| --- | --- | --- | --- | --- |
| simple | 9 of 53 | 9 of 53 | 53 of 53 | 4 of 53 |
| complex | 14 of 108 | 10 of 108 | 92 of 108 | 6 of 108 |

### The same questions for every configuration: the 161 turns the judges found supported in all of them

| (the supported set above is decided turn by turn for each configuration, so it differs a little between columns) | reader-local | rules | tools-claude | tools-local |
| --- | --- | --- | --- | --- |
| reading right on the first attempt (R + C) | 23 (14.3%) | 19 (11.8%) | 145 (90.1%) | 10 (6.2%) |
| right, at the first attempt or after a clarification | 35 (21.7%) | 35 (21.7%) | 146 (90.7%) | 20 (12.4%) |
| research completed, at the first attempt | 19 (11.8%) | 16 (9.9%) | 138 (85.7%) | 10 (6.2%) |
| research completed, together | 27 (16.8%) | 26 (16.1%) | 138 (85.7%) | 16 (9.9%) |
| silently wrong (S, at either stage) | 31 (19.3%) | 33 (20.5%) | 0 (0.0%) | 14 (8.7%) |
| said it could not (X), first verdict | 40 (24.8%) | 46 (28.6%) | 8 (5.0%) | 22 (13.7%) |
| no usable reply (E), first verdict | 2 (1.2%) | 2 (1.2%) | 0 (0.0%) | 43 (26.7%) |

Turns judged in scope for every configuration: 190; out of scope for every one: 32; in scope for some and not for others: 0.

### By author: time and model use

| author | reader-local: first response median; final answer median (turns) | cost per turn | explanation problems | rules: first response median; final answer median (turns) | cost per turn | explanation problems | tools-claude: first response median; final answer median (turns) | cost per turn | explanation problems | tools-local: first response median; final answer median (turns) | cost per turn | explanation problems |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| avery | 2.45 s; 3.35 s (24) | n/a | 8 | 0.10 s; 1.50 s (20) | n/a | 9 | 18.30 s; 20.00 s (27) | n/a | 5 | 40.80 s; 50.55 s (14) | $0.0000 | 5 |
| blake | 4.60 s; 1.60 s (19) | n/a | 9 | 0.10 s; 0.60 s (19) | n/a | 11 | 19.10 s; 23.10 s (30) | n/a | 10 | 42.10 s; 37.40 s (13) | $0.0000 | 6 |
| devon | 4.75 s; 13.30 s (14) | n/a | 5 | 0.05 s; 1.25 s (14) | n/a | 6 | 20.70 s; 24.25 s (30) | n/a | 4 | 48.70 s; 18.40 s (10) | $0.0000 | 6 |
| emery | 5.30 s; 1.10 s (9) | n/a | 2 | 0.10 s; 0.20 s (9) | n/a | 6 | 16.65 s; 26.80 s (21) | n/a | 8 | 53.70 s; 54.95 s (12) | $0.0000 | 9 |
| harper | 3.35 s; 5.60 s (19) | n/a | 5 | 0.10 s; 1.50 s (19) | n/a | 10 | 16.80 s; 18.60 s (28) | n/a | 14 | 40.35 s; 36.00 s (16) | $0.0000 | 8 |
| quinn | 3.15 s; 1.90 s (21) | n/a | 4 | 0.10 s; 0.25 s (18) | n/a | 5 | 16.15 s; 21.60 s (31) | n/a | 8 | 48.90 s; 18.70 s (13) | $0.0000 | 9 |

### Notes printed by the tally

- D7: 8 turns were compared with one of the reference's alternatives, and on 2 turns the configuration took an also-fine reading for which the reference prints no figures (marked by its main figures). Their marks stand as given
- times: the median is the usual one, the 90th percentile the nearest rank (the ceil(0.9 n)-th smallest value); the time to the final answer is taken over the turns whose last response was answered (a result) or replied (words alone), turns handed out a second time left out
- explanation problems: a judge's field is not a flag when it is absent, null, empty or holds no letter and no digit (D8a), or holds at most four words the first of which is a word for none (D8)
