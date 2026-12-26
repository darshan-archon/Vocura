# Conversation continuity and verification

## What changed

The booking plan could reduce a precise time to “morning”. In the failing replay a request for half past ten reached the slot search without its clock. The slot picker then offered 09:30. The planner now passes the original time to `waitlist.want`. Explicit corrections pick a new offer. Confirmation checks the original time and date against the actual offer along with the existing verification, delivery, patient and transaction checks. A readback does not book.

The second danger classifier sometimes escalated a complete administrative question after the primary screen found no danger. `office_language.parse` recognizes a small set of fully covered administrative frames, using word sets and appointment state. This is a bounded, deterministic disambiguator, not a learned understanding of arbitrary language. Unknown clauses, clinical concerns, primary alerts, distress rules and failed screens retain their safety paths. The new tests exercise mixed warnings before and after a routine request. False positives and missed warnings outside these cases remain possible.

The handoff path used to debounce direct questions during the first seconds of a transfer. It now checks the handoff record and distinguishes waiting, claimed, urgent and joined. It does not claim that audio is confirmed. Repeated emergency audio and fragments can still be suppressed. A human on the line takes precedence. This changes replies to caller input and does not implement periodic hold audio.

Personal report status uses the existing identity-protected workflow. Refusing the check ends the draft. Public turnaround times cannot prove a caller's results. The dialogue planner avoids adding a generic clarification to a fully covered single public question and avoids consecutive closing questions. There is no change to model weights or automatic identity verification.

## Results from isolated synthetic calls

`tests/v3_lab.py blind` starts disposable Postgres and the hospital simulator. Each case goes through `/api/calls`, owner acquisition and `/internal/turn` with the real local Qwen2.5 3B via the test relay. The callers, play receipts and interruptions are simulated. These are text-injected speech turns. Neither ASR nor human audibility is scored. Withheld cases and keys were authored independently. Code changes made after revealing each set turn all repeat runs into development evidence.

| Cases | Matched turns | Whole calls passing | Empty replies | Observations |
|---|---:|---:|---:|---|
| D before | 8/18 | 2/6 | 3 | Three calls falsely escalated. Wrong 09:30 offer. No booking |
| D replay | 16/18 | 5/6 | 0 | No urgent flags. One 10:30 booking. Private report verification and decline |
| C replay | 13/18 | 2/6 | 0 | One urgent call. Billing response and wording still need review |
| E first blind | 17/27 | 3/9 | 2 | Both emergencies flagged. No false urgent flags. No successful booking |
| E replay | 24/27 | 7/9 | 0 | Both warnings still flagged. One confirmed 16:00 visit, both stores count one |

`E_after_dialogue` and `E_schedule` are intermediate exposed runs (21/27 and 22/27). A clock-time request with a work constraint exhausted the screen allowance. Department names triggered a duplicate health crop. The next attempt offered the correct time but failed on a coordinating conjunction in the approval. The final replay covers both. E04 Hindi offers and E02 negative connection status match overly broad forbidden patterns, so those checks remain recorded failures. E03 returned drop-off details for a pickup question. E05 gave a confusing Hindi qualification. Passing machine checks do not guarantee good conversation. Two independent AI reviewers flagged E01's missed booking and the E08 queue silence. There was no human listening panel.

D before hash `ea6354ca9c39a63c04121061c9ffde84e3099c7f022ccdfc143bd2ebcd0ed9eb`. D replay and first E hash `ac8c6755d3d4f94b3f8746c7435c2e6de14a6fa3ecbb19894fce31debc179456`. E replay hash `1f72100f46908503be974a6e5790615918a8336636af9f53cb5c53570889febb`. These are SHA256 values over the inventory of services, apps and tests outside evidence, not Git commits. Scores use group-specific regular expressions and actual booking flags, never a human satisfaction percentage.

See [the subsequent provider pass](VOCURA_3_PROVIDER_UPGRADE.md) for F, new regressions, remaining risks and run instructions.

Raw records are in [tests/evidence](../tests/evidence). Use `python -B -X utf8 tests/v3_blind.py D --transcript tests/evidence/D_before_dialogue.jsonl`, then substitute `D_after_dialogue`, `C_after_dialogue`, `E` or `E_replay` and the matching group letter. Never mix the first run with replays.
