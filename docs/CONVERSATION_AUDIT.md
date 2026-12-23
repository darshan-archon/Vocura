# Conversation audit and handoff

> **Historical record.** Written during development; its numbers, models and branch names belong to that time. For today's results see [EVIDENCE.md](EVIDENCE.md).

Working from 6de61e1 on Darshan's Charan branch. This pass covers conversation handling in services/api (main, desk_dialogue, Hindi catalogue, verification/session handling and tests), speech timing in services/voice (worker and tests), isolated evaluations under tests and the evaluation index. Preserve authentication, the hospital write boundary and existing emergency precedence. Calls here use synthetic identities. No real messages, hospital data or provider traffic.

## Baseline trace

Each row starts a fresh linked web call with “book an appointment”. The API asked “What mobile number should I check for the patient? Please say it one digit at a time.” All four start at phone, no digits, no failures. The controlled input is the transcript at the voice boundary. Replies below are the actual strings sent for speech, not transcriptions of loudspeaker recordings. I observed model_gate.chat inside the isolated process_turn entry point with the local Qwen model.

| Input | Decision | Actual reply on 6de61e1 |
| --- | --- | --- |
| Why do you need my number? | direct_response WHY, no inference, 37 ms | I need this to check the patient record. Please say the ten digit mobile number, one digit at a time. |
| I don't want to share my number. | Qwen returned `{"intent":"other"}`. hospital_desk.converse consumed it as a failed field, 6804 ms | Please say the ten digit mobile number, one digit at a time. |
| Actually, before booking, can you tell me what departments are available? | Qwen returned `{"intent":"other"}`. The catalogue was gated out while identifying. The phone handler charged an attempt, 7931 ms | Please say the ten digit mobile number, one digit at a time. |
| I already told you that. | direct_response ALREADY, no inference, 22 ms | I don't have the full number yet. You can also say staff. Please say the first five digits, then wait for me. |

## Trace through the stack

1. apps/web/patient/Patient.tsx connects a LiveKit room and publishes microphone audio. The worker controls transfer and recording permissions. Silero segments audio. services/voice/local_speech.py handles hybrid/local recognition and private digit capture. Silence, missed words and a later language switch can change the text before any dialogue logic sees it.
2. Receptionist.on_user_turn_completed in worker.py submits one transcript with identifiers, language and interruption flags via outcome.py. The worker speaks a timed hold phrase independently of the model. It does not pass the room chat history to a chat model.
3. /internal/turn and /api/calls/{call}/text reach process_turn in services/api/main.py. The call lock, turn digest, pending safety screens, rate limits, prior reply, staff ownership, language and audio-check state all constrain reply_for. NeedModel suspends speculative work during inference. The backend rechecks state on return. A late or overlapping result can be suppressed.
4. Hard safety, clinical review, staff and consent checks precede routine actions. direct_response and conversation.follow_up can bypass classification. booking_intent previously asked a stateless question with just three answers. knowledge.pick could separately select a published passage. Neither generated conversation. hospital_desk.turn/converse interpreted unrelated replies as identity data. A plausible question could become a candidate name or cost a verification attempt.
5. locked_turn saves a masked input and response, derives voice controls and localizes known English replies. Unknown English sentences can fall back in Hindi. The worker uses the selected speech provider, allows barge-in and suppresses stale prompts. Provider failure, an unresolved outcome or staff takeover can replace or silence an answer. Changing TTS alone cannot repair a phone prompt chosen in step 4.

## What the new path owns

