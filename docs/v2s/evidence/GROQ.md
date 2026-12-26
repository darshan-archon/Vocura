# Hosted model in the conversation (Groq, free plan)

26 December 2026. Invented sentences only, one account, about 65 of the day's 100 requests. Off by default. Whether the demo uses it is decided on Sunday at 14:00.

**What it may do.** It reads free speech that no rule could read, after the local safety screen, and only at the questions "how can I help" and "is this time all right". It names a wish from closed lists, or the approved passages that answer a question. It never sees numbers, birth dates, codes or names, and has no way to book, confirm, cancel or judge urgency. Without an answer in 2.5 seconds the local model takes the same turn.

**After the review (Saturday evening).** The model no longer writes any answer. It chooses the approved texts, and they are read out word for word. Sentences that may contain a name are not sent. The table was measured before that change. The repeat below it was measured after.

**Checks.** `v2s.sh hosted-egress`: the lab reaches only `api.groq.com`, through the relay, with its certificate checked. `test_hosted_talk` and `test_hosted` cover the rest with a pretend model.

| Set | Local model | With Groq |
|---|---|---|
| 18 sentences that no rule reads, first run | 6 of 18 (7 after correcting one expected answer) | 11 of 18 |
| 10 new sentences, written after the prompt was changed | 5 of 10 | 8 of 10 |
| 30 development conversations | 27 of 30 (recorded) | 27 of 30: 25 in the first run, 2 more after fixes (off-topic question; a fault in the test script) |
| 16 answers at the offer and doctor questions | 15 of 16 | 14 of 16, then 16 of 16 after fixes |
| Time for its part of a turn, median | 2.5 s | 0.7 s |
| Whole turn, 10 to 16 new sentences, median | 5.0 s | 3.4 s |

**Again after that change (20:25), 28 sentences:** 25 correct with Groq, answer 0.66 s, whole turn 3.9 s. 18 of these were used to improve the prompt and 10 were not used for that before the first run, so this is a repeat, not a fresh test. Two questions met our own per-minute limit and stayed local; one of them was wrong. The other two misses are decided by our own rules before Groq is asked.

Runs are single, so small differences mean little. The first set was also used to improve the prompt. No invented fact, missed emergency or unconfirmed booking was seen.

**Still wrong or limited**
- "Could a nurse come to our place?" goes to staff, because a rule reads "nurse" as a wish for a person.
- "My old man" is not read as father. The rules start the booking before Groq is asked.
- Many questions within one minute reach our per-minute limit. The local model then answers them.
- Not yet tried live: allowance used up, a slow answer, no internet. Covered with a pretend model only.

Repeat with `bash tests/v2s/try.sh <lane> bench --engine event --natural --set free --mode real --hosted --pause 14 --show`, after `Test-Engines.cmd` choice G. Leave `--hosted` out for the local model.
