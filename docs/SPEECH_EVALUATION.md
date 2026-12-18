# Hindi, Hinglish and alert routing

These checks use synthetic hospital records, public research audio and local inference. The
work starts from darshan-archon/Vocura commit `3afed43`. [Recorded counts and limitations](evaluation/speech-2026-12-18.json)
are separate from the 175 challenge scenarios. No new handset, provider or two-device pass is implied.

## Why the cough triggered an emergency

The worker could transcribe a cough as words while the sound monitor was asking for a response.
The model uses the same `staff` result for clinical questions, ambiguous symptoms and emergencies.
That result requested an urgent page. Counting a caption as a spoken answer could also defeat the
unanswered check.

- During an active audio check, a caption consisting entirely of cough labels cannot count as
  a reply or reset the timeout. Any other words still reach the API. A typed turn, human takeover,
  mute or call closure still follows the [check-in protocol](OFFLINE_CHECKS.md).
- Outside that check, an isolated cough label or a tightly scoped cough report reaches staff
  for ordinary clinical review. The API also distinguishes a request to edit the emergency
  contact and several explicit single-cue denials from an urgent request. Where the previous
  protocol required contextual screening of an English denial, that screen is retained.
- The exceptions match the whole utterance. They cannot silence another phrase, turn a booking
  into a confirmation, or reduce an existing urgent handoff. A later warning during a waiting
  handoff can still raise its priority. Unrecognized clinical language can still trigger an
  urgent model result. No probability threshold blocks a caller asking for help.
- The mixed-script rules cover examples such as `chest में दर्द`, `saans lene mein dikkat`
  and `सांस लेने में problem`. The safety check runs before a booking or staff selection.
  Administrative grammar is anchored to a complete utterance. A mixed request can start a
  cancellation or reschedule flow. The existing identity and confirmation gates remain in place.

