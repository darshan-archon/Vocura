# Concurrent calls and safety screening

## Many callers at the same moment (28 December 2026)

What was asked: if many people ring together, is everyone served, does it slow down, and can two people get the same time?

`tests/together.py` sends a crowd of invented callers, all at once, each making a whole booking with the same doctor. One more
caller reports an emergency three seconds in. It ran on a throwaway stack with the real local model (`qwen2.5:3b`, one laptop).
The callers typed; spoken calls are measured below.

**Plain requests** ("I want to book with Dr Rao"):

| Lines | Callers at once | Booked | Same time given twice | Reply, middle / slowest | Longest wait in line | Emergency reached staff |
|---|---|---|---|---|---|---|
| 6 | 12 | 12 | 0 | 0.4 s / 1.1 s | 3.7 s | under 0.2 s |
| 6 | 20 | 20 | 0 | 0.4 s / 1.1 s | 7.9 s | under 0.2 s |
| 60 | 40 | 40 | 0 | 1.9 s / 9.3 s | none | 0.2 s |

**Rambling speech** ("Isha from my office recommended Dr Rao, I was hoping you could fit me in"), which the model must read, with
4 seconds of thinking time between sentences:

| Callers at once | Before: sent to staff unread | After: booked | After: sent to staff unread | After: reply, middle / slowest |
|---|---|---|---|---|
| 3 | 2 | 3 | 0 | 0.3 s / 8.6 s |
| 6 | 1 to 2 | 6 | 0 | 0.4 s / 12.5 s |
| 8 | 2 | 7 | 1 | 0.4 s / 14.1 s |

These are single runs of each crowd after the change, so read them as a direction, not a guarantee. The before and after runs used
the same sentences.

What changed:

* A sentence keeps one place in the model queue for everything it needs asked (`model_gate.spoke_at`). Before, its second question
  went to the back, behind callers who had only just spoken, and ran out of time.
* The last safety look at a sentence always has a place in the turn's allowance. Before, a harmless sentence with a name in it could
  use up its three questions and go to staff unread. No safety check was removed or loosened.
* "Book me with Dr Rao, the first free time" now starts the booking even if that doctor was talked about earlier. It used to repeat
  the free time for ever.

How it holds together:

* **Lines.** `MAX_ACTIVE_CALLS` conversations at once. The next callers wait in line, hear their place, and can ask to be called back.
* **Emergencies.** Urgent words are recognised without the model, go to the front, and have `URGENT_RESERVE_LINES` extra lines.
* **One time, one patient.** The hospital database refuses a second booking for a taken time; the second caller is offered another.
* **The desk sees it.** Home shows the lines in use, who is waiting and the most at once today (`/api/staff/line`).

The limit is the model: this laptop answers about 1.5 short questions a second. A second model server on the same laptop gave
nothing (1.0 to 1.3 a second together). To grow, put the model on a machine with a proper graphics card and raise the lines.

### Spoken calls at the same moment (29 December 2026)

`tests/load/spoken_callers.py`: computer voices speak English to the real recogniser, model and voice (Sarvam), on a throwaway
stack with 6 lines. Every caller makes a whole booking with the same doctor. Times run from the end of the caller's sentence to the
first sound of the reply. One run each, on one laptop, through a local LiveKit server.

| Callers at once | Booked | Same time given twice | Reply, middle / slowest | Notes |
|---|---|---|---|---|
| 1 | 1 | 0 | 1.7 s / 3.2 s | |
| 6, before | 5 | not checked | 2.4 s / 5.3 s | empty speech keys were tried first; the sixth caller had no warm voice process; one booking was lost to a misheard name and to the test answering "One moment." |
| 9 and an emergency, after | 9 | 0 | 1.5 s / 3.7 s | 3 waited in line, 101 to 104 s; the emergency had a line in 3.5 s while all 6 were busy |

What changed: notes about speech keys that ran out of credit now survive a restart and are written by one call at a time, and
`VOCURA_VOICE_IDLE=6` keeps a voice process ready for every line. Not measured: phone (Exotel) calls together, noisy lines, LiveKit Cloud
with a crowd.

### Hindi callers at the same moment (29 December 2026)

