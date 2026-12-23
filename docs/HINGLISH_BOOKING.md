# Hinglish recognition and outpatient scheduling

> **Historical record.** Written during development; its numbers, models and branch names belong to that time. For today's results see [EVIDENCE.md](EVIDENCE.md).

## Scope and handoff

Charan’s branch, baseline 656226c. Scope covers the linked hospital booking path, voice worker, local model preparation, Compose switch, quiet call replays and regression tests. No schema change. The standard speech stack is still the default. All identity data in these checks was synthetic. No paid inference, real patient communications or real appointments.

## What the patient experiences

- “I’m having a headache” prompts a choice about booking with General Medicine or asking staff for advice. A skin allergy can prompt the equivalent question about Dermatology. Availability is checked against the connected hospital. A service that is missing still needs a person. No diagnosis is given.
- “Mujhe sir dard hai kal subah appointment chahiye” goes into the usual verification flow with the time preference. A symptom by itself cannot confirm a slot. In a registration step a reason can fill a missing department without overwriting a doctor the caller chose. Verification resumes with the outstanding question, including a partial number.
- The receptionist asks for the first five digits after hearing an invalid length. It reads the complete number back before lookup. A complete replacement number is still accepted. No guessing missing digits.
- Emergency, hearing, identity and explicit staff checks still come first. New warnings include a sudden severe headache and swelling of the throat or tongue. The reason parser recognizes a bounded vocabulary around a single complaint. It does not drop extra clinical detail to force a booking. Unknown phrases can still reach the intent model or a clinician. The general symptom router and the standalone registry have not been converted into appointment shortcuts.

