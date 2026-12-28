# Quiet Hinglish turns

> **Historical record.** Written during development; its numbers, models and branch names belong to that time. For today's results see [EVIDENCE.md](EVIDENCE.md).

Charan's branch. Local language routing, administrative requests, service tests, offline replay and linked room checks. No change to the database schema, billing, external interfaces, voice models or cloud settings.

## What was heard

* A synthetic caller said “हेलो, मेरी अपॉइंटमेंट कब है?” The original transcript was correct. The greeting prevented direct handling and the first audio after 5.38 s was a hold. The next turn needed to be a verified lookup, not a new offer. The same request now goes directly to mobile verification (1.29 s in the rerun). These are single observations under different host load, not production percentiles.
* “प्लीज़ मेरा अपॉइंटमेंट रीशेड्यूल कर दीजिए” came through with the clipped “र शेड्यूल”. First audio was a hold at 5.71 s. A full reschedule request and the ambiguous fragment now follow separate paths. The fragment triggers clarification before looking up a patient. An unambiguous move still needs verification and agreement.
* The API accepts either script within a sentence. Two distinct cues can change the reply language on eligible public voice turns. Closed scheduling phrases cover Hindi weekdays, English weekdays spoken in Hindi, morning and afternoon, including repairs during identification. The original words remain available to safety checks. Free speech is not reduced to a list of keywords. A new time preference cannot confirm an appointment.
* On selected Hindi public turns with local bilingual recognition, the language check can skip unused Whisper padding. It keeps the audio and at least two seconds of context when shortened. An English lead is checked with the ordinary window before switching. A switch can therefore cost an extra probe. Private answers, English-start routing, overlap review, thresholds and the original transcription window are unchanged.

## Replays with real voices

