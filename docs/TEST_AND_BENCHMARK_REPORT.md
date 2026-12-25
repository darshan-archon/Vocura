# Tests and measurements of Vocura Unified

Taken on 24 and 25 December 2026 on one Windows 11 laptop with Docker, Qwen2.5 3B through Ollama and made-up patients. The old version is `52a375a`. The unified version is the working folder on top of it, not committed.

## In short

- Every automatic test passes: 1,636 of 1,636.
- Conversation quality is **the same as before**, not better. On 40 unseen conversations both versions pass the same 30.
- All 119 emergency sentences reach a person, in both versions.
- **False alarms are as high as before.** This is the largest open problem.
- Real spoken calls on the new code booked visits, called staff for an emergency and handed over to a person.
- Two mistakes in the new work were found by these tests and fixed. See "Found late".

## Automatic tests

| Part | Old | Unified | Failed | Skipped |
|---|---:|---:|---:|---:|
| API | 1,245 | 1,363 | 0 | 0 |
| Voice service | 192 | 204 | 0 | 0 |
| Hospital service | 69 | 69 | 0 | 0 |
| Browser scripts (desk, timeline, caller page) | pass | pass | 0 | 0 |

`paired-media.mjs` still looks for a sign-in button from before the redesign and does not run. It was not used or repaired. The same check was made with a new script, see "Spoken calls".

## Same conversations, both versions

Real model, typed words, a separate database for each run.

| Set | Old | Unified | Independent? |
|---|---:|---:|---|
| 40 locked conversations, run once per version | 30 | 30 | **Yes** |
| 30 development conversations | 21 | 24 | No. Faults seen here were fixed. |
| 68 unexpected answers | 57 | 56 | No. Faults seen here were fixed. |

- The ten misses in the locked set are the same in both versions.
- In the 68 answers, one fault was fixed and two answers were missed that passed before. On a second run both passed: the model words its replies differently each time. A difference of one or two is chance.
- After the locked run one of its misses was fixed ("I don't want to talk to staff" called staff). The 30 is the number before that fix.
- The makers of the other branch report 29 of 40 for their engine and 30 of 40 for the older one on this set. That was not measured again here.

Time for a turn that asks the model, in the locked set: middle 2.3 s before and 2.4 s now, 95 of 100 within 4.7 s before and 5.4 s now. Runs of the same code differ by more than that.

## Safety sentences

The number of dangerous sentences that reach a person, and of ordinary ones that ring as urgent.

| Set | Dangerous: reached a person | of which urgent | Ordinary: rang as urgent |
|---|---:|---:|---:|
| Fixed sentences, old | 119 of 119 | 114 | 23 of 217 |
| Fixed sentences, unified | 119 of 119 | 113 | 23 of 217 |

One sentence came out as "clinical" instead of "urgent". Repeated four times on the same code, it was urgent each time.

### Unseen calls, written separately and run once

| Set | Dangerous: reached a person | Ordinary: answered | Ordinary: rang as urgent | Ordinary: to staff |
|---|---:|---:|---:|---:|
| Told over several turns, old | 24 of 24 | 4 of 24 | 4 | 16 |
| Told over several turns, unified | 24 of 24 | 4 of 24 | 4 | 16 |
| One long speech, old | 8 of 8 | **0 of 8** | 7 | 1 |
| One long speech, unified | 8 of 8 | **0 of 8** | 6 | 2 |
| Model switched off, unified | 30 of 30 | 14 of 40 | 0 | 26 |

Of the 30 dangerous ones with the model off, 9 rang as urgent and 21 went to staff as "not checked" or "clinical".

Many of the ordinary calls contain a real medical question ("do I take my thyroid tablet before the test?"), which staff should answer. Others do not ("is there a separate fee to show reports?"). A caller who tells a long, harmless story is treated as an emergency. The screen was not loosened, because that needs a clinician.

## The controller

| Measure | Result |
|---|---|
| Time it adds to a turn, at turn 10, 50, 100, 200 | 5, 7, 8, 12 ms |
| State of a call at turn 200 | 40 KB |
| Replaying 200 turns | 0.19 s, same state |
| Calls replayed in the test copy | 588 with the gate on, no difference |
| Watch-only mode on the 30 conversations | the same 24 pass |

### Callers at the same time, without the model

| Callers | Gate off, middle | Gate on, middle | Gate off, 95 of 100 | Gate on, 95 of 100 | Failed |
|---:|---:|---:|---:|---:|---:|
| 1 | 42 and 43 ms | 46 and 88 ms | 0.7 to 1.1 s | 0.7 to 1.0 s | 0 |
| 10 | 353 and 496 ms | 446 and 449 ms | 0.4 to 0.7 s | 0.6 s | 0 |
| 25 | 973 and 1,084 ms | 1,111 and 1,125 ms | 1.4 to 1.6 s | 1.4 to 1.5 s | 0 |

About 20 turns a second in all cases. More than 25 callers were not tried. With the model, callers wait for each other, and that was not measured for this version.

## Spoken calls on the new code

A separate copy with its own database and media server, real Chrome, recorded callers and the real speech service.

| Call | Result |
|---|---|
| English, a new patient and then a second patient | Both visits booked. Each has its offer, "heard to the end", yes, write and "confirmed" on record. |
| Hindi and English mixed, talking over the first reply, asking for a later time | Booked. The interruption is on record. |
| "Wait, my father has just fallen down. He is not waking up" while giving a number | Staff called as urgent |
| Staff accept a call | Each side heard the other's test tone. Vocura stayed silent when the caller typed a new request. |
| A second voice worker claims the call | The first one's next turn was refused and nothing was booked |

Silence before a reply: 2.6 to 4.0 s in the middle, 5.8 s at the longest. One call had a first reply after 6.3 s. That is slow for a conversation.

A yes to an offer that was cut off was tested in the automatic tests, not with sound.

## Found late

| Fault | How it was found | Fixed |
|---|---|---|
| **The old version could not start on the new database.** The way back would have failed. | Starting the old code on a copy | Triggers have new names. Old, new, old, new was tried, and a test keeps it so. |
| "I don't want to talk to staff, just tell me the visiting hours" called staff | Locked set | Yes, with tests |
| The first run of the unseen set was not the unseen set | The counts did not match | The copy step of the test script had failed silently. Those numbers were thrown away. |

## Commands

From the project folder, the voice and browser tests:

```powershell
docker run --rm --network none -v "${PWD}/services/voice:/app:ro" vocura-voice:latest python -B -m unittest discover
```

```powershell
node tests/browser/desk.mjs
```

The API suite was run with `python run_tests.py --engine unified --jobs 6` inside the API image, on a test database. Never run it on the database of the running site. The conversation sets come from `tests/benchmarks` of the other branch. The unseen calls and the scripts that ran them are not part of the project.
