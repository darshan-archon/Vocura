Mode: text. Run: 2026-12-16T11:56:38. Scenarios: 65. Passed: 65 (100%).

| Group | Scenarios | Passed | EN | HI |
|---|---|---|---|---|
| New patient registration and booking | 8 | 8 | 6/6 | 2/2 |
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
| All turns | 215 | 38 ms | 2.13 s | 8.04 s |
| Answered without the language model | 193 | 31 ms | 73 ms | 132 ms |
| Screened or answered by the language model | 22 | 3.97 s | 6.93 s | 8.04 s |
| English | 168 | 37 ms | 122 ms | 8.04 s |
| Hindi | 47 | 39 ms | 3.51 s | 6.70 s |