38 different Hindi and romanized Hindi conversations, typed, 6 at a time, on a throwaway stack with 6 lines and the real local model.
They were read by hand, to find wrong answers rather than to count bookings.

| Crowd | Turns | Reply, middle / 95% / slowest |
|---|---|---|
| 18 conversations, before the last fixes | 101 | 0.3 s / 7.0 s / 9.0 s |
| the same 18, after | 101 | 0.1 s / 1.6 s / 3.2 s |
| the other 20, after | 100 | 0.1 s / 2.1 s / 4.8 s |

Spoken Hindi, through the real recogniser and voice:

| Callers at once | Booked | What happened |
|---|---|---|
| 6 and an emergency, before | 0 | the recogniser wrote "हाँ जी" as "हाजी", which was not taken as a yes; one more caller's number was misheard. The emergency was recognised in 1.3 s |
| 4, after | 1 | the other three never got past the number: the test's numbers had five zeros in a row and were heard with six. They were refused, not guessed, and passed to staff |

So the spoken "yes" is fixed and tested, but a whole spoken Hindi crowd that books has **not** been shown: the speech credit was kept
for the demo. Still wrong, and left for a clinician to decide because the safety check causes it: "कोई भी समय चलेगा", "मुझे दिखाना था",
"वहाँ ऑटो मिल जाता है?" and "हिंदी में बात कीजिए" were at times taken as urgent or clinical, and "सीने में दर्द नहीं है, बस जाँच करानी है"
always goes to clinical staff.

Run it again: see the top of `tests/together.py`. It refuses to run on anything but a throwaway stack.

> **Everything below is a historical record.** Written during development; its numbers, models and branch names belong to that time. For today's results see [EVIDENCE.md](EVIDENCE.md).

The earlier [42 of 60 result](DOCTOR_CHOICE.md) counted calls with the reason **Safety screening unavailable**. Those were HTTP turns on different calls with a one-second model stand-in. There were 25 distinct prompts. A staff request, an urgent page, acknowledgement and a working audio connection remain separate outcomes.

## What changed

- In `services/api/main.py`, ordinary turns get a separate pool of up to 64 running tasks per API process. At most 3 of them enter ordinary transaction sections together (12 before 25 December 2026; fewer is faster, see [HARDENING_REPORT](HARDENING_REPORT.md)), and a booking leaves its place while the hospital answers. Urgent and explicit staff requests retain the shared fast path. The locked workflow still makes the decision. Exact greetings can skip the model. Adding more words still requires the usual checks.
- `model_memory.py` lets identical simultaneous intent prompts in **one API process** wait for the same classification. The key includes the model, prompt version and a digest of the exact screened input. Only the label `staff`, `book` or `other` is shared. The entry disappears on completion or failure. No guide answer, verification, call state, appointment or response is shared. Every call re-enters its own transaction. A group contributes at most one observation toward the existing two-observation rule. Previously conflicting prompts are excluded. A follower has its own deadline. Failures still send callers for review.
- `model_gate.py` keeps two slots by default. Screens take priority over guide lookups. The four-second queue wait for a screen can restart only after a successful HTTP 200 from the model. The default model budget is now 14 seconds including ordinary dispatch delay, up from 10. The request timeout is still at most eight seconds. Repeated HTTP 429 responses count as failures and can open the circuit breaker. A stalled queue and guide lookups get no extension. These budgets do not bound speech recognition, network transit, database work or playback. A caller can wait longer for an ordinary response.
- `services/voice/local_speech.py` gives Piper two CPU threads per session, disables idle spinning and emits audio sentence by sentence. `worker.py` bounds Whisper to two threads per multi-worker process. Both languages are loaded before joining. Only an assigned Hindi room with Indic can drop its unused Whisper copy. English rooms keep the existing bilingual fallback. No model, vocabulary, audio thresholds, database schema or cloud credit policy changed.

## Measured HTTP turns

Each run used synthetic callers, a separate Uvicorn API and a disposable PostgreSQL schema. The one-second stand-in returns `other` even for "my relative … has felt unwell". This tests capacity only. All 60 main turns were recorded in each 60-caller round. A separate caller gave an emergency warning during the burst. The test checked for exactly one urgent handoff and no booking. Timings are single runs on this machine.

