# Free voice and communication checks

> **Historical record.** Written during development; its numbers, models and branch names belong to that time. For today's results see [EVIDENCE.md](EVIDENCE.md).

18 December 2026 · darshan-archon/Vocura · charan's-branch

Use the synthetic demo and separate test project only. This work exercises voice reception,
communication difficulties and handoff recovery. It cannot identify a medical emergency from sound.
The hospital must review the wording, escalation policy, privacy, staffing, timing and failure modes
before any use with patients. No real phone line, external messaging service or clinical assessment
was involved in the local run.

## Follow-up on cough alerts

The [speech evaluation](SPEECH_EVALUATION.md) covers the follow-up fix. Cough-only captions during an active check do not answer it. An isolated cough transcript outside a check routes to staff review. An additional warning still takes precedence. The initial false alert is retained below as historical evidence.

## What the audio check does

Enable `VOCURA_AUDIO_CHECKS=1` only for the demo after preparing the model. The default is off.
An enabled worker announces the check in the opening greeting. The feature runs locally and is
independent of the configured transcription service. If the model is missing or fails its checksum,
the worker logs a warning and keeps normal speech and manual help available.

1. Listen only to the room's designated caller microphone while the automated receptionist is listening.
   Suppress monitoring during handoff, takeover, mute and assistant playback. A new track replaces the
   old reader. The reader uses a bounded queue and runs inference outside the audio loop.