The focused tests initially had 12 failures across four methods and their subtests. See `services/api/test_hospital_desk.py` under `VoiceJourneyTests`, `department_guide.visit_reason`, `main.reply_for`, `routing.handoff_reason` and `hospital_desk.turn`. Review the department options and escalation wording with hospital staff before deployment. Warning examples were checked against [NHS headache guidance](https://www.nhs.uk/symptoms/headaches/) and [NHS anaphylaxis guidance](https://www.nhs.uk/conditions/anaphylaxis/). These examples do not establish triage sensitivity or specificity.

## Local recognition experiment

Same 24 CoSHE public test clips as [the earlier quiet replay](QUIET_MIXED_CALLS.md), 1,939 reference words, 75 segments at 520 ms, same scoring and no added noise. As before, each segment is measured as a public Hindi-selected utterance. The audio was already present locally. We did not verify room conditions or whether external model training data overlaps the samples.

| Local configuration | Word edits | WER | Empty |
| --- | ---: | ---: | ---: |
| Previous worker replay at 656226c | 1,169 | 60.29% | 0 |
| Bilingual transducer alone, exploratory | 863 | 44.51% | 1 |
| Optional path with fallback | 993 | 51.21% | 0 |

WER counts substitutions, insertions and deletions per reference word. Writing an English word in a different script can count as an error. The guarded path removed 176 edits, a 15.1% relative reduction. These clips have been evaluated before. They measure neither hospital booking accuracy nor the WER over entire live calls. A separate check on eight development clips found that forcing Whisper Small into Hindi, English, or Hindi with a bilingual prompt produced 765, 415 and 781 edits respectively, compared with 401 on the existing path over 603 words. We did not adopt those overrides.

The optional [Hinglish transducer](https://huggingface.co/addyo07/nemotron-3.5-0.6b-hinglish/tree/8b1551880be47ea6f91fe79c0028d0a0d65b1a59/model/onnx) uses the existing sherpa-onnx CPU runtime. Four pinned files total about 682 MB. Check upstream model, base model, voice and data permissions before deployment. In particular, the existing Hindi Piper voice has noncommercial restrictions. A worker took 44.52 s to initialize under competing load and logged memory warnings. This is not a capacity measurement. Each warm process loads its own models. Keep this experimental switch off on constrained machines.

`services/voice/hinglish.py` checks hashes before loading. In local or hybrid mode the extra reading is eligible only on local fallback, on the first two public Hindi-selected turns of 3–30 seconds with known call state. The existing Hindi reading can block the extra pass for warning, denial, staff, identity and transaction cues. Short, protected, empty, incomplete or failed readings use the standard path. The worker checks eligibility again after inference. A private prompt, a resumed question, a pending offer or staff transfer closes the mixed opening for that worker. No changes to cloud authorization or provider priority. Phrase guards cannot guarantee that either recognizer heard every warning. The model comparison deliberately exercises eligibility on each segment, including segments that would be too late in a live call.

## Evidence from conversations

DataHive AI [Hindi Conversations sample](https://huggingface.co/datasets/datahiveai/hindi-conversations-sample), CC BY 4.0, attribution and revision in [quiet turns](HINGLISH_TURNS.md). We ran the two complete unscripted nonclinical conversations through segmentation and local recognition, preserving separate channels. India is listed at both ends in the dataset. Neither file has a reference transcript in this test. The counts below describe speech activity detector segments, which can include short noises. We have no basis for assigning word accuracy or intent success to them.

- hi_000008.mp3 had 116 segments, 12 empty, 11 of those shorter than 1.5 seconds.
- hi_000004.mp3 had 139 segments, 12 empty, 8 of those shorter than 1.5 seconds.

**Assembled voice call.** In the disposable LiveKit stack a real DataHive greeting and a recorded Indian English time preference (L2-ARCTIC TNI a0390) were mixed with twelve generated Hindi or Hinglish turns. The headache request advanced to verification. In the first attempt the recognizer heard seven digits instead of ten, and the original test timed out at readback. A second run heard the complete number, registered the synthetic caller, switched from tomorrow afternoon to Friday morning, offered Dr Anil Rao, booked once and handled thanks. All 14 turns used rules. First audio was 1.17–4.63 s, median 2.37 s, with no hold. Other tests ran at the same time. The second call did not need the split-number repair.

**Linked hospital API.** A separate English request for a skin allergy led to Dermatology, with a deliberate seven-digit failure and a five-plus-five recovery on the same call. Repeating the final confirmation with the same turn ID left exactly one appointment with Dr Meera Kapoor. The lower-case English name went through local intent screening and took 5.12 s. The strict name check was retained because arbitrary lower-case speech can include a warning. Nine other turns were deterministic. Both bookings matched their hospital records on patient, appointment, slot, start, source and status. This was an HTTP test with a real local database, without audio.

**False urgent request found during audio testing.** In a separate assembled call, the local Hindi decoder returned “मुझे इसकी नलर्जी है” for “मुझे स्किन एलर्जी है”. Intent screening raised an urgent alert. The exact standalone ambiguity now prompts clarification, with no identity or booking operation. A replay using the running API asked about Dermatology, accepted “जी हाँ”, then interrupted verification for the same phrase with a breathing warning. These three rule-based turns took 33, 39 and 45 ms in the API. There was no booking. A separate audio replay heard the correct Hindi words, offered Dermatology, started verification, then responded to the breathing warning with first audio at 2.73 seconds. A real DataHive greeting was followed by three synthetic phrases. Neither run proves how an unseen misrecognition will be handled.

## Final verification

API discovery passed 525 tests on disposable PostgreSQL and voice discovery passed 125. The optional decoder replay was repeated after reusing the Hindi reading on fallback and again returned 993 edits. Of the 24 empty dialogue segments, 19 lasted less than 1.5 s. No content was invented to fill them. Compose configuration validated. After adding the worker guard for resumed and pending prompts, the four-turn skin replay was repeated on the restarted API and worker. It offered Dermatology at 1.38 s, asked for verification at 1.59 s and responded to the breathing warning at 2.23 s. No appointment was made on that call. The longer headache call was completed earlier in this pass. Timings are individual observations from a workstation running other checks and include silence detection. The mixed decoder was enabled in this stack. We did not instrument which decoder produced every live transcript.

## Reproduction

1. Use the isolated linked hospital, model and recording mounts in [quiet mixed calls](QUIET_MIXED_CALLS.md). Keep cloud seconds at zero. Use `python services/voice/prepare_models.py --output .runtime/speech-models --with-hinglish` to provision the pinned files. Set `LOCAL_HINDI_MODEL=indic`, `VOCURA_LOCAL_HINGLISH=1`, and `STT_PROVIDER=local` in the test worker. Keep the voice model directory read-only. Rebuild the voice image for a checkout without source mounts. The normal Compose switch defaults to zero.
2. With the worker environment, `PYTHONPATH=/app:/tests`, and offline public fixtures, run `python -B /tests/compare_quiet_endpoints.py /fixtures/sample --mixed` and `python -B /tests/check_quiet_dialogue.py /fixtures/datahive --mixed`. To reproduce the old route, turn the switch off and omit `--mixed`. The baseline endpoint runner reports two thresholds. Compare the 520 ms row only.
3. In a fresh isolated test hospital run `python -B /browser/recorded_turns.py headache TNI` and `python -B /browser/recorded_turns.py skin TNI`. A fresh mobile number and an available Friday morning slot are required for the registration case. Run API and voice unittest discovery separately. Never mount personal data, keys or the regular hospital database.
4. Next validation needs consented, unscripted callers responding to the live assistant, a bilingual review of warning and denial pairs, different speakers and independent reference transcripts. No actual nurse connection, production capacity, cloud accuracy, live telephone performance or clinical readiness was established here.