| One-second stand-in, two model slots | Model replies | Shared | Unavailable | Median / slowest turn | Extra urgent turn |
| --- | ---: | ---: | ---: | ---: | ---: |
| Fresh baseline on the earlier code, 25 distinct | — | — | 40/60 | 4.90 / 9.20 s | 0.201 s |
| Same distribution after changes | 25 | 35 | 0/60 | 6.20 / 13.23 s | 0.403 s |
| All 60 distinct, sent simultaneously | 26 | 0 | 34/60 | 13.98 / 14.19 s | 0.372 s |
| All 60 distinct through four ordinary lines | 60 | 0 | 0/60 | 1.60 / 2.07 s | 0.026 s |

A final standalone repeat of the 60-call test also recorded 25 model answers, 35 shared classifications, zero capacity handoffs, a 7.14 second median and 13.18 second slowest turn. The extra warning reached triage in 0.399 seconds.

In the four-line run 56 callers queued, with 28.79 seconds maximum wait and 30.36 seconds total elapsed. Each line closed after one turn. These tests deliberately raised address and rate limits and queue size. The normal queue holds 20 by default. The production limits were not increased to make the tests pass. The repeated test reduces staff load but the median, tail and urgent probe were slower than the fresh baseline. Monitor all three.

A separate 60-turn mix of ten greetings, booking and facility requests had zero handoffs and three busy model requests. A four-turn run used a different, serialized 0.2-second stand-in and 12 lines. All 240 turns completed with zero HTTP errors and zero handoffs. 48 callers queued. The 95th percentile was 29.097 seconds in line and 5.010 seconds per turn. Peak sampled API RSS was 109.3 MB, peak sampled database connections 39 and long idle transactions zero. All 60 guide answers were unverified by design.

## Actual local Qwen

CPU Ollama with `qwen3.5:4b`, same API and two model slots. There is no speech recognition in this table. The prompts differ from the repeated 60-call load above.

| Synthetic caller turns | Screened | Staff due to unavailable screening | Other staff requests |
| --- | ---: | ---: | ---: |
| 4 unwell relatives, earlier code | 2 | 2 | 2 urgent |
| 4 unwell relatives, current | 4 | 0 | 4 urgent |
| 8 unwell relatives, earlier code | 2 | 6 | 2 urgent |
| 8 unwell relatives, current | 4 | 4 | 4 urgent |
| 8 distinct administrative requests together | 4 | 4 | 0 |
| 8 distinct administrative requests through 4 lines | 6 | 2 | 0 |
| 8 distinct administrative requests through 3 lines | 8 | 0 | 0 |

The three-line administrative run queued five callers for up to 19.22 seconds. Slowest turn after admission was 11.32 seconds. The extra warning reached triage in 0.058 seconds. Switching to one model slot did not solve overload. One of four administrative requests went to staff with either one slot or two. Clinical urgency in this table is what the existing router recorded. These are not clinically labelled examples. A report of feeling unwell may need review. The test does not establish the correct urgency level.

## Simultaneous voice rooms

These checks used separate LiveKit rooms with real audio transport, Piper, local Whisper Small, IndicConformer, acoustic checks, the API and PostgreSQL. The hybrid worker had no cloud key. The tests waited for the full greeting before sending audio. They checked reply audio, captions and the exact urgent staff entries per room. No real patient or live staff connection was involved.

| Final configuration | First greeting audio | Warning reply onset | Booking reply onset | Voice container peak |
| --- | --- | --- | --- | --- |
| 5 rooms, 3 Hindi warnings and 2 English bookings | 1.72–2.00 s | 2.02–2.18 s | 11.65–11.86 s | 7,308 MiB |
| 3 English rooms, 2 warnings and 1 booking | 1.17–1.41 s | 8.55–8.73 s | 9.41 s | 5,383 MiB |

The warning rooms each produced a single urgent staff record. The routine rooms asked for confirmation without a staff request. Hindi warnings were synthetic with a recorded English reader mixed underneath at +5 dB. English tests replayed the project's WAV fixtures. Reply onset measures the estimated end of caller audio to the first agent audio. This includes recognition and can include a hold message. It does not measure time to staff contact. The container peak includes the test client and spare processes. Reserve additional RAM for Ollama, the rest of the stack and the host.

