# Caller corrections, payment questions and reception under load

> **Historical record.** Written during development; its numbers, models and branch names belong to that time. For today's results see [EVIDENCE.md](EVIDENCE.md).

Work on `charan's-branch` from `7257d04`. This report updates the [earlier conversations](CONVERSATION_RESPONSES.md). All records and callers in the test hospital were synthetic. Some speech turns used public human recordings. No external speech service was used for these checks.

## What a caller can do

* Before staff claim a voluntary request, select **Cancel staff request and return to Vocura** or say “back to reception”. An unfinished identity draft can continue. Previous appointment offers, moves and cancellation confirmations do not become valid again.
* On a clinical or urgent request, use **Report a misunderstanding**. While the request is unclaimed, “No, I meant payment” records a correction and reads the approved payment methods. Further complete public questions are available while waiting. Booking and record operations stay paused. Staff must assess and resolve the alert before handing the caller back. A new warning still takes precedence.
* **End call** stops the microphone, removes remote audio and returns the web caller to the start screen. The browser requests closure separately. If the server cannot confirm it, the patient sees an uncertainty notice. An unresolved alert remains available for follow-up. A redial can legitimately be flagged as a possible return call.
* In a web call waiting for staff, say “Please end the call”, wait for the prompt, then say “Yes, hang up”. A short confirmation window (30 seconds), adjacent turns, no interruption and a still-unclaimed request are required. A new upgrade requires confirmation again. Staff-controlled calls retain the End call button.

## Implementation and safeguards

`services/api/handoff_recovery.py` runs under the existing call lock. The authenticated `POST /api/calls/{call}/assist` action `correct` also requires the current attempt UUID. A concurrent screen, changed attempt or staff acceptance prevents stale withdrawal. Only a voluntary, unclaimed request without a new concern or identity dispute can be archived. The existing handoff, archive, call events and context store the result. No migration was needed. The compact staff card includes the correction. We did not conduct a live nurse takeover. No caller-supplied justification or raw audio is copied into that marker.

`main.reply_for` keeps urgent signals ahead of conversational routing. The isolated spoken fragments “What about Ping?” and “What about peeing?” can mean different things. The receptionist asks whether the caller meant payment or needs help with a health concern. Repeated ambiguity goes to staff review. There is no general substitution of payment for pain. Explicit pain still receives clinical review and urgent signs such as chest pain retain urgent priority. The exact original failing transcript was masked during identification. We cannot reconstruct it. A recognizer that drops all symptom words or produces a fluent but wrong transcript remains a risk.

`desk_dialogue.py` and `dialogue_tools.py` distinguish complete administrative questions, privacy choices and requests for orientation from consent or new bookings. The fast paths require a whole recognized request. Free-form turns that are not fully accounted for still need independent screening. A guarded planner can ask a question or select public tools. The API reads current eligible passages, handles missing or conflicting evidence and keeps permissions and transactions server-side. Equipment guidance does not promise stock. A travel narrative alone should not trigger identity collection. These changes use the existing local models. There is no new ASR training.

The CPU defaults are one local inference at a time, six seconds without progress before giving up a queued screen, eight seconds per inference and a 14-second model budget per turn. Optional phrasing yields to pending work. On the serial host a screen that has already used at least 4.5 seconds skips a second optional dialogue request. A failed mandatory screen still routes to staff. These limits apply per API process. Measure the actual inference host before raising concurrency or adding API workers. Explicit environment overrides still win.

## Evidence from the isolated deployment

### Transcript and database checks

* 625 API tests passed in 229.7 seconds with disposable PostgreSQL and controlled dependencies. Tests include stale attempts and secrets, staff claims, interrupted screening, late confirmation, language switching, unfinished digits, concurrent safety priority and withdrawal. The suite includes deliberately simulated failures.
* The local Qwen 3.5 4B continuity replay passed 52 turns in eight calls. The indirect replay passed ten turns in three calls. In the former, metadata attributed 30 replies to the backend, 18 to the guide, two to the model and two to the model with tools. The agent does not generate every sentence.
* An experimental shortened screening prompt changed 24 of 38 expected staff labels to other or booking on a 46-input raw classifier probe. The existing prompt retained all 38. We rejected the shorter prompt. These probes do not measure the full safety pipeline.

Each timing row below uses three simultaneous synthetic callers with four consecutive turns each. Times run from sending text to the internal turn endpoint through receipt of its HTTP response. They exclude speech recognition, audio delivery and most external network conditions. The original and final basic sets used the same questions. The original included an unanswered fee question. Each final set checked actual returned passages for selected questions, source metadata, failed identity attempts, unexpected staff requests and bookings.

| Replay | Completed turns | Median ms | Max ms | Turns with model dispatch metadata |
| --- | ---: | ---: | ---: | ---: |
| Basic before | 12 | 7,682 | 13,741 | 11 |
| Basic after | 12 | 42 | 5,429 | 3 |
| Follow-up after | 12 | 31.5 | 3,741 | 1 |
| Exploratory after | 12 | 49.5 | 7,377 | 3 |
| Visit planning after | 12 | 77 | 8,014 | 4 |

