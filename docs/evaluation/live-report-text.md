Mode: text. Run: 2026-12-15T21:37:22. Scenarios: 65. Passed: 65 (100%).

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
| All turns | 215 | 36 ms | 2.91 s | 5.97 s |
| Answered without the language model | 181 | 30 ms | 87 ms | 128 ms |
| Screened or answered by the language model | 34 | 2.94 s | 4.59 s | 5.97 s |
| English | 168 | 36 ms | 2.91 s | 5.97 s |
| Hindi | 47 | 36 ms | 2.92 s | 4.90 s |