2. [YAMNet](https://ai.google.dev/edge/mediapipe/solutions/audio/audio_classifier) processes a rolling
   15,600-sample window at 16 kHz every 480 ms. The worker looks for repeated, sufficiently strong
   cough, gasp, wheeze, pant, cry, scream or moan labels. Detections must be at least 1.6 seconds apart
   and within 14 seconds. A second rule looks for a 14 dB reduction relative to the median of at least
   eight recent speech windows, with five faint speech windows in 14 seconds.
3. A single event, consistently soft voice or silence alone cannot trigger this rule. Music, laughter,
   infant crying, sneezing and snoring suppress a window when their scores exceed the configured threshold.
   Overlap means a sustained noise can count twice. The model cannot distinguish a bystander from a caller.
   The threshold values in `services/voice/acoustics.py` are heuristics. Pitch, accent, impairment, emotion,
   slurring and a person's willingness to acknowledge distress are not inferred.
4. A service-authenticated request to `POST /internal/calls/{call}/audio-check` proposes a cue.
   The API checks call age, admission, staff ownership and duplicate prompts. It issues a per-call
   check id. The worker asks in English or Hindi whether the caller can respond. After playback it waits
   12 seconds, then checks again. The API accepts only the latest matching check within 12 to 45 seconds.
   A voice response, a typed turn, human takeover or call closure can suppress the follow-up.
5. If the check remains unanswered, create **Audio check unanswered** in the staff review queue,
   pause the automated workflow and clear pending offers. Explicit distress still has priority and
   upgrades the handoff to urgent. Sound detection alone never pages staff as an emergency.
   The audio-check request carries only a cue category and the check identifier. The monitor stores
   no waveform, embedding or classifier score. Normal call transcripts and audit retention still apply.

A network failure, an unavailable worker, a disconnected caller or a transcription error can still
prevent or change a handoff. This feature requires a working staff desk. The general inactivity
prompt and explicit urgent and staff controls remain available independently.

## Reproduce the free checks

Use Docker Desktop, Python 3.12 or newer, Chrome, Node, Git and an existing local Ollama
`qwen3.5:4b` model. Set a reachable `VOCURA_MEDIA_IP` in the ignored root `.env` as described
in the [README](../README.md). Use a trusted network. The test overlay selects local speech
and disposable records. It passes no Sarvam, Twilio or outbound mail credentials.
The voice image pins Python 3.12 for the existing telephone codec.

Run from the repository root in PowerShell.

```powershell
npm.cmd --prefix tests/browser ci
python services/voice/prepare_models.py --output .runtime/speech-models --with-events --with-indic
$env:LOCAL_HINDI_MODEL = "indic"
python tests/free_checks.py
```

The model download is explicit. The model files stay out of Git. The Hindi Piper voice
uses a [noncommercial share-alike dataset](https://creativecommons.org/licenses/by-nc-sa/4.0/).
Review the downloaded voice model cards before further use.

For the [recorded results](evaluation/offline-2026-12-18.json), the first pass and the targeted reruns are listed separately. Use the [scenario matrix](EVALUATION.md#offline-verification) for the combined results.

The runner starts Compose project `vocura-free18`, with a temporary PostgreSQL database,
loopback ports 15173 and 17880, TCP 17881 and UDP 17882 on the media interface. It refuses
to replace an existing test project. It runs browser-only checks before attaching the speech
worker and cleans up its containers in a finally block. Check the exit status and
`.runtime/free-checks.json`. A selected subset writes `.runtime/free-checks-partial.json`.
Use `python tests/free_checks.py --case V-02` for the Hindi return alone or repeat
`--case` to select multiple checks. `--case paired-media` is a local proxy for X-01.
It does not count as a two-device result.

For the regular local demo set `STT_PROVIDER=local`, `SPEECH_MODELS_DIR=./.runtime/speech-models`
and `VOCURA_AUDIO_CHECKS=1` in the ignored `.env`. Recreate the voice worker after
updating the API. Set `VOCURA_AUDIO_CHECKS=0` and recreate the worker to disable the check.
Set `LOCAL_HINDI_MODEL=indic` in the ignored file after preparing the optional weights. The default `small` keeps the existing Whisper-only configuration usable.

## Controlled speech levels

The `level-check` case replays the synthetic `tests/browser/ask.wav` with two eight-second
halves through the pinned classifier and policy. On 18 December, the sustained 20 dB drop
triggered one fading-speech cue in each encoding. Steady speech, the same voice consistently
20 dB quieter, silence after speech and a one-second dip triggered none. This isolates gain.
Microphone processing, changing distance or a new speaker can produce similar changes.
The test cannot determine why a voice got quieter.

## Sound replay

These commands are optional. They download an ESC-50 research subset, test two encodings locally
and send one test WAV through the isolated LiveKit room. Do not pass patient recordings.

```powershell
python tests/prepare_sound_checks.py
docker compose build voice
docker run --rm --network none -v "${PWD}/.runtime/esc:/esc:ro" -v "${PWD}/.runtime/speech-models:/models:ro" vocura-voice python check_acoustics.py /esc
python tests/free_checks.py --case SP-03 --sound .runtime/esc/2-108017-A-24.wav
```

Source material is [Karol J. Piczak's ESC-50](https://github.com/karolpiczak/ESC-50/tree/33c8ce9eb2cf0b1c2f8bcf322eb349b6be34dbb6).
See the [license and individual clip credits](https://github.com/karolpiczak/ESC-50/blob/33c8ce9eb2cf0b1c2f8bcf322eb349b6be34dbb6/LICENSE).
The preparation script reads the pinned index and takes all 40 coughing clips and the first 12 clips
in index order in each of seven comparison categories. Recordings are five seconds long. No clips are
committed. The telephone variant uses 8 kHz mu-law encoding, decoding and resampling. It excludes
real network conditions. Both runs use the same clips. A label counts once per clip if any window
crosses its threshold. A check-in counts once if the repetition rule fires.

| ESC-50 category | Clips | Cough label, 16 kHz | Check-in, 16 kHz | Cough label, telephone | Check-in, telephone |
|---|---:|---:|---:|---:|---:|
| Coughing | 40 | 35 | 16 | 35 | 17 |
| Breathing | 12 | 4 | 2 | 1 | 2 |
| Crying baby | 12 | 1 | 1 | 1 | 1 |
| Sneezing | 12 | 5 | 0 | 4 | 0 |
| Laughing | 12 | 4 | 0 | 4 | 0 |
| Keyboard, knocks and rain | 36 | 0 | 0 | 0 | 0 |

These are sound labels on a small convenience sample. None of the clips establish whether someone
needed help. In an initial room replay, Whisper emitted “Cough Cough” for a sound clip and the
existing text screen requested urgent help before the check-in expired. In another replay, a
repeated sound prompted a spoken check-in and an unanswered request reached staff for review.
The first replay demonstrates a possible false urgent alert. Suppressing an explicit transcript
based solely on the sound classifier would risk hiding real distress.

## What remains open

- **SP-02** requires an actual Bulbul-to-Saaras loop. The offline provider, initialization and
  credential-failover tests cover different paths. No paid request was made.
- **P-02** needs a real number, an authorized public webhook and a handset. The local signed gateway
  exercises hold, callback, priority, interruption, codec, disconnect and repeat-webhook behavior.
- **X-01** needs two physical devices. Verify actual participants, speakers, microphone permission,
  echo, headsets, poor network, reconnect and the outcome with staff watching the dashboard.
- Validate the check-in with representative consenting speakers, assistive devices, background media,
  whispered speech, overlapping talk and differing microphone gain. Measure unwanted interruptions,
  response time, missed requests, staffing capacity and follow-up of abandoned calls. Obtain clinical,
  accessibility, privacy and operational review. [WHO guidance on AI in health](https://www.who.int/publications/i/item/9789240029200)
  provides background for the human oversight and validation work.