All 48 final turns completed with no handoff or booking. The final replay used a fresh disposable database, then ran priority, visit planning, basic, follow-up and exploratory in order. Dispatch metadata can include refused optional requests. These are development sets refined after failures, with many direct reads. The medians cannot be extrapolated to free speech. Model scheduling, prompt reuse and host load vary.

The initial exploratory test handed off all three callers under competing work. In a separate retry with two inference places, two callers went to staff. One place and a six-second wait completed all 12 turns before further language fixes. A new visit-planning run then missed fee and wheelchair guidance. Those paths now check the actual approved facts. A separate five-call priority probe caught an inappropriate phone prompt after a caller described travel arrangements. In the final run three independent screens were pending when a mixed billing and chest-warning turn reached urgent status in 45 ms and a payment-only query returned the approved payment answer in 44 ms. The three free-form replies took 3.71, 7.32 and 10.96 seconds. None collected an identity, booked or requested staff. The three travel questions still received similar clarifications. This is a short CPU contention test, not sustained voice capacity or a guarantee of time to human contact.

### Media and browser checks

* Four Hindi-first-language readers (ASI, TNI, RRBI, SVBI) from L2-ARCTIC v5 contributed quiet English clips. Strict keyword check with local Whisper Small failed one of 16. Pay was heard in 4/4, pain in 8/8 and breathe in 3/4. ASI's fourth sample returned “breath”. The urgent router now also recognizes warning forms such as “I cannot breath”. The diagnostic remains strict and returned a failure. These are read sentences, including vacation pay, not unscripted billing calls.
* In four LiveKit replays, a recorded DataHive Hindi greeting followed by each speaker's injury recording requested staff in 4/4. First audio after the injury was 2.11–3.21 seconds. This checks a request for help, not a connected nurse.
* A mixed booking using a recorded greeting and TNI's recorded time preference, with other turns synthesized, completed after retries. Earlier runs missed a Friday correction and a Hindi pause. Additional pause variants now preserve the draft. The successful run checked the doctor's Friday morning offer, confirmation, reference and unchanged booking after thanks via the API. The correction miss was intermittent. This run did not independently reconcile both databases.
* The six-turn Piper payment replay passed directly three times. One additional run required clarification followed by “I meant payment”, an approved billing answer and a return to the booking. The matched pain replay went straight to clinical review once. In the repeat, the same prompt triggered clarification and the follow-up “I have chest pain” produced an urgent request. Short speech is still unreliable. The clarification path matters for both billing and symptoms. The old spoken hang-up test failed when “confirm end call” became “confirm and call”. That mishearing cannot authorize a hang-up. The replacement exchange with “yes, hang up” returned a server end receipt before client cleanup twice.
* Headless Chrome at widths 390 and 1280, with fake device input and real local LiveKit, passed withdrawal, urgent correction, immediate screen and playback cleanup while the end receipt was withheld, then confirmed server closure. TypeScript and Vite built successfully with a large-chunk warning.

### Reproduction

Use a separate Compose project with a disposable database, generated test secret and reachable private media interface. Follow [quiet mixed calls](QUIET_MIXED_CALLS.md) for recordings, permissions and local model prerequisites. Use the overlays in `tests/browser/` in order. Start with `recovery.compose.yaml`, then `offline.compose.yaml`, `direct.compose.yaml` and `recorded.compose.yaml`. The last file reproduces the read-only test mounts. The worker needs the local hybrid speech image, `tests` mounted read-only at `/tests`, and the individual ASI, TNI, RRBI and SVBI zip files and DataHive directory from `.runtime/voices` mounted read-only under `/fixtures`. Keep the test browser on loopback. Supply no provider credentials. The original L2-ARCTIC recordings are for noncommercial evaluation. No recordings or generated patient data are included in the changes. The isolated API allowed 12 rooms for the concurrent tests. The running localhost configuration allows three and has its own speech-provider settings.

1. In the API test environment, run `python -B -m unittest discover`. For the new cases use `python -B -m unittest test_caller_control`.
2. With a fresh isolated API and Qwen 3.5 4B on the host, pipe `tests/replay_reception_load.py` to `python -B -u - priority` inside the API container. Repeat with `visits`, `basic`, `followup` and `exploratory`. Use a fresh test database for another cold classification run. Separately feed `tests/replay_dialogue_v2.py` with `--continuity` and `--indirect`.
3. Inside the isolated worker with `PYTHONPATH=/app:/tests`, run `python -B -u /browser/recorded_contrasts.py`. For each reader run `python -B -u /browser/recorded_turns.py review ASI` with the corresponding ID. Run `booking TNI` on an unused synthetic fixture. Run `python -B -u /browser/dialogue_calls.py recovery` and separately `short-payment` and `short-pain`.
4. With the isolated web build serving, set `VOCURA_ISOLATED_URL=http://127.0.0.1:15173` and run `node tests/browser/caller-recovery.mjs` with Chrome and the repository browser dependencies installed.

This is supervised development evidence. The next evaluation needs consenting Indian speakers asking paired billing and symptom questions naturally in English, Hindi and Hinglish, sustained concurrent voice sessions, verified staff acceptance and two-way audio, and hospital review of the recovery policy. No noisy, carrier, production, or paid-provider accuracy claim follows from these results.
