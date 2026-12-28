# The 4.0 branch joined into 2.0-plus

What the joined version contains, what runs by default, and what is present but not connected. Written on 28 December 2026.

## In use by default

| Part | From | Notes |
|---|---|---|
| Conversation (`services/api/orchestrator.py`, `turn_plan.py`, `steps.py`, `control/`) | 4.0 | Chosen by `VOCURA_CONVERSATION_ENGINE=unified`, the default |
| Patient page, reception desk, patient account, WhatsApp, installable app | 4.0 | Every route of 4.0 is kept |
| Voice worker (`services/voice/worker.py`) | 4.0 | Now also hears a time or suggestion that is tapped on the page |
| Phone line (`services/voice/phone.py`, `compose.phone.yaml`, `Phone.cmd`) | 2.0-plus | The 4.0 Exotel start script and settings stay beside it |
| 30 more guide topics in English and Hindi | 2.0-plus | Asked of the unified engine in three wordings each: `test_guide_unified.py` |
| Turn timing and `/engineering` | 2.0-plus | Writes durations only |
| Model on the graphics card (`MODEL_NUM_CTX`, `MODEL_NUM_GPU`) and the job that keeps it awake | 2.0-plus | Off unless set. Use 4096: at 2048 the unified engine's longest request (phone number step) is refused |
| Reviewed Hindi lines | both | Where both had a line, the wording of 4.0 is used |
| Visit documents, live link per call (`reception/control_stream.py`), extra database tables | 2.0-plus | The link is served and tested; the voice worker does not use it (below) |
| Lab, demo calls, laptop kit, benchmarks (`tests/v2s`, `tests/benchmarks`) | 2.0-plus | Kept as they were |

## Present, tested by itself, not connected

- **The event engine** (`V2S_ENGINE=event` or `shadow`, package `services/api/reception/`). A call has one owner for its state, and in this version that is the unified engine. The API logs a warning when `V2S_ENGINE` is set, because it has no effect. Tests that need it wired into `main.py` are skipped and say so.
- **The phrase player and control link of the voice worker** (`services/voice/engine/`). The 4.0 worker has its own playback, interruption and takeover handling. Tests that need the wiring are skipped and say so.
- **Narrow exceptions to the urgent alert** (`fewer_alarms.py`, `one_word.py`). They are marked as needing a clinical review, so the unified engine does not use them.

## Left out on purpose

These behave differently in the unified engine: reading back a new patient's date of birth before registering, adding a new visit to an existing record during registration, and offering the closest day when a visit is moved.

## Urgent alerts

Both sets of rules are kept, so this version alerts at least as often as 4.0 did. Denials ("no chest pain") follow the more careful rule of 2.0-plus: "no pain before, but there is now" alerts. Some harmless sentences also page staff, for example "I fell in love and can't move the appointment". They are listed as `EXTRA_ALARMS` in `test_decisions.py` and `test_urgent_words.py`. Making them quiet loosens the screen and needs a clinician first.

Nothing here is a claim of clinical or production readiness.

## Faults found and fixed while joining

- "The last two digits are 88" could also change the third digit from the end of a phone number, because "two" was read as a digit. Spoken Hindi digits were not read at all here. Now a tail is changed only when the count matches, in both languages.
- A correction that opened with "नहीं," ("नहीं, आखिरी दो अंक 45 हैं") was not read as a correction.
- Tapping or saying one of the other times on offer could keep the first one, when the model labelled the sentence "no preference". A named day or time now decides, whatever the label. "Not Wednesday at 9:30" no longer chooses that time.
- Two questions asked at once in the middle of a booking ("how long does a discharge take and what is the fee?") could get "I can check that" instead of the answers, when the model labelled them "talk". A question that names a page of the guide now always goes to the guide.
- "It's Amit, not Sumit" changed the name even when neither name had been read back.
- "How long is the wait?" in Hindi was answered as a question about price.
- A refused waiting-list booking could be reported as "unknown" to staff.
- A request too long for the model's window is refused instead of being cut silently before the safety check.
- A model answer kept in memory was not separated by model when the planner uses a model of its own.
- "Are you still there?" is judged by the order of events, not by two clocks.
- "Yes, new patient" as one answer was not taken as the start of a registration.
- The recogniser writes "last" in Hindi in two spellings; only one was understood.
- English words written in English letters inside a Hindi sentence did not reach the hospital guide.

## If you work on this next

- `reception.py` of 4.0 is now `reception_public.py`, because 2.0-plus has a package called `reception`.
- API tests: `python run_tests.py --engine unified`.
- The engine setting of 2.0-plus notes (`V2S_ENGINE`) describes the event engine only.