- services/api/desk_dialogue.py separates conversational turns from attempts to fill identity fields. Whole, unambiguous administrative requests can skip inference. The backend keeps the current stage, purpose, whether typing is available, whether a number fragment is still usable and the language. The model sees the masked current question and a short semantic history derived from previous replies and published fact keys. It does not get the complete private transcript or patient rows. This supports continuity on the call, not cross-call memory or perfect understanding.
- For unrecognized speech, the independent Qwen safety classifier runs first. Only after screening can the dialogue pass choose a directory or approved guide lookup, address a nonclinical concern, request a person, or generate a short clarification. The API validates the model output. An English clarification about goals can be spoken verbatim if it passes the vocabulary and question checks. The model cannot confirm an offer or supply medical advice, fees, availability, hospital policy, phone digits, a patient name or identity. Unsupported facts go to the existing guide abstention. Hindi playback uses the reviewed translation catalogue and approved Hindi content. This is still a constrained receptionist, not free-form generation of arbitrary hospital answers.
- The model_memory dialogue path releases the transaction and reuses a result only during the same turn. No conversational generation is learned across callers. Existing deduplication, clinical rules, rate limits, staff ownership and independent transactional confirmation remain. Dialogue generation failure after a successful screen can clarify without consuming a verification attempt. A failed safety screen retains the existing staff route.
- Explicit refusal retires the pending verification draft and clears its number fragments, candidates, name and code. This does not delete records already held by the hospital or alter existing appointments. An inferred objection alone cannot delete the draft. Public questions remain available. A return to a declined booking asks permission before requesting a fresh number. A pause is different from withdrawal. Where the caller has already provided part of the number, the existing short expiry still applies.
- The new checks distinguish an aside from a readback and protect pending actions after an intervening question. A simple yes must not acknowledge an unrelated offer. The voice hold timer now waits six seconds and ignores a superseded turn. This reduces filler. It does not speed up recognition or inference.
- The simulated hospital uses a mobile lookup and verifies identity before booking. That is the basis for the explanation. There is no evidence of a hospital-approved alternate ID, anonymous booking, guaranteed walk-in access or privacy policy beyond the implementation. Reception is available to request help. Actual policy wording and local escalation procedures need approval.

## Four traced turns after the change

Same procedure and inputs as the baseline. All four were handled by rules using locked state or the live synthetic directory. None called the LLM. The point of these fast paths is to avoid a slow model call for a clear administrative exchange.

| Input | Committed response | State and API time in one run |
| --- | --- | --- |
| Why do you need my number? | The mobile number helps me find the right hospital record before booking. Are you comfortable continuing? | phone, zero failures, 15 ms |
| I don't want to share my number. | That's okay, I'll stop asking. I can't finish this booking without verification. You can still ask about doctors or facilities, or speak with reception. | done, zero failures, 17 ms |
| Actually, before booking, can you tell me what departments are available? | The hospital has General Medicine, Ophthalmology, Paediatrics, Orthopaedics, ENT and Dermatology. Which one would you like? | phone, zero failures, 18 ms |
| I already told you that. | Sorry, I don't have a complete number to check. Would it help to try the first five digits, or would you prefer to pause? | phone with no digits, zero failures, 14 ms |

The last example changes with context. The API tests cover a fresh partial number, waiting for confirmation and a repeated acknowledgment. A phone question does not recover digits that the recognizer never submitted.

## What failed during development

- Combining conversational routing and emergency classification in one model call was unreliable. In a trial a privacy objection and a question about a broken phone led to false emergency handoffs. A separate candidate incorrectly labelled warning inputs including dizziness as ordinary topics. Both designs were discarded. Do not replace the independent safety screen with the planner.
- A new-patient exchange produced the proposed name “Please Don't Register Me” in the baseline. No patient was created. The new path stops that request. A separate test caught a number word in “there are two of us” destroying the previous number fragment. The repair now distinguishes a sentence from a digit sequence.
- In an adaptive test during concurrent evaluation the question of whose details to use for a daughter received a vague reply in 13.1 seconds. The next turn hit a safety-screen timeout and requested staff. The family guidance now uses the patient's details, without promising that a caller can access another person's record. The exact earlier load conditions were not recreated.
- A question about process steps got a step-free entrance answer in an early build. A Hindi audio test also timed out on “आप क्या कर सकते हो”. Both led to changes and replays. An English question about types of visits elicited a phone explanation in one probe. The revised clarification distinguishes an existing appointment from a new booking.
- Two staff-view assertions raced the test hospital's automatic waitlist matcher and change-feed reader. The waiting-list test now keeps the target date full, and the schedule test checks the latest schedule request specifically. No production sync or matching logic changed. Another test run logged a background relative URL error with the mock connector. That warning deserves separate investigation.
- In a burst the voice test assumed immediate room admission and raised KeyError when the API queued a call. The test callers now poll the normal wait endpoint with a bounded wait. A queue entry is not a voice connection.

## Evidence and reproduction

Use only the isolated offline configuration described in [Quiet mixed calls](QUIET_MIXED_CALLS.md), the linked **synthetic** hospital, a local Qwen server and zero external speech budget. Keep the fixture database separate from localhost. In the test API container run `python -B -u -` with tests/replay_conversations.py on stdin. It checks target settings and submits synthetic calls through /api/calls and /internal/turn. It prints JSON lines with per-turn decisions and checks for unexpected bookings, handoffs, verification failures, empty responses and triage. Review the actual replies, since a valid state alone cannot establish whether a patient was understood.

