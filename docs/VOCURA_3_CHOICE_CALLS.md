# Combined · Appointment choices, voice completion and mixed speech

## What changed

The spoken offer and the patient panel used different queries. The panel kept the first six available slots and inserted a missing first offer. It could still hide the other two times read out. The panel now starts with the held time and rechecked alternatives from the call, followed by other suggestions. The time selection and the doctor menu are beside the voice controls. Extra times can be expanded. Tapping a time still goes through the normal conversational confirmation path.

The phone readback was not hanging in the reproduced recording. After the correct Hindi confirmation, the server asked for the date of birth. This protects whether a phone has a hospital record. The old fixture waited for a name prompt. The test now explicitly identifies a new patient after the date question. The doctor test also checks the options returned by the API, rather than relying solely on the old spoken menu. Spelling recovery uses the text entry point on the same call when two spoken attempts miss the requested name.

The server records farewell intent on an eligible turn. A completed playback receipt from the current voice owner can close the call under lock only while the same turn is latest and no unresolved staff request, pending screen, open operation, offer or active hospital session blocks it. A typed farewell uses the API response. The voice worker closes the LiveKit room, and the patient page can recover the closure from the existing call event. A broad expression of gratitude is insufficient. Simple thanks after a completed booking can finish it. A bare thanks is deliberately not an automatic hang-up in the middle of a conversation.

Voice playback receipts and hybrid authorization checks reuse the per-job connection pool with independent deadlines. Partial spoken numbers and unfinished sentences avoid speculative API work. Real turns retain normal server checks. These are reductions in work, not a promised speech latency.

## Speech recognition experiment

24 CoSHE test recordings, 1,939 reference words, existing score_speech normalization. Public local openings in hi-IN with automatic detection, no provider egress. Earlier baseline 1,109 errors (57.19%). A four-path beam experiment returned 1,122 errors (57.86%) and was discarded. Breaking long recordings into contiguous windows near local energy minima gave 907 errors (46.78%). The integrated replay reproduced 907 with no empty clips. That is 202 fewer edits, 10.42 percentage points or 18.2% fewer relative to baseline. The same evaluation set informed the experiment. It is not an independent holdout.

The option VOCURA_LONG_MIXED=1 requires local mixed recognition and permission for the public opening, with mono audio over 11 and up to 60 seconds. Windows are combined before a single server decision. Verification, secondary reads and cloud speech are excluded. It defaults off pending separate safety, short-turn and latency validation. This is not a measurement of Sarvam on localhost.

Reproduce from the checkout with the existing offline fixtures and images. No actual hospital, communications, patient data or external speech keys are needed.

~~~powershell
$m=(Resolve-Path .runtime/speech-models).Path;$f=(Resolve-Path .runtime/voices).Path;$t=(Resolve-Path tests).Path;$v=(Resolve-Path services/voice).Path;docker run --rm --pull=never --network none -v "${v}:/app:ro" -v "${m}:/models:ro" -v "${f}:/fixtures:ro" -v "${t}:/tests:ro" -w /app -e PYTHONPATH=/app:/tests:/tests/evidence -e SPEECH_MODELS=/models -e LOCAL_HINDI_MODEL=indic -e VOCURA_LOCAL_HINGLISH=1 -e HF_HUB_OFFLINE=1 -e VOCURA_LONG_MIXED=1 -e OMP_NUM_THREADS=1 vocura-voice:latest python -B -c "from human_load import *
model,_=load_models(cpu_threads=2)
rec=LocalRecognizer('hi-IN',model)
totals=Counter()
for n,(ref,pcm) in enumerate(recordings('mix')):
 result=rec.decode(rtc.AudioFrame(pcm,16000,1,len(pcm)//2),detect_hindi=True)
 totals.update(errors(ref,result.text))
 if n%6==5:print(n,totals,flush=True)"
~~~

## Checks

- Live Groq replay in tests/evidence/fee_recheck_live4.jsonl, Hindi consultation fee plus UPI, HTTP 200 validated answer, 1,561 ms API time. A single success does not rule out intermittent refusals or quota limits.
- node tests/browser/choice-layout.mjs, Chrome component fixtures for doctor and time controls at widths 360, 390 and 1280, English and Hindi. All 12 passed including expanding alternatives and sending the time selection. No real microphone in the layout fixture.
- python -B tests/evidence/worker_trial.py booking en hi, isolated LiveKit, PostgreSQL, local speech, Qwen and demo hospital, Groq disabled. Recorded speech and Piper are assembled into scripted conversations, not recruited live callers.
- Three-room English passed six exchanges. First audio in seconds was 4.20, 4.57, missing with hold, 4.23, 3.82 and 3.67. The five measurable turns had a median of 4.20 seconds versus 5.46 in the earlier trial. Different background work and one trial per version prevent a causal comparison.
- Three-room Hindi passed five exchanges. Times were 2.50, 3.71, 4.22, missing with hold and 1.53 seconds. The runs include background lab activity. The rooms overlapped at the start but the long booking continued after the other two ended. This is not sustained capacity validation.

- python -B tests/v3_lab.py dialogue ran 208 tests under each engine configuration. Some tests pin the unified engine themselves. Scenarios include screen times after a changed date, a doctor ordinal with a conflicting mock classifier, unclear doctor selection plus an emergency, voice playback interruption and supersession, preserving booked visits, and typed goodbye.
- The targeted voice suite passed 151 tests, including verifying that incomplete phrases do not start rehearsals, that all audio samples survive windowing, that private/secondary speech cannot opt into that path, and that room closure waits for confirmed terminal playback.
- TypeScript, the Docker web build and git diff --check passed. The refreshed localhost API and voice files were matched to their working tree hashes. Localhost uses live Sarvam configuration. The isolated worker trial uses local speech. The Groq test used synthetic text.

## Failures observed while iterating

A previous attempt misheard a name twice. Never confirm a guessed spelling. A caller can submit the corrected name as text. The assembled replay has an explicit text recovery step when needed. A later concurrent booking reached registration but the dialogue listener reinterpreted an ordinal as a preference. Another run transcribed the first sound incorrectly and triggered clinical handoff. Exact ordinals now reach the existing menu validator. Unclear matching sounds attached to a full doctor-choice phrase prompt a repeat of the roster after hard warnings and cross-turn checks. No fuzzy doctor selection or booking is permitted. These fixes do not prove recognition on arbitrary live voices.

## Final isolated booking run

Worker trial booking passed with recorded human clips plus synthetic speech. The caller corrected the day and period to Friday morning, paused, repeated the question, supplied and confirmed the mobile number, explicitly identified as new, supplied and confirmed the name, and gave the DOB. The roster-bound first doctor was Dr Anil Rao. The offer Friday 1 January 2027 at 09:30 appeared in the screen payload and required separate confirmation. The test checked the appointment reference, exact slot and cancellation state. The caller said थैंक यू सो मच, the assistant replied आपका स्वागत है। नमस्ते। The final database row showed farewell true, playback completed and closed_at populated. The test waited for RTC disconnection before retrieving the final slip and verified the booking remained identical.

First audio from end of input in seconds, before the final farewell, was 2.50, 2.84, 4.57, 2.18, 3.98, 3.03, 3.59, 1.34, 2.05, 2.59, 1.40, 3.13, 2.73, 1.61. No reported holds. This final run was a solo call. It did not need typed spelling recovery. A separate API regression checks that a corrected Devanagari spelling is read back and still needs confirmation. A successful final call does not erase earlier failures or prove the full mixed-channel recovery in live conditions.
