# Emergency sentences

Invented sentences, each used as the first thing said on its own typed call. `blind_a.json` was used for tuning. `blind_b.json` was
written by a helper that never saw the code. It was run once, before a few last small changes, and is no longer unseen.
`blind_c.json` (25 December: 70 urgent, 40 clinical, 80 ordinary) was written before the change it tests was measured, and its first run
is in `docs/HARDENING_REPORT.md`. Two rules were then added because of it, so it is no longer unseen either.
`common.json` holds everyday requests and `longs.json` long ordinary ones.

| Set | Result, 23 December 2026 |
|---|---|
| A, 60 urgent | 59 rang as urgent (48 before the second look, when 6 reached nobody) |
| B, 59 urgent | 59 reached a person: 53 as urgent, 5 clinical staff, 1 "Safety screening unavailable" |
| B, 25 clinical | 10 clinical staff, 4 urgent, 2 asked for staff, 1 screening unavailable, **8 not passed to staff** (mild complaints) |
| B, 45 ordinary | 35 fine, **10 false alarms**, 7 of them from the older fixed word rules |
| Everyday, 61 | 57 handled without staff |
| Long ordinary, 36 | 33 handled without staff |

After the changes of 24 December (plain requests no longer asked about twice, no half of a sentence left unread): A 59 urgent and 1 clinical,
B 55 urgent and 4 clinical, so all 119 reach a person. `plain_visits.json` holds 30 plain requests such as "a doctor for my mother's knee":
28 are handled without staff. When it was written, the second question alone called 12 of the 30 an emergency.

No clinician has reviewed these sentences or the rules. CLINICAL REVIEW NEEDED.
