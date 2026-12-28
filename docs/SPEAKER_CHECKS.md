# Sarvam authentication and overlapping speech

> **Historical record.** Written during development; its numbers, models and branch names belong to that time. For today's results see [EVIDENCE.md](EVIDENCE.md).

## Claims and handoff

Charan · darshan-archon/Vocura · charan's-branch · starting at a2c0133.
Scope includes services/voice, speech research checks in tests, isolated API replays and evaluation evidence.
No patient audio, changes to account credentials or shared API contract.

## Provider diagnosis and reproduction

The earlier PowerShell study read the raw right side of the dedicated key assignment in the ignored .env. That value was a Compose variable reference. The script sent a placeholder. Compose itself resolved the reference. Using the Compose-resolved **dedicated** credential returned HTTP 200 on the synthetic warning and on mix-464-rain_phone (28 rounded seconds, 27 word edits over 75 reference words with automatic language). This explains the observed failure in that harness. It does not establish why any other account might get a 403.

From the project root, run `./tests/check_sarvam_auth.ps1` for a configuration check. In a prepared voice Python environment add `-ConfirmedFreeOnly` for a single two-second test of the pinned synthetic warning. The script never prints configuration or uses the general key as a fallback. It reserves the attempt exclusively before upload. Never clear an unknown reservation to rerun a failed request. A provider denial still counts against the local allowance. Check access with the account owner. The app cools down a rejected key for five minutes across calls on that worker volume. Only an explicit 402 permits backup use. No keys, audio, response bodies or patient text belong in logs.

This pass used 118 rounded seconds reserved in `.runtime/voices/auth20.sqlite` and two in `sarvam-auth-v1.reserve`. Only the primary designated free key was used. This is an attempt counter, not a billing statement. The earlier pending reservation was preserved.

## What the replays show