DataHive AI, [Hindi Conversations sample](https://huggingface.co/datasets/datahiveai/hindi-conversations-sample), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), revision 6a062ffc3bcf2103cd4dd82b8b245a15b7622bac. Two shortest conversations with India on both ends in the metadata. The country tags are not independent speaker verification. Unscripted everyday dialogues, not hospital calls. No added noise. Neither room silence nor an anechoic recording is established.

Place the original preview/hi_000008.mp3 and preview/hi_000004.mp3 in .runtime/voices/datahive. The runner verifies both hashes, resamples to 16 kHz and passes both complete channels separately through the worker's Silero silence setting and the local recognizer. It compares the old and new windows on each detected segment, alternating order, with the same warm models and two CPU threads. Both start in Hindi. No mixed-channel separation, human transcription references, live assistant interaction or clinical safety labels. Raw recordings and transcripts are excluded from version control.

With tests mounted at /tests, .runtime/voices at /fixtures and the local speech models at /models in the offline voice image, run

~~~sh
PYTHONPATH=/app:/tests LOCAL_HINDI_MODEL=indic SPEECH_MODELS=/models python -B /tests/check_quiet_dialogue.py /fixtures/datahive
~~~

| Source | Duration | Segments | Empty both | Changed text or language | Median s before → after | p95 s before → after | Total decoder s before → after |
| --- | --- | --- | --- | --- | --- | --- | --- |
| hi_000008 | 304.32 s | 118 | 11 | 0 | 0.412 → 0.312 | 0.605 → 0.680 | 42.642 → 40.225 |
| hi_000004 | 336.96 s | 144 | 13 | 0 | 0.469 → 0.367 | 1.649 → 0.774 | 76.637 → 59.829 |

Both recordings together took 119.279 → 100.054 decoder seconds in this paired run. First-file p95 got worse. An earlier candidate that often repeated language identification took 56.191 s instead of 40.326 s on the first recording and was dropped. Timings vary under load, including concurrent test rooms during this run. These figures exclude endpointing, networking, hospital lookups and speech generation. A segment can be a short backchannel or a sound. The 24 empty results need human labels before calling them missed words. Unchanged text is a regression check, not proof of accuracy.

## Recognition compared with meaning

The existing research samples are under .runtime/voices/sample (Trelis/CoSHE-500 and Google FLEURS) and .runtime/voices (L2-ARCTIC). See [speech evaluation](SPEECH_EVALUATION.md) and tests/prepare_speech_checks.py for provenance and use limits. No cloud uploads or credits. Public audio went only to isolated local decoders.

* With local Hindi selected and public language detection enabled, the same 24 original Hinglish test clips from CoSHE yielded 1,298 edits / 1,939 reference words both before and after (66.94% word error rate, 600.94 s audio). No empty transcripts. None of the 759 Latin words aligned exactly. IndicConformer renders the speech in Devanagari. This score penalizes orthography and real errors. No claim of improved general dictation. Median decoder time was 2.96 s originally and 3.58 s on a busier rerun. Long-clip acceleration is unproven.
* With the same Hindi start, the first six FLEURS clips stayed in Hindi (17 edits / 115 words). Only 13 of 16 L2-ARCTIC English clips switched to English (39 edits / 155 words across all 16). The 0.90 switch threshold is conservative. A separate [English-start test](CONTINUITY.md) cannot establish reverse-switch accuracy. Do not weaken the threshold on this small sample alone.
* Rerun with PYTHONPATH=/app:/tests LOCAL_HINDI_MODEL=indic SPEECH_MODELS=/models python -B /tests/check_language_routing.py /fixtures --language hi-IN --all-mixed. Each line contains source, index, detected language, decoder seconds, edits, reference words and recognized words. The default English-start six-clip subsets are unchanged.

## Hospital workflow checks

Only synthetic identities and the disposable offline hospital from [Quiet voice](QUIET_VOICE.md). Direct room tests use Piper-generated caller audio, real LiveKit media, assistant captions and audio, the FastAPI orchestrator and PostgreSQL. None are live human conversations. The first three scenarios share one synthetic patient. On fresh data run

~~~sh
PYTHONPATH=/app python -B /browser/direct_calls.py register-hi check-mixed repair-mixed hindi staff
~~~

A Hindi registration, doctor choice, explicit confirmation and thanks completed in nine turns. The linked hospital and local booking agreed on patient, appointment, slot and start. The next lookup reached the visit summary after mobile readback and date of birth in four turns. Neither call played a hold. A separate Hindi booking, repeat and urgent warning recorded urgency with no booking. A request to speak to staff reached a non-urgent handoff. These checks do not establish two-way staff audio.

The initial move replay failed twice. The same synthesized sentence produced different spellings, including “अपॉइंटमेेंट रिशेड्यूल” and “अपॉंटमेेंट रिशेड्यूल”. The server incorrectly chose a fresh booking. No appointment was committed. The shared appointment grammar now handles missing vowels and duplicated signs in closed requests. If a reschedule word survives but the appointment is unclear, a generic booking classification cannot start a new booking in place of clarification. Exact clipped and unknown examples, warnings, mixed weekday repairs and verification are covered by services/api/test_hospital_desk.py. The linked API test checks the original slot before the code and before confirmation, then verifies the same appointment moved exactly once.

The final synthetic reschedule call heard the mobile prompt in 1.25 s and reached hospital_sessions purpose reschedule, stage code, after readback and birth date. No hold. I stopped the room check there. The local booking and demo hospital still agreed on exactly one unchanged visit. This checks the code gate in a voice room. The separate linked API test continued through confirmation with a synthetic test code. No real SMS, staff conversations or cloud traffic were used for these room tests.

Final service discovery passed 499 API tests and 116 voice tests. See services/api/test_hospital_desk.py and services/voice/test_free_speech.py. The room checks were run in stages during development. Re-run on real devices with consenting volunteers using invented records before drawing conclusions about unconstrained hospital dialogue, accent robustness, noise, interruptions or latency under sustained load.