The distinction is operational and requires local clinical review. The [NHS guidance on breathlessness](https://www.nhs.uk/symptoms/shortness-of-breath/)
illustrates why a choking or gasping report must stay eligible for urgent help. This is a
reception prototype. No sample here establishes a diagnosis, clinical accuracy or safe deployment.

## Sources and permissions

- [Google FLEURS](https://huggingface.co/datasets/google/fleurs), Hindi `hi_in` test partition,
  Conneau et al., [FLEURS paper](https://arxiv.org/abs/2205.12446), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
  This is read speech, with multiple recordings of some reference sentences.
- [CoSHE-Eval by Soket Labs](https://huggingface.co/datasets/soketlabs/CoSHE-Eval), using the
  [Trelis CoSHE-500 subset](https://huggingface.co/datasets/Trelis/CoSHE-500), [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/).
  These are conversational clips with Hindi in Devanagari and English in Latin script.
  Keep use of these recordings restricted to noncommercial evaluation.
- The Hindi decoder uses [AI4Bharat IndicConformer](https://huggingface.co/ai4bharat/indicconformer_stt_hi_hybrid_ctc_rnnt_large)
  via the [Hindi int8 ONNX conversion](https://huggingface.co/daxpatel235/sherpa-onnx-indicconformer-hi-ctc-int8)
  and sherpa-onnx. The 137,507,239-byte ONNX file, token list and MIT license have pinned hashes.
  The existing Hindi Piper voice has a separate
  noncommercial restriction. Check licenses before any deployment.

The preparation script verifies both source files by SHA-256. It selects 32 distinct reference
texts per source in a fixed shuffle (seed 861), requiring at least three Latin and three Devanagari
runs in each conversational reference. The first eight clips per set are for development and
the other 24 for comparison. These are 64 recordings, with no guarantee of 64 distinct speakers.
Local processing extracts paired audio and references, converts to mono 16 kHz PCM, and optionally
simulates 8 kHz mu-law telephony for the sound checks. No training, voice cloning, external ASR or
patient data. The audio, reference text, weights and local scratch files stay under ignored
`.runtime/`. The score logs contain sample IDs and aggregate counts only.

## Measurements

The speech test calls the same local decoder as the worker, directly on complete clips. It excludes
LiveKit turn segmentation, call prompts, TTS, network and speaker playback. The recognizer uses
the Hindi language setting for both sets. English calls keep their previous decoder. A routing
fixture tests a separate layer and cannot establish what the recognizer heard.

Word error rate is total word edit distance divided by total reference words. Normalize to NFC,
case-fold, replace punctuation with spaces and retain letters, combining marks and numbers.
The metric penalizes a correct word spelled in the other script. Latin overlap is a count of
Latin reference words found in the same clip with multiplicity capped at the reference count.
It does not measure word order or translation. Timings are CPU observations under variable local
load, including concurrent tests. They are unsuitable for a speed claim or a live-call SLA.

## Alert replay

Two versions of the API were run against separate disposable database schemas with the local
Qwen model available. For `services/api/check_speech_safety.py`, label each fixed phrase as
either a staff review or an emergency. The assertion checks the real handoff record, triage
timestamp and staff-facing urgency. An absent handoff or unavailable screening service fails.

| Targeted fixture | Previous commit | Updated |
|---|---:|---:|
| Ordinary review cases incorrectly paged as urgent | 9 of 9 | 0 of 9 |
| Warning cases missing urgent priority | 2 of 14 | 0 of 14 |

This intentionally difficult set reproduces known bugs. Its case mix does not estimate
incidence, precision or sensitivity in a hospital. The updated rules allow these examples
to bypass the model. The general semantic safety screen remains in place.

The specific public cough clip `1-53663-A-24` from [ESC-50](OFFLINE_CHECKS.md#sound-replay)
and the control `2-108017-A-24` both elicited a spoken check, then a staff handoff for
an unanswered check with no urgent priority. These are full LiveKit replays with a synthetic
caller. A cough-only transcription can vary or be absent on a replay. A separate worker
test injects the exact cough caption while a check is active.

## Speech results

The table shows **word error rates** on the comparison sets of 24 clips per language.
Parentheses give word edits and reference words. Lower is better.

| Recognizer | Hindi | Hinglish |
|---|---:|---:|
| Whisper Small at 3afed43 | 53.1% (276/520) | 84.8% (1645/1939) |
| Updated Whisper Small | 53.1% (276/520) | 85.0% (1649/1939) |
| Whisper large-v3-turbo experiment | 36.1% (188/520) | 61.3% (1189/1939) |
| IndicConformer, selected for this demo | 10.2% (53/520) | 66.9% (1298/1939) |
| IndicConformer after 8 kHz mu-law simulation | 11.0% (57/520) | 62.6% (1214/1939) |

The chosen model was strongest on Hindi. The experimental Turbo recognizer had the lowest
mixed-language error rate on the original recordings but made more than three times as
many word errors on Hindi. It also required a larger download. It was evaluated with
the [pinned CTranslate2 conversion](https://huggingface.co/mobiuslabsgmbh/faster-whisper-large-v3-turbo/tree/0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf),
CPU int8, the same Hindi context as the updated small model, beam size one and temperature
zero. It is excluded from the deployed runtime. The telephone comparison changes only
the input codec. The slightly lower mixed error rate for that variant cannot establish
that a telephone connection improves recognition.

**Mixed speech is still a significant limitation.** IndicConformer outputs Devanagari and
preserved none of the 759 Latin reference tokens in Latin script. The updated small model
matched 18, and Turbo matched 279. English loanwords may still be usable phonetically.
The API accepts mixed-script, Romanized and Devanagari appointment requests, recognizes
common distress phrases, and never treats a loose spelling match as confirmation or a code.

The direct speech checks used only synthetic Hindi prompts with the local Piper voice.
The first pass misheard a request for a nurse as `मुझे नस से बात करनी है`. A narrow rule
now recognizes the full request for a person. The same word inside a symptom report is
excluded. All nine prompts passed on rerun through ASR, the internal turn API and the
staff queue or verification flow. The separate Chrome Hindi return used typed verification
digits between a spoken request and a spoken confirmation. The mixed emergency call
and English and Hindi room round trips passed. The running demo received a synthetic
Hindi call in Chrome with live playback, the audio disclosure and a successful hangup.

One earlier full API run under concurrent speech load saw a 409 while ending an item
on the waiting list. The affected test runs alongside the automatic waiting-list matcher.
No definite cause was established. Full reruns passed without changing that test.

The sound monitor produced zero check-ins across all 64 clips in each encoding. These clips
do not have clinical labels. The two versions of each clip are correlated. This says nothing
about how many genuine emergencies would be missed.

## Reproduce

Use the [offline prerequisites](OFFLINE_CHECKS.md). From the project root in PowerShell, run the following.
Only the setup steps require network downloads.

```powershell
python -m venv .runtime/asr-eval
.runtime/asr-eval/Scripts/python.exe -m pip install --only-binary=:all: pyarrow==26.0.1
.runtime/asr-eval/Scripts/python.exe tests/prepare_speech_checks.py
python services/voice/prepare_models.py --output .runtime/speech-models --with-events --with-indic
python tests/prepare_sound_checks.py
docker compose build api voice web
$opts = @('run','--rm','--network','none','-e','PYTHONPATH=/app','-e','SPEECH_MODELS=/models','-e','OMP_NUM_THREADS=2','-v',"${PWD}/.runtime/speech-models:/models:ro",'-v',"${PWD}/.runtime/voices/sample:/sample:ro",'-v',"${PWD}/tests:/bench:ro")
docker @opts vocura-voice python -u /bench/score_speech_sounds.py
docker @opts -e LOCAL_HINDI_MODEL=small vocura-voice python -u /bench/score_speech.py
docker @opts -e LOCAL_HINDI_MODEL=indic vocura-voice python -u /bench/score_speech.py
$env:LOCAL_HINDI_MODEL = "indic"
python tests/free_checks.py --case speech-safety --case spoken-hindi --case SP-03 --case SP-01 --case V-02 --case V-03 --sound .runtime/esc/1-53663-A-24.wav
python tests/free_checks.py --case level-check --sound .runtime/esc/2-108017-A-24.wav
```

Use `--set hi` or `--set mix` with the scorer for one source and `--split dev` for the short run.
For the older comparison, use a voice image built from the baseline with the same current
`/bench` scripts and sample directory. No checkout of another branch is necessary.
The CLI exits with an error if a required integration assertion fails. The human speech scorer
reports errors as measurements. It does not define a pass threshold.

With the test web, hospital and API images already built, add `--reuse-images` to
`tests/free_checks.py` to avoid online image lookups. This uses the local `vocura-voice` image.
Python sources are mounted read-only by the test overlay. Rebuild after dependencies, test
image contents or frontend assets change. Use a normal build for a fresh installation.

## Local demo setup

For local development, use `STT_PROVIDER=local`, `LOCAL_HINDI_MODEL=indic` and
`VOCURA_AUDIO_CHECKS=1` in the ignored .env after downloading the models. Run
`docker compose up -d --build api voice web` with no active calls. The small Whisper
installation remains the default for compatibility and can be selected explicitly with
`LOCAL_HINDI_MODEL=small`. On bare Python also install `services/voice/requirements-indic.txt`
for the optional Hindi engine. A missing required file fails the explicit Indic configuration.
The worker never switches to a paid provider. The model follows the call's language setting.
Hindi mode supports English loanwords. It does not automatically switch the entire call language.

## Remaining risks

Misheard denials, background speakers, code switching, missed responses and speech loss may
still create false alarms or missed warnings. Real-world evaluation needs consenting speakers
across dialects, ages and speaking styles, tested with telephone compression, noise and assistive
devices. Validate actual call handling with hospital staff, including who responds, escalation
timeouts, how the caller is notified and what happens if communication is lost. Have bilingual
clinical reviewers check both the ambiguous and urgent examples before any patient use.
