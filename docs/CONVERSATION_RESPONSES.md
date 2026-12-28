# Reception under interruption and load

> **Historical record.** Written during development; its numbers, models and branch names belong to that time. For today's results see [EVIDENCE.md](EVIDENCE.md).

This evaluation covers an isolated demo hospital and synthetic callers. It is a development comparison for the team. It cannot establish clinical safety, real-world recognition accuracy or a production latency target.

## What changed

- The API separates a brief question from a change to an appointment or verification session. During identification it can keep a partial number through a detour and a pause. A clear privacy hesitation freezes collection, including when the intent model is busy. The caller must explicitly return and agree before continuing. Abandoning a draft does not cancel a visit.
- The local model still screens free conversation. When the goal is unclear, it can write a short question about the caller's goal. When information is needed, a constrained planner can select public topics. The planner sees a compact projection of the conversation and the current input. Stored credentials and raw prior messages are excluded from that projection. Keep the model host trusted because this does not sanitize all new speech.
- The deadline for an optional draft is the smaller of 4.5 seconds and the remaining turn budget. The API checks model output. A failed draft can leave the caller with a question or a supported public answer. If mandatory screening fails, the conservative staff fallback remains. The draft deadline is not a limit on the full call response time.
- A small set of complete administrative requests, such as arrival instructions, can read approved facts without making a model request. Additional speech falls outside that shortcut. Free speech, warnings, explicit staff requests, private actions and confirmations still use their respective gates. No model has been given permission to change a record.
- Recent answered subjects are distinct from unanswered ones. Revisiting the earlier subject, translating an aside and explaining opening times all query the current approved passages again. No previously spoken text is trusted as a current hospital fact. For example, a canteen location can lead to its hours. It cannot answer a new question about a nearby bus stop. A document answer keeps its referral and follow-up conditions.
- The last clarification can carry two ordered informational choices. A reply such as “second” can explain scheduling only when those choices were offered without interruption. This does not confirm a slot. An existing verified appointment still takes precedence for visit-specific preparation.
- Changes are in `services/api/main.py`, `desk_dialogue.py`, `dialogue_tools.py`, `conversation.py`, `hindi_replies.txt` and `model_memory.py`. New model decisions use a separate cache version. This pass required no schema change, new service, speech model or additional cloud credentials.

## Reproduction

Use the isolated linked stack and the safety guards in [the conversation evaluation](CONVERSATION_V2.md) and [mixed-call setup](QUIET_MIXED_CALLS.md). Keep the ordinary demo database out of the test. Use a fresh temporary database for timing, the local Ollama host running Qwen 3.5 4B, dummy credentials, the offline voice configuration and zero cloud speech budget.

1. In the API test environment run `python -B -m unittest discover` and `python -B -m unittest test_continuity`. Run discovery separately in the voice test environment. These use controlled dependencies.
2. Feed `tests/replay_dialogue_v2.py` to `python -B -u - --continuity` in the isolated running API container. Rerun separately without arguments and with `--indirect`, then feed `tests/replay_conversations.py` without arguments. The replays use call creation, real orchestration, tool lookups and PostgreSQL checks. Inspect the reply as well as the exit code. The continuity suite does not attempt a final booking.
3. In the isolated voice container with the test fixtures mounted, run `PYTHONPATH=/app:/tests python -B -u /browser/dialogue_calls.py continuity`. Repeat with `hi`, `en` and `short-payment`. Each waits for both the expected transcript pattern and audio on a LiveKit connection, and checks for unexpected transfers and bookings. A match does not certify pronunciation or that playback reached the end of a sentence.
4. Run `PYTHONPATH=/app:/tests python -B -u /browser/speech_contrasts.py` separately for the synthetic English speech contrast. This uses only Piper, the local speech code and Whisper Small. A missed keyword causes a nonzero exit. It is intentionally an independent diagnostic.

## Observations

### Compared transcript turns

On the same development machine I started from revision `c018fc1` and replayed the first five continuity calls. I matched the old and revised runs on case and exact caller text. An unexpected request for staff on a Hinglish question about the pharmacy stopped the old call early. Three subsequent prompts have no baseline. Of the original 32 planned turns, 29 can be paired.

| Measurement on the 29 paired turns | Before | Revised |
| --- | ---: | ---: |
| Mean stored turn time | 5,336 ms | 1,488 ms |
| Median stored turn time | 5,784 ms | 30 ms |
| Slowest stored turn | 10,271 ms | 7,544 ms |
| Turns at or above six seconds | 12 | 2 |
| Model dispatch attempts recorded | 39 | 10 |
| Staff requests including expected ones | 3 | 2 |
| Urgent handoffs | 1 | 1 |

These are single runs on fresh disposable databases. They include fast rule and memory paths. They use `turns.ms`, which omits microphone capture, transcription and audio delivery. Workload, model warmth and local resource contention varied. The median moved sharply because more than half the paired turns now avoid slow inference. This is a development set used while tuning the code. It cannot predict how quickly a new patient will hear speech.

### Functional replays