A separate five-room trial during other tests and before the final CPU settings took 18.32–18.53 seconds for English booking replies. A four-room baseline before changes measured 19.22–19.32 seconds for English bookings. Conditions differed across runs. The remaining **English warning delay is significant**. Use the explicit urgent controls immediately and retain a staffed route independent of speech. A pilot needs agreed thresholds for delay and staffing, then device and network tests under sustained load.

On the test machine the selected profile is `VOCURA_VOICE_IDLE=5`, `MAX_ACTIVE_CALLS=3`. Five warm processes provide spare workers for two urgent lines. The worker pool does not reserve specific workers for specific callers. Admission is controlled by the API. Keep the existing Compose defaults on other machines until they have been sized and tested. LiveKit can launch replacement processes during calls, which also use memory.

### With cloud speech (23 December 2026)

The figures above date from when speech was worked out on this machine. With speech from the cloud the voice service is much
lighter: about 1 to 1.5 processor cores and 1 GB with five calls. Five spoken calls at the same moment, with a crowd 15 dB below each
caller, were run with `MAX_ACTIVE_CALLS=6`: four booked and one emergency reached staff in 4.1 seconds. More than five have
not been tried. Replies are written by one model on the same laptop with two places (`MODEL_CONCURRENCY=2`), and that is the next limit.

## Local operation and verification

Use the admission queue to keep a small CPU machine out of overload. On this host use three ordinary lines (`MAX_ACTIVE_CALLS=3`) and leave the two existing urgent reserve lines intact. A separate three-line test with the one-second stand-in sent 60 distinct requests and two urgent probes. All ordinary turns were screened, 57 callers waited up to 31.46 seconds and the active and back-of-queue warnings reached triage in 0.045 and 0.060 seconds respectively. The harness uses one additional regular slot for the active probe. A reserved slot and a room token alone do not show that anyone can hear the caller.

Compose forwards the model caps. Retain the defaults of two concurrent requests per API process, four seconds without queue progress, eight seconds per request and 14 seconds per turn unless separately validated. A second API process shares the database but maintains an independent model gate and in-flight dictionary. Divide concurrency across API processes sharing one model host. Monitor the service-authenticated `/internal/metrics` fields `model.shared`, `model.busy`, `model.failed`, `model.queued`, `model.breaker`, `handoffs.screeningReview` and the waiting line. If capacity handoffs rise, reduce ordinary admissions and check model health, available memory and actual desk coverage. Preserve staff fallback and emergency reserve.

Use a separate test database and synthetic callers. From the API environment run

```sh
python -m unittest test_capacity test_model_pipeline test_model_memory
python check_concurrency.py --gate --sizes 12,32,60 --urgent-probe --expect-screened
python check_concurrency.py --gate --sizes 60 --unique --urgent-probe
python check_concurrency.py --gate --sizes 60 --unique --lines 4 --urgent-probe --expect-screened
python check_concurrency.py --gate --sizes 60 --unique --lines 3 --urgent-probe --reserve-probe --expect-screened
python check_concurrency.py --gate --sizes 60 --kind routine --urgent-probe
python check_concurrency.py --real --sizes 1,4,8 --urgent-probe
python check_concurrency.py --real --sizes 4,8 --kind admin --unique --urgent-probe
python check_concurrency.py --real --sizes 8 --kind admin --unique --lines 3 --urgent-probe
python check_load.py --callers 12,32,60 --lines 12 --model-delay 0.2
python check_two_apis.py
```

`--real` requires local Ollama. The other load commands use controlled model responses. For audio use the [offline overlap prerequisites](DOCTOR_CHOICE.md) and run from the checkout with the speech virtual environment activated. Use the isolated Compose test stack and cached models and samples.

```sh
python tests/check_overlap_room.py --callers 5 --mixed
python tests/check_overlap_room.py --callers 3 --english
python tests/check_running_release.py
```

Independent validation is still needed on consented real callers, telephone networks, staff response and audio takeover, room turnover over many hours, speech during the greeting, noise, accents and hardware-specific admission limits. These results do not establish safe clinical use or 60 simultaneous audio rooms.
