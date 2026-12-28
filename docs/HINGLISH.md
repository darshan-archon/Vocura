# Hinglish recognition and local recovery

> **Historical record.** Written during development; its numbers, models and branch names belong to that time. For today's results see [EVIDENCE.md](EVIDENCE.md).

18 December 2026 · `darshan-archon/Vocura` · base `5986a0d`

See the [short-turn and noisy speech follow-up](SPEECH_LATENCY.md) for the latest measurements and limitations.

## Synthetic demo setup

Use [the prepared local models](OFFLINE_CHECKS.md), including IndicConformer. In the
ignored local environment, set the following options and supply a dedicated
`VOCURA_FREE_STT_KEY` for an organization with confirmed free-only credits.
A second explicitly approved `VOCURA_FREE_STT_KEY_2` is optional. Do not commit keys.

```dotenv
STT_PROVIDER=hybrid
LOCAL_HINDI_MODEL=indic
VOCURA_HYBRID_AUTO_EN=1
VOCURA_FREE_STT_SECONDS=600
```

The ceiling is an example for a short demonstration. It is cumulative across the
workers using the same Compose speech-budget volume. Keep the volume intact. Apply
the configuration by rebuilding the voice service between calls. Set the ceiling to
zero for local fallback or choose `STT_PROVIDER=local` to disable hybrid recognition.
The separate streaming `STT_PROVIDER=sarvam` mode does not use this ceiling.