- The new continuity replay completed **52 turns in eight calls**. It checks state and selected reply content, including 14 requests for specific approved passages. Two callers requested people and one reported an emergency. No unintended booking or failed verification attempt was observed. Four replies used model-generated wording, 18 came from the guide and 30 used backend wording. These counts describe authorship. A model also screens or selects information for some backend and guide replies.
- “I'm not sure where to start” during booking produced “What part of the booking process would you like me to explain?” The caller could ask for something else, or ask for more detail and choose between the identity check and scheduling. “What was that first step again?” previously produced an unhelpful menu. It now explains checking the record and choosing a doctor and time.
- During a competing model probe the earlier implementation of the privacy pause timed out in the intent screen after 8,028 ms. It requested staff. That replay failed its continuity assertion. In the revised replay, “I need a moment to figure out what I'm comfortable sharing” took 29 ms in the API and left identification suspended. A separate outage test keeps a five-digit prefix intact and sends an appended breathing warning to triage. Other open-ended requests can still time out.
- The other 33-turn, 10-turn indirect and 90-turn suites exited successfully. The 90-turn replay contained five routine staff requests, two urgent ones and zero bookings. These were separate runs during development. In the final 52-turn replay six turns still took at least six seconds in the API. The slowest, a question about a coffee shop, took 8,517 ms.
- API discovery passed 595 tests and voice discovery passed 138. The API run logged a hospital change-feed URL error inside a background task in the isolated test process. The suite still passed. It does not establish continuous feed health, and the cause was not isolated. After the last privacy and missing-history edits I reran the full 20-test continuity module. Those tests overlap the discovery run. The last edit restored the fallback for asking about an earlier subject when there is only one subject in history.

### Audio and remaining failure

Three LiveKit scripts passed, including all six English privacy and directory turns, all five Hindi turns and all six booking-detour turns. English used Piper. The Hindi script used a recorded greeting and four synthesized turns. The new six-turn detour script had no detected hold prompt. Its times from end of input to first audio were 2.20, 4.82, 2.01, 1.93, 2.19 and 2.32 seconds in one run. In a busier run with other tests executing the times were 6.26, 10.48, 5.79, 4.76, 5.73 and 5.94 seconds. These are two observations, not a concurrency benchmark.

**The separate short-payment test failed.** In two synthetic calls the system requested urgent help at “What about paying?” instead of answering the billing question. The comparable longer question “What about my payment options?” passed. The private-stage transcript was masked. The recorded dispatch on the repeated failure showed an intent memory hit. The exact words that reached the router in those calls are unconfirmed.

In an independent synthetic diagnostic Whisper Small returned “What about Ping?” for both “What about paying?” and “What about pain?” on some samples. Running the checked-in diagnostic again yielded five keyword misses across 24 decodes, all five heard as “peeing” instead of “paying”. The same few generated samples were decoded with different silence and window settings. Piper output can vary between runs. These are correlated probes, neither a word error rate nor evidence about real accents. I did not map ambiguous speech to billing or weaken the urgent path.

### Booking and return call

The last tests used the same guarded offline container with `PYTHONPATH=/app:/tests python -B -u /browser/direct_calls.py new check-new hindi staff` as the reproduction sequence. Start with an empty disposable hospital fixture, since the caller must be unregistered.

- The English caller chose General Medicine, supplied a time preference, asked for repetition, registered, confirmed the doctor and time, and thanked the receptionist. The test checked the number and name readbacks, uncommitted offer, confirmed reference and unchanged booking after thanks. An independent query found one active local booking linked by `bookings.his_appointment` to one booked hospital appointment. The time, doctor ID and doctor name matched through `appointments.slot_id`, `slots` and `doctors`.
- I initially invoked `check` after `new`. That lookup expects the number created by `split` or `switch`. It also timed out when the correct acknowledgement of a pending number differed from the old expected phrase. The new `check-new` fixture uses the caller from `new`. Both fixtures now accept either specific acknowledgement and still require explicit confirmation, verification and a correct visit.
- The eight-turn `check-new` return call passed. It gave the number in two groups, complained it had already given the information, confirmed the number and verified the date of birth. It then heard the correct doctor and destination. The booking cross-check still matched afterwards. Neither the registration call nor the return lookup logged a hold prompt.
- In a separate Hindi voice call, the caller asked about an appointment, asked for repetition and then reported chest pain. The test observed an urgent request and no booking. The urgent turn reached first audio in 2.32 seconds on this run. This measures neither nurse pickup nor the outcome of a medical emergency.
- An explicit English request for staff produced a non-urgent transfer state. The original combined command exited with a failure for the misconfigured `check` case described above. The successful return lookup was a separate run of `check-new`. No real staff member answered.

## Release boundary

The localhost API image was rebuilt and the existing idle API refreshed. The patient and staff URLs and the proxied health endpoint returned HTTP 200 on port 5173. The API also returned HTTP 200 inside its container on port 8000. The direct host port 8000 is not published. The release checker found matching API, hospital and voice source files. These checks do not test a browser microphone or a live nurse on a two-way call.

Next validate the payment and symptom contrast on consented human recordings. Test unscripted English, Hindi and Hinglish on target devices and observe end-of-speech to first useful audio under sustained load. Test staff connection and backup routing with real operators before any clinical pilot. Retain the independent warning path and keep real patient details out of test artifacts.
