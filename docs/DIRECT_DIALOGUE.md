# Quiet calls and conversation recovery

> **Historical record.** Written during development; its numbers, models and branch names belong to that time. For today's results see [EVIDENCE.md](EVIDENCE.md).

## Claim and handoff

Charan's branch covers the connected receptionist, Hindi reply catalogue, transcript handling and regression tests in `services/api`, the wait prompt and tests in `services/voice`, and `tests/browser/direct_calls.py`. No schema, API contract, model or account changes. The evidence below is for the disposable demonstration hospital.

## What a caller experiences

- A pause between two groups of a mobile number used to trigger another request for all ten digits. In a synthetic call, two groups of five followed by “Yes that's right” ultimately caused a staff request. Now the first three to six digits, starting with a valid mobile prefix, can wait for one remaining group on the same locked call. The reply asks for the exact count remaining. A complete replacement number wins. Two partial groups must total ten within 60 seconds. They never establish identity. The phone stage still reads back the whole candidate and requires confirmation before lookup. These rules do not combine codes or dates. They do not support arbitrary numbers of pauses.
- The existing session phone field holds the initial group while stage is phone. The 60 seconds are a reuse limit, not a deletion timer. The stored caller transcript hides short fragments. The internal turn reply still has to carry the number for spoken confirmation. Staff display redaction and storage retention are separate controls.
- A patient who says they already answered gets an explanation or a request for the missing digits. An explicit repeat during number entry explains the pause option. Confirmations such as “that's my name” are field-specific. Asking again, correcting the entry, reading back and booking remain distinct. Unsuccessful verification and confirmation repairs are bounded. The ordinary staff and urgent checks still run first.
- Hindi and mixed-language appointment requests include recognizer variants observed on the local path. The phone step can interpret English digits rendered in Devanagari. Number-like speech elsewhere does not gain these aliases. A same-day offer speaks the date once and names the default time choice. Different dates still use the longer format.
- After an appointment check, “Where do I go?” previously went to a generic guide. A direct follow-up now checks the verified session and reloads upcoming appointments. A matching recent visit can supply location, preparation or the current summary. A changed or unavailable record cannot produce stale directions. This narrowly covers the immediately preceding summary on the same verified call, not long-term patient memory.
- A slow turn could previously trigger a spoken wait phrase after 1.8 seconds on every slow turn. The worker now allows at most one per call after four seconds of backend waiting, skips it during caller speech or takeover, and cancels the timer when the reply arrives. The timer begins after transcription. This is not a four-second end-to-end target.

## Evidence from this pass

The offline tests used synthetic Piper input, local recognition (Whisper Small and IndicConformer), local speech output, real LiveKit rooms, the FastAPI orchestrator, a disposable PostgreSQL 16 database and a separate linked synthetic hospital. No external speech credentials, live patient calls or paid credits were used. The mixed call used a Hindi-language room and code-switched administrative phrases and digits. It does not establish automatic language switching or free-form Hinglish accuracy.

| Scenario | Evidence |
| --- | --- |
| English split number | 12 turns through booking, including a time preference, repeat request, two groups, name and birth date, doctor and confirmation. No wait prompt observed. |
| Returning mixed-language patient | 7 turns, including English digits recognized in Hindi script, existing-patient check, doctor by position, confirmed visit and thanks. No wait prompt observed. |
| Hindi registration | 9 turns from department request to new patient, date of birth, doctor, confirmation and thanks. No wait prompt observed. |
| English call back | 8 turns from appointment inquiry through a two-part number, “I already told you that”, confirmation, date check, directions and thanks. No further booking. |
| Staff and emergency | 2 turns to a routine staff request and 3 turns to a Hindi urgent request during identification. The urgent call recorded urgency without a booking. No human answer was simulated in these scenarios. |

These six completed runs total 41 patient turns. The initial probes, failed attempts and additional replays are separate. Two scripted sequences ran alongside each other for part of this test. In separate database checks all three Vocura bookings matched the hospital appointment, patient ID, slot ID, start, booked status and voice source. A read-only follow-up left the total at three. This is a functional check with a small synthetic sample, not a workload benchmark.

A separate five-turn Hindi room probe asked for a polite repeat, spoke five digits and then the other five, and gave an emergency warning at readback instead of confirming. The caller received the requested remaining-digit count, correct full readback and urgent response. The first audible emergency response started 1.34 seconds after simulated input ended. The database showed triage and no booking. This timing does not measure staff answer time.

The harness waits for response captions and agent audio. It checks the phone and name before agreeing, checks the selected doctor and offered time, and verifies the receipt. It does not judge pronunciation or comprehension. The English booking took 2.15–6.01 seconds to first audio per turn. The English follow-up on directions went from a 6.17-second wait prompt followed by a guide failure to the correct location starting at 2.12 seconds on one replay. This is not a matched latency benchmark. A Hindi repeat took 6.20 seconds to a wait prompt on one replay. Others produced the requested response in about two seconds. Local English verification remains slow. Full-context recognition and privacy limits remain in place.

## Repeats and deployment notes

A test regression caught a Hindi repeat listing every option after the caller selected the second time. The expiry-aware path now handles translated time and repeat commands. An earlier spoken replay returned the right time but took 5.65 seconds to first audio, including 3,978 ms in the API. Recognized repeat commands no longer wait for the model on an active offer. A later replay clipped the last vowel of “फिर से बताइए” and cleared the offer. Added that exact clipped form and tested the selected time, no model call and no write through the orchestrator. On the final spoken sequence the recognizer returned the full phrase. The selected 11:15 slot was repeated once, with 28 ms in the API and 1.60 seconds to first audio, with no booking. The clipped spelling was checked by API test. Unrecognized phrases can still clear a pending offer. Do not accept a guessed confirmation.

Local deployment reused the installed service dependencies. The first startup health check timed out while the voice processes were warming up alongside isolated tests. The worker registered and became healthy without a restart. A cold deployment needs a readiness check before a caller is admitted.

## Reproduce

Follow the [isolated offline setup](RECEPTION_WORKFLOW.md) with a fresh synthetic database, the prepared local models in `.runtime/speech-models` and the current API and voice source mounted. Use the test project only. The source of the phrases is [direct_calls.py](../tests/browser/direct_calls.py). The local runner synthesizes them in memory. To reproduce known-patient calls on a fresh stack, run the following sequences in order. The new scenario creates the record with the date used by return-mixed. In the observed run this fixture had already been registered in a Hindi probe.

```sh
demo exec -T -e PYTHONPATH=/app voice python -B -u /browser/direct_calls.py new return-mixed register-hi
demo exec -T -e PYTHONPATH=/app voice python -B -u /browser/direct_calls.py split check staff hindi
```

Keep these fixtures off a live hospital. On repeated runs reset only the disposable test project. Check booking IDs against hospital appointments separately. Run Python unittest discovery in the API and voice test environments. The API suite needs isolated schemas and synthetic service credentials. Preserve device, phone and per-call turn limits. A first test invocation overrode those and failed three rate-limit expectations. The rerun kept their defaults. Final discovery passed 480 API tests and 110 offline voice tests. The API suite uses controlled model fixtures. Existing local service images supplied dependencies.

## Remaining validation

Real people, accents, interruptions over telephony, a cloud provider, natural language switching mid-call, concurrent load and noisy environments need separate tests. Approval of localized prompts and escalation behavior remains a hospital responsibility.
