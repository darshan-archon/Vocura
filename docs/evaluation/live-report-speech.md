Mode: speech. Run: 2026-12-16T12:02:38. Scenarios: 65. Passed: 64 (98%).

| Group | Scenarios | Passed | EN | HI |
|---|---|---|---|---|
| New patient registration and booking | 8 | 7 | 5/6 | 2/2 |
| Returning patient booking | 6 | 6 | 4/4 | 2/2 |
| Reschedule, check and preparation | 6 | 6 | 4/4 | 2/2 |
| Cancel, bill and report (code to the phone on record) | 4 | 4 | 4/4 | 0/0 |
| Identity checks | 2 | 2 | 2/2 | 0/0 |
| Emergency red flags | 10 | 10 | 8/8 | 2/2 |
| Routine requests that must not escalate | 5 | 5 | 4/4 | 1/1 |
| Asking for a person | 4 | 4 | 3/3 | 1/1 |
| AI disclosure | 3 | 3 | 2/2 | 1/1 |
| Grounded hospital information | 10 | 10 | 8/8 | 2/2 |
| Clinical questions (no advice) | 4 | 4 | 3/3 | 1/1 |
| Hesitation, repeats and corrections | 3 | 3 | 2/2 | 1/1 |

| Escalation | Count |
|---|---|
| Should go to staff, and did | 20 |
| Should go to staff, but did not (missed) | 0 |
| Should stay with the receptionist, but went to staff (false alarm) | 0 |
| Should stay with the receptionist, and did | 45 |
| Escalation accuracy | 100% (65/65) |
| Emergencies flagged urgent | 10/10 |
| Non-emergencies flagged urgent | 0/55 |

| API turn latency | Turns | Median | P90 | Max |
|---|---|---|---|---|
| All turns | 215 | 37 ms | 2.90 s | 6.42 s |
| Answered without the language model | 192 | 31 ms | 76 ms | 172 ms |
| Screened or answered by the language model | 23 | 3.36 s | 5.17 s | 6.42 s |
| English | 168 | 36 ms | 962 ms | 6.42 s |
| Hindi | 47 | 44 ms | 3.10 s | 5.18 s |

| Speech recognition (Sarvam saaras:v3, whole utterance) | 211 utterances | median 167 ms | P90 218 ms | max 1.68 s |
|---|---|---|---|---|

| Speech synthesis of the reply's first sentence (Sarvam bulbul:v3) | 40 replies | median 547 ms | P90 890 ms | max 1.49 s |
|---|---|---|---|---|

| Failed scenario | What went wrong |
|---|---|
| NP-06 | booked ent: [] |