- Hindi calls use [Saaras v4 REST](https://docs.sarvam.ai/api-reference/speech-to-text/transcribe)
  in `codemix` mode with `hi-IN`. An English browser can also be used to speak Hinglish.
  The explicit auto option sends eligible English-interface turns with `language_code=unknown`.
  It is off by default. When enabled, two distinct Hindi-script words in a cloud
  response hint Hindi code mixing on the very next utterance if it lasts at least
  eight seconds and arrives within 45 seconds. Short replies keep automatic detection.
  Recognition can switch scripts without changing the selected reply language. Piper handles playback locally.
- Hybrid uses the complete finished utterance. Enabling it sends eligible audio,
  including pure English or pure Hindi, to Sarvam. The worker inhibits new uploads
  while it knows a digit response is expected, transfer polling is unconfirmed or a
  human has control. This guard cannot retract a request already sent or recognize
  unsolicited credentials before transcription. Before each hybrid upload the worker
  checks server-side privacy state, including typed prompts. Use synthetic callers only.
- A shared SQLite transaction reserves seconds rounded up per attempt before sending.
  Missing keys, unavailable storage, an exhausted budget or a turn of 30 seconds or
  longer use the local decoder. Both keys share two seconds for turns under eight seconds and four seconds otherwise. Only an
  explicit 402 permits trying the other key. Timeouts can still consume credits.
  Local fallback decodes the original audio and delivers one final transcript.
- Workers sharing the ledger pause a key after 429 or 5xx for 30 seconds and after
  401, 403 or 402 for five minutes. A 402 permits skipping to the backup during
  that window. Other failures do not trigger a second upload. A transport or
  provider error keeps the affected call local. Empty or malformed text such as
  punctuation alone cannot block same-turn recovery. The ledger contains durations,
  hashed key tags and cooldown state, without audio or transcripts.
- In English-interface hybrid fallback, when IndicConformer is installed and the
  worker permits ordinary recognition, the existing Whisper model checks the
  spoken language. A Hindi detection selects IndicConformer for that utterance.
  Other detections keep the configured English decoder. No extra model is loaded.
  The probe adds CPU work. It is bypassed for known verification responses.

## Matched human speech

The [aggregate results](evaluation/hinglish-noisy-2026-12-18.json) cover the same 32 noncommercial CoSHE public recordings were used for all three conditions.
See [source permissions and split](SPEECH_EVALUATION.md#sources-and-permissions).
The pinned manifest was verified before processing. Each clip received seeded
white noise at a target 10 dB SNR and an 8 kHz mu-law round trip. The same 16 kHz
PCM went to each recognizer. Eight development clips precede 24 held-out clips.
The [earlier clean results](SPEECH_EVALUATION.md#sarvam-comparison-and-hybrid-recognition)
use the same split but a different audio condition.

| Recognizer | Dev edits / 603 | Held-out edits / 1,939 | Held-out WER | Latin word matches / 759 | Median s on held-out clips |
| --- | ---: | ---: | ---: | ---: | ---: |
| Saaras v4 fixed Hindi | 172 | 345 | 17.8% | 645 | 1.367 |
| Saaras v4 automatic language | 200 | 423 | 21.8% | 647 | 1.203 |
| Local IndicConformer | 456 | 1,424 | 73.4% | 0 | 3.656 |

All 64 provider requests returned nonempty results. The slowest fixed and automatic
requests took 3.094 s and 2.765 s respectively. Local time measures warmed decoding,
cloud time includes network access and the host also ran other work. These are
whole clips, not end-to-end response times. The English word count uses token overlap,
not alignment. Script differences count as errors. The sample cannot establish
emergency sensitivity, speaker diversity, handset quality or performance under load.

## Hospital language and handoff

- The real worker factory and LiveKit recognition interface ran 12 synthetic Hindi
  and code-switch prompts, each clean and degraded, under both call settings.
  Both settings returned the same transcript for each condition. Eight English
  phrases from a single US Piper voice also ran twice, with zero word edits on
  49 reference words in each condition. The tests do not represent Indian English.
- Replaying the 48 mixed outputs through FastAPI, PostgreSQL and the local decision
  workflow initially yielded 44 expected routes. Four versions of the same negated
  breathing phrase triggered urgent alerts. A bounded whole-turn denial now asks
  staff for ordinary review. Any additional warning remains eligible for urgency.
  A digit 1 in a specific booking request can start an offer only.
- After correction all 48 replays passed with 16 urgent, 8 ordinary clinical reviews,
  8 staff requests including contact edits, 4 offers, 8 verification starts and
  4 negative requests. No booking was written. This is 12 distinct prompts with
  repeated conditions. The replay uses stored synthetic phrases and no patient data.
- In an isolated LiveKit stack, a synthetic chest-pain phrase produced a spoken
  response and an urgent queue entry on both English and Hindi calls. Worker logs
  verified one automatic and one fixed Hindi cloud recognition. Forcing the test
  counter to its ceiling then produced another successful Hindi call locally.
  With cloud credentials disabled, the final bilingual fallback also passed
  two separate LiveKit urgent calls, one from each interface, with zero cloud successes.
- A separate synthetic fallback run found 37/48 expected outcomes before adjustments
  to the API. Three degraded reschedule requests prompted new offers and one got a
  generic reply. Two contact edits were marked urgent and five denials missed staff
  review. The first correction missed Hindi “कर दो” because digit normalization
  changed the last word to 2. The clarification check now reads the original phrase.
  On the same saved synthetic outputs, 44/48 now match the intended route and the
  four garbled reschedule requests ask for clarification. All 16 urgent cases escalated.
  No booking was written. The four clarifications do not count as completed verification.
- The fallback probe identified Hindi in 21 of 24 Hindi/mixed inputs and English in
  16 of 16 English inputs in an exploratory language check. Local synthetic English
  word errors were 0/49 clean and 1/49 noisy in the final run. Separate Piper runs
  can generate different pronunciations. These are development probes with rules
  tuned against observed outputs. Only the human speech table uses matched audio
  across providers. Test independent speakers before making deployment decisions.

## Cost and reproduction

The two noisy provider passes reserved 816 seconds each, the synthetic recognition
pass 154 seconds and the live room probe 6 seconds. At the
[listed REST rate](https://docs.sarvam.ai/api/getting-started/pricing) of ₹0.49/min,
1,792 rounded seconds correspond to about ₹14.63 before tax. The account was confirmed
free-only by its owner. Actual debits and remaining balance were not independently
verified. Sarvam [pools organization credits](https://docs.sarvam.ai/api/platform/billing).
This application cannot identify purchased funds or constrain other consumers.
Disable uploads before changing the billing arrangement.

In the voice test environment with the public fixtures prepared, the following
commands use no provider credits. The first two require existing ignored ledgers.
The last command runs inside the disposable standalone API container with its
synthetic trial login and local Qwen available.

```powershell
python tests/compare_sarvam.py --scores-only --noisy-mix
python tests/compare_sarvam.py --scores-only --noisy-mix --auto-mix
python tests/check_hybrid_phrases.py --fallback
python check_hybrid_routes.py
```

For a new approved provider run replace `--scores-only` with `--confirmed-free-only`.
The public benchmark claims a separate ledger entry before each request and refuses
ambiguous repeat charges. The synthetic phrase probe has its own explicit
`--confirmed-free-only` flag, prints synthetic outputs and requires a dedicated
persistent test counter of at most 240 seconds. It does not deduplicate reruns.
Do not run it against the demo budget.

## Regression evidence and limitations

The final local checks passed 391 API tests against disposable PostgreSQL, 79 voice
tests, four benchmark tests and 116 routing fixtures. The 175-row runner passed 161
and left 14 to separate integrations. Counts overlap. Rate limiting, invalid payloads,
provider credit exhaustion, timeouts and concurrent budget use were simulated in tests.
The live test exhausted only the local cap. No real handset, two-device hearing test,
streaming Sarvam loop, live account exhaustion or clinical validation was performed.
Test consented Indian English and code switching, overlapping speakers, noise,
transcript omissions and requests that combine an emergency and a denial before use.
Review the [dataset restrictions](SPEECH_EVALUATION.md#sources-and-permissions) and
the [operational boundaries](RECOVERY_PASS.md#operational-boundaries).