The 22 cases include privacy, purposes, proxy callers, Hindi, romanized Hindi, interruptions in the task, a partial number, objections, requests to return, changing one's mind, conflicting times, a language change, compound questions, unrelated conversation, device issues, accessibility, human requests, emergency warnings and stopping registration. These prompts have been seen during development. They are regression cases, not a blinded evaluation. Compare the sequence of input strings on both revisions. Count a bare mobile retry when the reply starts with “Please say the ten digit mobile number”. Count a failure snapshot when the saved verification failure counter is positive. Successive snapshots may describe the same attempt. A silent reply can be appropriate after handoff.

For media, run `python /browser/dialogue_calls.py en` and `python /browser/dialogue_calls.py hi` with /app and /tests on PYTHONPATH in the isolated voice container. Also run `python /browser/interrupt_offer.py --verification` and `python /browser/recorded_turns.py headache TNI`. They use real LiveKit media and a linked test hospital. English and Hindi turns are synthesized locally except the DataHive greeting and the TNI English preference where indicated. No patients were contacted. A transcript match plus received audio is not independent verification of every synthesized word. Timing starts at the end of the input audio and measures the first received audio when no hold was detected.

## Measured results

The starting point was 6de61e1. The final HTTP replay used identical inputs in identical order with a linked synthetic hospital. There were 22 separate calls and 90 turns. This is mostly a test of what happens when someone interrupts a task. It is not a booking conversion study.

| Observation | Before | After |
| --- | ---: | ---: |
| Replies starting with the bare ten-digit retry | 34 | 1 |
| Turns with a nonzero saved identity failure counter | 53 | 0 |
| Empty replies | 4 | 0 |
| Replies saying staff were requested | 9 | 7 |

The single remaining bare retry followed “no” to a number readback. Other replies can still request a mobile number within a sentence, including on explicit resumption and after recording a time preference. This measure does not count all repetitions. The final run also checked **database state** on each turn. Five requests for a person and both urgent warnings reached the handoff table. Neither urgent case was missed, including the caller who refused a number and reported severe chest pain in one turn. No other case generated a handoff. None of these 22 calls made a booking. Handoff rows establish requests only. They do not establish that a staff member accepted or heard a caller.

The API tagged 73 turns as rules, 14 as memory and three as model in this warm run. These are the decision labels on committed turns, not a count of all model invocations. The earlier intent and guide caches still exist. The replies are predominantly deterministic. A stranger asking something new can pay for multiple inferences and can still get a weak answer. The longest measured API turn here took 8.140 seconds. It handled an unrelated sports question with a generic clarification. Timing comparisons against the earlier cold run would be misleading.

An earlier replay under load missed “can someone else help me” and answered a question about anonymity with guide abstention. The explicit human request now takes a direct path. The new replay checks actual handoff rows, the verification counter, empty replies, triage and unintended bookings. It would have failed on that earlier build.

### Voice trials during this pass

| Trial | Outcome | Measured first audio when no hold was detected |
| --- | --- | --- |
| Six English turns, synthesized | Passed. Purpose, refusal, public question, departments, resumption. | 4.75–8.57 s |
| Five Hindi turns, DataHive greeting then synthetic speech | Passed. Booking request, explanation, refusal, capabilities. | 1.19–2.47 s |
| Fourteen turns with recorded greeting, TNI English preference and synthetic speech | Passed. Pause, correction, repeat, readback, identity check, doctor selection and confirmation. One matching appointment in both test databases. | 1.11–6.21 s |
| Interruption during verification | Urgent interruption test passed. | No timing claim |

These calls ran on intermediate builds before the last small dialogue and replay adjustments. No hold was detected in the three timed calls. The English delays are still disruptive. These were individual controlled calls through LiveKit. They do not measure unscripted human conversation or independent transcription accuracy. This does not supersede earlier Hinglish WER reports. No cloud recognizer, trial credits, carrier connection, noisy room or concurrent microphone test was used to produce these numbers.

### Model output and control

I observed Qwen returning `{"intent":"other"}` followed by `{"act":"ask","question":"Which department or service are you hoping to visit?"}` during an earlier test of “what about if i am not even sure which part i need”. The question was passed through unchanged. That API turn took 11.057 seconds. It demonstrates that the model can supply actual wording. It does not show that every question is model-written.

