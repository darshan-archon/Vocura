# Sustained offline voice recovery

Partial result on Combined, starting from 1f405ba. All calls used disposable hospital data, an isolated API, local recognition, Qwen2.5 3B and Piper. No production calls, paid services or writes to real records. [Aggregate results](../tests/evidence/sustained_recovery.json) and [caller cases](../tests/browser/failed_dialogues.json).

## What was replayed

The 15 historical failures came from four development versions. They are a selected regression set. We had only the observed synthetic questions for each failure, including one caller that failed before the first question. Case 11 is therefore a replacement. The first run filled missing turns using local Qwen, then added three new improvised calls within facility goals. The comparison pinned every available question from that run. The fixture's observed_before field gives the length of the original prefix. Unobserved suffixes are still improvised. The generated visitor sometimes produces unnatural speech or Hindi instead of code-switching.

Each run used six waves of three simultaneous LiveKit rooms on the same stack with one decoder thread per worker. A DataHive Hindi greeting was followed by synthesized questions, including English from a US Piper voice. A pass requires four answers with audio and matching generic caption checks, no detected transfer after the questions, a sign-off and observed disconnect. This measures call completion. It does not validate answer content. The 22-second question wait was unchanged. A missed question stops that case.

| Measure | Initial run after recognition and greeting changes | After directory and clarification changes |
| --- | ---: | ---: |
| Recovery group closed | 7/15 | 12/15 |
| Additional trio closed | 2/3 | 3/3 |
| Database handoffs | 2 | 0 |
| Interrupted replies recorded | 6 | 1 |
| Matched question replies | 53 | 70 |
| Overall median seconds | 2.993 | 2.780 |
| Same 53 question positions, median seconds | 2.993 | 3.313 |
| Same positions, nearest-rank p95 seconds | 12.706 | 12.224 |
| Maximum seconds | 13.933 | 15.558 |

Both commands exited nonzero. Only 28 of the 53 shared positions were faster. Input end to first audio includes possible wait messages and excludes missing replies. Timing is sensitive to warmup, generation load, scheduling and transcription variation. Pinning the additional caller text reduces generator work. Neither run estimates population success or demonstrates lower end-to-end latency.

One distorted parking question triggered a second safety screen alarm. A later run heard a different word. A second handoff followed a garbled pharmacy question. No urgency thresholds were relaxed. Zero transfers on replay does not prove the false alarms are resolved. The initial run also started patient identification on a location question. The new controller asks which parking detail is needed after screening. Distorted pharmacy hours can ask for clarification without assuming a booking. Complete public Hindi location and hours utterances can retain the native reading without another decoder. Extra clauses and protected information remain outside this shortcut.

Three remaining failures were cases 3 and 8 (misheard farewells) and 5 (interrupted answer to a pharmacy question). The latter took 4.92 seconds to the API turn and another 4.95 seconds in the API, including 4.32 seconds of model time. Closed calls also contained errors. In cases 14 and 17 an unclear facility name led to clinic hours. The subsequent change asks for the facility after screening instead. A matching repeated goodbye now requires the previous clarification to have completed playback. No automatic hangup based on a single distorted fragment. Final API checks passed 209 per engine and the worker suite passed 84.

## Focused rechecks

Cases 3, 5 and 8 ran together after the follow-up fixes. First attempt closed 2/3 with all 12 replies, no handoffs, median 3.242 s and maximum 17.725 s. Case 5 reached the pharmacy clarification in 39 ms API time but the subsequent goodbye retry failed. Refined the repeated sign-off check to tolerate different spellings on the two attempts with a completed intervening clarification.

Final focused attempt closed 3/3 with all 12 replies, median 3.168 s and maximum 9.761 s. All three final playback receipts completed. No interruptions or handoffs. All three said goodbye successfully on the first attempt this time, so the repeated sign-off fix specifically is supported by API tests, not by that final audio run. Case 8 received a repeated parking clarification. Do not combine these focused runs with the full replay to claim 15/15. The full matrix was not repeated after the last refinements. The highest remaining priorities are slow language probes, handling incomplete speech without repeating questions and independently testing mixed-language emergencies.

## Recorded speech

The mixed recognizer now prepends 160 ms of zeros in memory to segments of at least three seconds. This changes encoder alignment without removing audio or waiting for additional input. A separate 24-clip trial and the concurrent run both returned 820 edits. The local test set was used for tuning, so the gain needs independent confirmation.

| Recordings | Earlier word errors | Current word errors | Current WER | Median decode in concurrent subset | Worst decode in subset |
| --- | ---: | ---: | ---: | ---: | ---: |
| L2-ARCTIC Indian English, 16 | 4/147 | 4/147 | 2.72% | 1.195 s | 5.524 s |
| CoSHE Hindi, 24 | 89/520 | 79/520 | 15.19% | 7.101 s | 24.839 s |
| CoSHE mixed, 24 | 844/1939 | 820/1939 | 42.29% | 11.467 s | 35.490 s |

The first 16 recordings per language were synchronized across three lanes. No empty outputs. Mixed Latin matches increased from 234 to 243 of 759. The concurrent human replay overlapped separate API tests and used two decoder threads. It measures recognition only. These clips are unrelated to the full calls. No consented live volunteers, physical devices, Sarvam or Groq were tested. No clinical validation.

## Reproduce from the repository root

Requires the existing offline images, cached models, host Ollama and .runtime/voices with DataHive, sample and L2-ARCTIC archives. Keep the original fixture splits. Run the commands separately.

```powershell
$env:VOCURA_DECODER_THREADS="1"
$env:VOCURA_FAILURE_MATRIX="1"
$env:VOCURA_RECHECK="0"
python -B -u tests/evidence/live_dialogue.py --offline en hi mix
$env:VOCURA_RECHECK="1"
python -B -u tests/evidence/live_dialogue.py --offline en hi mix
docker run --rm --network none -e LOCAL_HINDI_MODEL=indic -e OMP_NUM_THREADS=2 -e SPEECH_MODELS=/models -e VOCURA_LOCAL_HINGLISH=1 -e PYTHONPATH=/app:/tests -v "${PWD}/.runtime/speech-models:/models:ro" -v "${PWD}/services/voice:/app:ro" -v "${PWD}/tests:/tests:ro" -v "${PWD}/.runtime/voices:/fixtures:ro" --entrypoint python vocura-voice:latest -B /tests/evidence/human_load.py
docker run --rm --network none -v "${PWD}/services/voice:/app:ro" -w /app --entrypoint python vocura-voice:latest -B -m unittest test_hinglish test_names test_decode_ahead test_takeover_media test_local_factory
python -B -c "import sys;sys.path.insert(0,'tests');import v3_lab as v;service=v.service;v.service=lambda name,env,*cmd,**kw:service(name,env,'run_tests.py','--jobs','4','test_reception_dialogue','test_call_history','test_booking_check','test_urgent_screen','test_enquiries','test_navigation','test_control',**kw);v.run('history')"
```
