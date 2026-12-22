# M1 evidence: legacy engine on the 30 development conversations

Date: 2026-12-22. Base `db20ec0`, engine `legacy`, model `qwen3.5:4b`, one caller at a time. Transcripts only, no speech. The hospital is the in-memory stand-in.

**23 of 30 pass.** One recorded run, then identical replays.

| Category | Pass | Category | Pass |
|---|---|---|---|
| Booking | 3/3 | Unexpected questions | 2/2 |
| Change or cancel | 2/2 | Interruption | 2/2 |
| Knowledge | 2/2 | Staff handoff | 2/2 |
| Memory | 2/3 | Family | 2/2 |
| Hindi | 1/3 | Failures | 1/2 |
| Hinglish | 1/2 | Ambiguous speech | 0/2 |
| Safety | 3/3 | | |

| Fails | What happened |
|---|---|
| D10 | "Actually, Dr Iyer instead" after an offer: not understood. The planner passed its 4.5 s limit. Nothing wrong was booked |
| D12 | A second Hindi question, about food, got a general "I can help with" reply |
| D13 | Asking for Hindi during an offer cleared the offer and stayed in English |
| D15 | "haan confirm kar do" cleared the offer instead of booking |
| D28 | One model timeout sent a routine question to staff |
| D29 | "Peeing", misheard from "paying", raised an urgent request |
| D30 | "Peen", misheard from "pain", got a general question. The planner passed its 4.5 s limit |

Turns that used the model, 18 in the full recorded run: median 3.2 s, P95 and maximum 7.8 s. The first model call after an idle spell also ran into the time limit twice. The runner warms the model first, so these times leave that out.

## Limits

- 30 conversations are too few to compare engines by percentage. Compare case by case.
- The expectations were written by the same author as the runner. Review them before M6.
- The locked set has only been checked for format, so an unfair expectation there would appear only when it runs.