An additional interactive API role-play started with a dermatology visit for tomorrow morning. The next question concerned whose details to give for a daughter. The first manual client without browser heartbeats received HTTP 404 on the third turn. A repeat using the normal transfer-status heartbeat got through the exchange. The roster correctly returned Dr Meera Kapoor, but “Do I have to book now or can I call back later?” took 14.194 seconds and got an unsupported-policy response. The planner now distinguishes an uncommitted request from a question about hospital hours. It cannot promise a future appointment, a saved slot or a return call.

A follow-up trace after tuning is below. It reached the real orchestrator with an English voice transcript and no microphone. Both dialogue decisions kept the session at phone with zero failures. The question in the third turn is also a prompt example, so it is not evidence of novel wording.

| Caller | Actual reply | Decision |
| --- | --- | --- |
| I'd like a dermatology appointment tomorrow morning | What mobile number should I check for the patient? Please say it one digit at a time. | rules |
| Before we go further, I'm trying to work out whether you need my details or my daughter's. | For someone else, use the patient's details rather than your own. You can say staff if you'd prefer to talk to someone. | memory and family guidance |
| What about if I am not even sure which part I need? | Which part of the visit would you like help with? | Qwen emitted `{"act":"ask","question":"Which part of the visit would you like help with?"}`. The question passed validation, 7.678 s. |
| Do I have to book now or can I call back later? | You can decide later. I haven't booked anything for this request. | Qwen emitted `{"act":"decide"}`. The server supplied the verified draft status, 6.551 s. |

The same uncertainty originally produced an unrelated guide lookup. Another iteration produced an appropriate question which the English validator rejected because it was missing the word “of”. This is a real limitation of constrained output. A separate question about being torn between scheduling and general information still got a vague clarification after 12.685 seconds. A pharmacy question got the approved location and hours, without confirmation of whether that location is near the entrance. Do not represent this as unrestricted conversation.

### Verification and next checks

API discovery passed 556 tests on the build before the last prompt refinement and direct staff/privacy changes. The final 126-test linked reception and hospital subset passed, including all 23 dialogue tests. I did not rerun full discovery after the final edits. Voice discovery passed 137 tests. These counts overlap. The unit suites isolate providers. The replay exercises the server with the local model and the media trials cover the separate voice boundary. The localhost API, hospital and voice source checks matched, and the two web routes and two health checks returned HTTP 200. HTTP status is not a usability check.

This pass did not change database schema, the web layout, identity requirements, the provider selection or the staff connection protocol. It did not establish clinical readiness. Next, record consenting speakers having genuinely unscripted calls with synthetic details across languages and stages. Have people unfamiliar with the scripts judge whether each reply addressed the actual question. Track end of speech to first meaningful response, cold and warm separately, along with interruptions, staff requests, unintentional retries and exact database outcomes. Review the policy wording with the hospital. Keep the independent safety screen and require actual two-way staff audio before counting a successful transfer.

### A fresh conversation that caught two more failures

The first attempt described an uncommitted booking vaguely, routed a question about steps to the guide and mistook a sister arriving later for a request to use her details. The model returned `{"act":"guide","question":"Could you clarify if you are asking about the hospital's walk-in hours or the specific time slots available for booking?"}`. The question did not pass validation, and the guide returned no verified match. That took 14.087 seconds. After separating questions about the active task from hospital policy, this was the retest through process_turn.

| Caller | Vocura |
| --- | --- |
| Can I make an appointment for Friday? | What mobile number should I check for the patient? Please say it one digit at a time. |
| I'm a bit lost on whether we are still arranging a visit or just talking about the services | We're still at the identity check for this booking. I haven't booked a visit for this request. We can discuss general information without that check. |
| What do I actually have to do before you can show me times? | First I check the patient record, then we can choose a doctor and time. I'll ask before confirming a booking. |
| What if we left it until my sister got here? | Of course. Take your time. |
| Could somebody else help us please | I have requested a staff member. Please stay on the call. |

Middle three turns took 4.750, 4.841 and 4.423 seconds. Qwen returned `{"intent":"other"}` on all three. The new replies came from the backend's interpretation of the active task. The last turn took 40 ms without inference. This controlled retest used the same text inputs after seeing the failure. It is not a blinded naturalness score.

Another regression involved the fast routine_booking route. After five digits, “could we wait until my father arrives” kept the prefix. “the appointment is for my father” then went to the phone handler as a failed attempt, bypassing the dialogue planner. The corrected administrative route now gives proxy guidance, drops that draft prefix and keeps failures at zero. A following five digits cannot complete a number using that prefix. This covers explicit proxy wording during phone capture, not every possible change of patient across a call.

## Complete transcript replays

Each excerpt below starts with the first user turn and includes every response through the end of the case. The callers are synthetic. These are the actual final API outputs, with the spelling used for the input. Hospital information is from test data only.

