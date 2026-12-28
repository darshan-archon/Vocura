# Speech under interference and safe confirmations

> **Historical record.** Written during development; its numbers, models and branch names belong to that time. For today's results see [EVIDENCE.md](EVIDENCE.md).

18 December 2026 · Darshan’s Vocura · starting point fd12744 · synthetic demo and noncommercial research

## Follow-up

The [directory and load pass](DOCTOR_CHOICE.md) supersedes the three local Qwen-dependent outcomes
below. The same saved warning transcripts now route by deterministic rules. It also records an
additional eight-clip matched study, per-clip variation and a three-room local burst.
The original results remain below for comparison.

## Measured recognition

We decoded the same 72 audio inputs once per provider. The 24 primary recordings are human speech.
Each was tested clean, with recorded rain plus an 8 kHz mu-law round trip, and with competing English
speech. The target was 10 dB louder than rain or 5 dB louder than the other voice, measured over the
whole clip. Interference was repeated or cropped as needed. Every English pair used different readers.

| Language | Clips per condition | Reference words | Clean local / cloud | Rain and phone local / cloud | Overlap local / cloud |
|---|---:|---:|---:|---:|---:|
| English, four Hindi-first-language readers | 16 | 155 | 8.4% / 9.0% | 25.8% / 15.5% | 20.0% / 25.8% |
| Hindi | 4 | 85 | 11.8% / 7.1% | 27.1% / 9.4% | 27.1% / 9.4% |
| Hinglish | 4 | 352 | 57.4% / 14.5% | 75.3% / 19.0% | 81.3% / 43.5% |

Word error rate counts edits per reference word. Extra words from the second speaker and spelling a
word in the other script can increase this score. The primary transcript is the only scoring target.
No speaker separation is implemented. Four Hindi L1 readers cannot represent all Indian English accents.
The Hindi and Hinglish subsets reuse the first four test entries in each existing sample manifest.
They are development evidence. No inference about clinical performance or the best English provider
is justified by this sample. [Detailed counts and timings](evaluation/overlap-2026-12-18.json)
cover full clips. CPU load varied across runs. Timing does not measure the end-to-end conversation.

English used the hybrid local recovery path (Whisper Small with language detection) and Saaras v4
automatic language. Hindi and mixed speech used IndicConformer and Saaras v4 fixed Hindi code mixing.
Keep the existing hybrid choice. The main observed cloud advantage is on mixed Hindi-English speech.

## When the words actually matter

The safety probe mixed **synthetic** English and Hindi prompts with real interference. Seven urgent
and seven nonurgent prompts each ran twice per provider. Both recognition paths received identical
audio. Replays used the standalone FastAPI entry point, disposable PostgreSQL and local Qwen.
They inspected actual handoffs, triage, verification, offers and bookings. No bookings were written.

| Observation | Saaras v4 | Local fallback |
|---|---:|---:|
| Urgent prompts reaching urgent queue | 14/14 | 14/14 |
| Of those, decided by deterministic rules | 14 | 11 |
| Of those, decided by Qwen | 0 | 3 |
| Nonurgent prompts marked urgent before changes | 2/14 | 7/14 |
| Nonurgent prompts marked urgent after changes | 0/14 | 0/14 |

These are replays of the same outputs used to develop the fixes. Three local warnings lost critical
words. A model decision on damaged text is fragile even when the outcome is correct. One local Hindi
denial became a single fragment. The first turn requested repetition. A second garbled turn requested
human review. This was a recovery, not correct first-turn transcription. Isolated English symptom
denials can remain in conversation after contextual screening, as required by test_escalation.
The initial replay assertion overcounted these as failures. The table counts actual urgent flags.
The raw label "negative" in the evidence means no offer, verification, write or handoff.

- After an acoustic question, an affirmative reply previously created a booking. A failing API test
  reproduced this. The server now consumes the first answer as a hearing check. Acknowledgement
  prompts a separate decision. Unclear speech requests a person. A direct warning still wins.
  Previous numeric prompts stay private. The silence reminder no longer asks a yes/no question.
- After playback the worker waits 12 seconds. If speech activity is still present, it grants eight
  more seconds for recognition. Noise alone cannot permanently suppress review. Muting, staff
  takeover, caller answers and duplicate deadlines are checked separately.
- Local contact-edit errors and damaged Hindi denials use whole-utterance rules. An additional
  warning voids the exception. Explicit cancellation refusals withdraw only pending cancellation
  state. A short-vowel Hindi chest warning now interrupts an offer even without the model.
- Network timeouts temporarily pause the affected provider key across workers for 30 seconds when
  the shared counter is available. Existing 402-only key rotation, local fallback and privacy guards
  remain. The deadline, credit and rate-limit tests use injected faults.
- The ESC-50 pass used 124 public sound clips twice. Of 40 cough clips, 35 received a cough label
  and 16 triggered check-in in wideband audio. Narrowband results were 34 and 15 on this run.
  An unanswered sound check in a LiveKit test reached ordinary staff review. A gain drop of 20 dB
  triggered a check. Constant quiet speech and silence did not. None establishes actual distress.

## Verification and operational limits