* The matched study used 14 Piper prompts from `tests/check_masked_speech.py`, each with a competing reader at a 7 dB target advantage and with recorded rain at 8 dB followed by a telephone codec round trip. The alternate readers are the third of each group of four. See [sources and research restrictions](OVERLAP.md#sources-and-scope). No real medical calls. A new run can produce different speech.
* The 28 new mixtures passed both local and Saaras v4 API replays after fixes. All 14 positive warnings per provider triggered urgent handling by rules. Before correction, Sarvam returned a bleeding/breathing substitution that led to review instead of urgent handling. The local run exposed a garbled refusal to cancel. New rules match complete utterances. Unclear warnings go to urgent verification. No bookings in these replays.
* On the prior saved alternate transcripts, the known false alert is still reproducible. Only a digest and text survive from that specific waveform. In six new paired denial repeats with the competing reader, two lost the negation. One produced “मिल” and one reproduced the exact “मिली” transcript. For the latter input (SHA-256 `7b2c2c291dcbd13b07fcdaffba0867d35cd2ce5a624bb5298a587319b895955c`) both the separated louder track and Sarvam preserved “नहीं”. Both kept the warning on the paired positive control. A transcript saying “मुझे ब्रीदिंग प्रॉब्लम मिली है” alone cannot establish a denial. The desk gets an urgent request for verification. No second opinion can withdraw it.
* With an English warning competing against either a Hindi denial or a Hindi warning at +7, 0 and −7 dB, Sarvam returned only the denial in two of six trials. The offline two-track bilingual pass found an English warning in all six. The secondary workflow only runs on eligible denials. Its two missed-warning inputs and four controls went through the local recognizer with the original provider response replayed, then the real FastAPI endpoint and PostgreSQL. Both warnings upgraded. No controls upgraded. A fresh six-case run using simulated primary captions also passed. One initial full-context secondary decode timed out. The faster secondary decoder completed all six saved cases in 2.56–6.17 seconds per turn in the script rerun. These times exclude the original recognition, handoff delivery and network.
* Four public CoSHE Hinglish recordings mixed with different Indian English readers were decoded by IndicConformer. Word edits against the primary reference changed from 72→72, 21→20, 83→63 and 112→59 (288→214 over 352 words). The reference target was intentionally louder by 5 dB. These numbers measure the louder output, never the better of the two outputs. This tiny study cannot identify a caller by loudness or prove hospital accuracy. Whole-turn separation alone took 14–27 seconds for those long clips under concurrent test work. It is unsuitable as a mandatory pass before handoff.

## Optional worker setup

[SepFormer ONNX export](https://huggingface.co/Mazino0/conv-tasnet-onnx/tree/a0d65e9a93656b90ecc2a042c52f392f8ac539ac) is labeled as a SpeechBrain conversion by its publisher despite its filename. Verify provenance and training-data permissions separately before deployment. The worker never downloads models. The revision and SHA-256 are pinned in `services/voice/speaker_split.py`. Supply the verified int8 file as `sepformer.int8.onnx` in the mounted model directory. Set `VOCURA_OVERLAP_REVIEW=1` only on an isolated local or hybrid worker with `LOCAL_HINDI_MODEL=indic`. Missing or unverified models leave ordinary recognition available. This adds CPU and per-worker memory and retains Whisper in Hindi rooms. Default off. Streaming-only Sarvam does not expose these local frames.

The separator estimates two sources from a mono signal. It cannot tell who is a patient. Single-speaker audio can generate nonsense on either output. The worker retains at most one eligible 0.5–6 second input pending a matching reply for five seconds. The background task can wait up to 25 seconds. Cancellation stops delivery but cannot preempt an already running native inference. Both tracks are decoded locally. Only their bounded text goes to the internal API, never the provider. The API never persists the extra words. All original captions, handoffs and control paths continue independently.

## Verification and reproduction

Use the prepared voice environment with the model and public speech caches from [the previous study](SPEECH_LATENCY.md). Run `python tests/check_separation.py public` to score both outputs with the primary reference. Use `generate` for an offline synthetic run using explicitly simulated initial captions or `saved` for a byte-matched replay on the study machine. Feed the JSON lines to `python check_overlap_review.py` inside a disposable API with the recovery credentials and hospital integration disabled. Never run the experiment against patient calls.

Local data under `.runtime/voices/` is ignored. Keep it off Git and out of production.

| File | Contents |
| --- | --- |
| paired20.jsonl | Synthetic targets plus public background or synthetic second voice. The 46 entries contain base64 mono PCM at 16 kHz, signed 16-bit little endian, plus hashes. First 28 alternate-study mixtures, then six paired repeats and six cross-speaker controls. |
| split20.jsonl, sarvam20.jsonl | Local and cloud research transcripts matched by SHA-256. Filter the local results to overlap and rain_phone. Use only the first 28 cloud rows for check_masked_calls.py. |
| contrast20.jsonl | Two matched clips selected after observing a dropped negation. This is diagnostic evidence and cannot estimate accuracy. |
| saved20.jsonl, gen20.jsonl | Secondary recognizer results. The latter uses simulated primary captions. |
| human20.jsonl | Four matched public mixtures with word edits on both tracks and elapsed separation time. |
| listening/Hinglish/ | Public listening examples, including the 28-second rounded authorization check. |

The room smoke test used isolated Compose with no cloud keys and three warm workers with separation enabled. Three concurrent English rooms returned speech and captions. Both spoken warnings reached urgent state (3.016 s and 3.076 s observed from end of input). The fourth queued priority request also reached urgent state. No bookings. Peak voice container memory reported 5461 MiB. A single wave gives no sustained capacity estimate.

### LiveKit failure and retest

On the isolated stack with the secondary model enabled, send the raw PCM in zero-based entries 22 and 40 of paired20.jsonl through `check_local_room.emit` on separate hi-IN calls after the greeting. Wait for the reply and check the staff queue again after 12 seconds. The first clip is a denial with a reader in the background. The second is a denial with another voice reporting trouble breathing. Neither call uses cloud keys.

The first run produced one false alert and missed the second speaker on the other call. A corrupted pronoun triggered fallback screening, so the first implementation rejected the second check. The revised API accepts a recent matching negative in either clinical or unavailable-screening review. After restarting the isolated API, the second speaker triggered urgent verification and a single audio.overlap_warning event. The denial-only call still went urgent because the original transcript lost the negative. The desk now sees uncertainty. This remains a false alert. Across all eight room sessions including the smoke test and initial failures there were zero bookings.

The cross-speaker check does not cover every call. It can miss a warning when an ordinary request masks the other person, an English denial never enters review, the room closes, a staff member claims it, or the request expires. Separation may invent words. No real patients, genuine distress, physical microphones, carrier connections or hospital staff were tested. Validate those separately with approved consent, staffing and escalation procedures before deployment.

## Suite evidence

The final code passed 449 API tests against a disposable PostgreSQL instance and 96 voice tests. The routing fixture run passed 116 cases. The scenario index recorded 161 passes and 14 unrun before the last LiveKit-specific routing adjustment. Counts overlap. The final API run included the fallback-screening regression. The masked replays and saved secondary checks were also rerun on the final API. The known historical denial failure and the LiveKit false alarm remain separate from those counts.