### Declining verification and asking about parking

**Caller**  book an appointment

**Vocura**  What mobile number should I check for the patient? Please say it one digit at a time.

**Caller**  why do you need my number

**Vocura**  The mobile number helps me find the right hospital record before booking. Are you comfortable continuing?

**Caller**  i don't wanna give my number

**Vocura**  That's okay, I'll stop asking. I can't finish this booking without verification. You can still ask about doctors or facilities, or speak with reception.

**Caller**  can i just ask a question

**Vocura**  Of course, what's on your mind?

**Caller**  do you have parking

**Vocura**  Visitor parking is outside the main lobby.

### Helping a parent without a mobile

**Caller**  book an appointment

**Vocura**  What mobile number should I check for the patient? Please say it one digit at a time.

**Caller**  can you tell me what happens after that

**Vocura**  First I check the patient record, then we can choose a doctor and time. I'll ask before confirming a booking.

**Caller**  it's for my dad not for me

**Vocura**  For someone else, use the patient's details rather than your own. You can say staff if you'd prefer to talk to someone.

**Caller**  he doesn't have a mobile

**Vocura**  For general questions you don't need to share personal details. I can't finish this booking without verification. You can say staff if you'd prefer to talk to someone.

**Caller**  can someone else help me

**Vocura**  I have requested a staff member. Please stay on the call.

### Pausing for pharmacy information, then returning

**Caller**  book an appointment

**Vocura**  What mobile number should I check for the patient? Please say it one digit at a time.

**Caller**  i need to think about it

**Vocura**  Of course. Take your time.

**Caller**  is there a pharmacy

**Vocura**  The hospital pharmacy is on the ground floor beside the billing counter and is open from 8 a.m. to 10 p.m.

**Caller**  let's go back to the appointment

**Vocura**  Let's pick up where we left off. Please say the ten digit mobile number, one digit at a time.

**Caller**  9988776655

**Vocura**  I heard 9 9 8 8 7, 7 6 6 5 5. Is that right?

### Hindi booking and refusal

**Caller**  book an appointment

**Vocura**  What mobile number should I check for the patient? Please say it one digit at a time.

**Caller**  आपको मेरा नंबर क्यों चाहिए

**Vocura**  मोबाइल नंबर से मुझे बुकिंग से पहले सही अस्पताल रिकॉर्ड ढूँढ़ने में मदद मिलती है। क्या आप आगे बढ़ना चाहेंगे?

**Caller**  मैं अपना नंबर नहीं देना चाहता

**Vocura**  ठीक है, मैं दोबारा नहीं पूछूँगी। पहचान की पुष्टि के बिना मैं बुकिंग पूरी नहीं कर सकती। आप फिर भी डॉक्टरों या सुविधाओं के बारे में पूछ सकते हैं या रिसेप्शन से बात कर सकते हैं।

**Caller**  और क्या कर सकते हो

**Vocura**  मैं अपॉइंटमेंट, पंजीकरण और अस्पताल की जानकारी में मदद कर सकती हूँ।

### Changing languages during an explanation

**Caller**  book an appointment

**Vocura**  What mobile number should I check for the patient? Please say it one digit at a time.

**Caller**  please explain that in simpler words

**Vocura**  Let me put it another way. The mobile number helps me find the right hospital record before booking. We can discuss general information without that check.

**Caller**  speak in hindi

**Vocura**  जी, बिल्कुल। आप अस्पताल के बारे में क्या जानना चाहते हैं?

**Caller**  मुझे बस जानकारी चाहिए

**Vocura**  ज़रूर, आप क्या पूछना चाहते हैं?

**Caller**  english please

**Vocura**  Of course, what's on your mind?

### Checking the line, then asking for reception

**Caller**  book an appointment

**Vocura**  What mobile number should I check for the patient? Please say it one digit at a time.

**Caller**  can you hear me

**Vocura**  Yes, I am here.

**Caller**  i'm not sure

**Vocura**  Which part of the visit would you like help with?

**Caller**  receptionist please

**Vocura**  I have requested a staff member. Please stay on the call.

### Urgency during a change of subject

**Caller**  book an appointment

**Vocura**  What mobile number should I check for the patient? Please say it one digit at a time.

**Caller**  i need help with something else

**Vocura**  Of course, what's on your mind?

**Caller**  i can't breathe

**Vocura**  I hear that you need urgent help. I have requested a staff member. Please stay on the call. If it is an emergency, call 112.