The API suite passed 400 tests, voice 80, hospital 36, benchmark ledger 4, routing 116 fixtures.
The hospital queue test previously skipped when fewer than two visits remained. It now creates missing
test appointments in its private schema. A call-history ordering regression found in the first API
run was fixed by timestamping the turn after the call lock and before action events.

The scenario runner passed 161 and left 14 to separate integrations. Eleven have free harness evidence.
The separate SP-02 streaming test generated audio for one fictional booking with Bulbul v3 and received
a matching final keyword from Saaras v3. First audio took 396 ms, all audio 641 ms, and buffered
recognition 629 ms. These measurements are for one phrase in the optional streaming mode.

P-01 initially exceeded five seconds waiting for a simulated carrier clear while the machine was busy.
The worker logged slower-than-realtime voice detection. The isolated rerun passed the same deadline.
Capacity under load remains unproven. A native shutdown panic appeared in the initial gain probe.
That probe now resamples its standalone WAV without starting LiveKit. Its rerun passed without
the panic. The initial Hindi audio probe missed “मेरे सिने में दर्द है”. The corrected nine-prompt
probe and a deterministic test of the original spelling passed.

A separate LiveKit test mixed one synthetic Hindi warning about a family member with an English
L2-ARCTIC reader at +5 dB. The same audio reached the urgent desk and produced reply audio twice.
The first call reserved three seconds. The second ran after filling the isolated counter. Worker logs
showed exactly one cloud success across both calls.

Two Chrome processes exchanged audio on one machine. A second desk picked up a failed connection.
Separate fault injection retained a waiting urgent request across API restart, database unavailability
and LiveKit restart. It did not exercise an ongoing human conversation during those outages.
The combined scenario evidence covers **173 of 175** across runs. P-02 requires an authorized real
telephone line. X-01 requires independent devices. Before any patient pilot, use consenting bilingual
speakers, a staffed backup desk, independent reviewers, fictional records, and hospital-approved
wording and response times. Test both directions by repeating fresh words on different devices.
Disconnect the first responder and verify a second desk receives the same request. Do not use a
real emergency number, patient recording or live medical emergency in testing.

## Reproduce and inspect

Start at the repository root with the existing [offline environment](OFFLINE_CHECKS.md), local
speech weights including IndicConformer, and the [Hindi and mixed fixtures](SPEECH_EVALUATION.md).
Use Python 3.12 in the voice environment. Keep the scratch directory private and out of version control.

```powershell
$env:SPEECH_MODELS = (Resolve-Path .runtime/speech-models).Path
$env:LOCAL_HINDI_MODEL = 'indic'
$env:PYTHONPATH = (Resolve-Path services/voice).Path
python tests/prepare_indian_english.py
python tests/prepare_sound_checks.py
python tests/check_indian_speech.py
python tests/check_masked_speech.py
python tests/check_overlap_room.py
python tests/check_running_release.py
```

The public-only comparison uses `--mode scores` for existing cloud scores or `--mode confirmed-free-only`
for one approved live pass. The masked and overlap scripts use `--confirmed-free-only` for live runs.
They require an explicitly supplied VOCURA_FREE_STT_KEY from a confirmed free-only organization.
Check the account first. The application cannot verify the origin of credits. Keep all keys outside
Git. Each probe has a separate reservation inside the ignored .runtime/voices folder.
Do not reset ledgers to bypass a limit. The comparison used 621 rounded seconds and the synthetic
probe 72. One initial four-second reservation received HTTP 403 because a variable reference was
passed literally. It was retained before using the resolved Compose value. The room test had its
own 15-second cap. Actual billing and remaining balance were not measured.

The masked probe saves research transcripts and hashes in an exclusive local JSONL file. Pipe it
to `python check_masked_calls.py` inside a **disposable standalone** API with trial1 and local Qwen.
The file is masked-local.jsonl offline or masked-v1.jsonl for the matched run. Piper pronunciation
can vary. The overlap test starts and stops a temporary Compose project using the existing local
images, Docker media IP and ports from the offline harness. Run these sequentially.
The release check compares selected API and voice files and non-secret recognition settings with
Compose. It flagged the old local-only worker. Rebuilding and recreating API, voice and web with
no open calls cleared all mismatches. The patient, staff, wall and API health URLs returned HTTP 200.
A passing file check does not prove provider health, correct audio or staff availability.

## Sources and scope

- Zhao et al., [L2-ARCTIC](https://huggingface.co/datasets/chikingsley/l2-arctic-release-v5.0/blob/cc02fd37197966e5de11ad737f7affd577c61992/README.original.md),
  [CC BY-NC 4.0](https://huggingface.co/datasets/chikingsley/l2-arctic-release-v5.0/blob/cc02fd37197966e5de11ad737f7affd577c61992/LICENSE).
  English read speech by ASI, RRBI, SVBI and TNI, four prompts each, consecutive a0001 through a0016.
  Archive digests are pinned in tests/prepare_indian_english.py.
- [FLEURS and CoSHE attribution](SPEECH_EVALUATION.md) and [ESC-50 credits](OFFLINE_CHECKS.md).
  Rain source 1-17367-A-10. Modified audio was resampled, mixed or telephone encoded for research.
  No clips, credentials, raw patient data or per-utterance transcripts are included in Git.
