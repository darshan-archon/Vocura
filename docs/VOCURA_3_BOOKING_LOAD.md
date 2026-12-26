# Combined · booking limits, doctor navigation and voice load

Local validation on 27 December 2026. Synthetic hospital records only.

## Booking and conversation

The 21-day limit follows the local schedule generator. It is a product assumption pending hospital approval. The last allowed day is today in India plus 21 calendar days. A date inside the window still requires a live free slot and confirmation. The API asks for a nearer date, releases the old offer and withdraws any pending replacement on a move. The hospital rejects direct booking and rescheduling against future slot IDs outside the window. The availability view hides future inventory without removing it. Existing visits remain in their source tables.

English, Hindi and Romanized offsets include “in two weeks”, “दो हफ्ते बाद” and “14 din baad”. Free-form date parsing remains incomplete. Clipped Hindi appointment words now use the same routine booking grammar. The separate clinical screening path still sees the original words. Tests cover a lost initial vowel with and without a breathing warning.

## Recognition evidence

The [previous replay instructions](VOCURA_3_CHOICE_CALLS.md) run the same 24 CoSHE clips in .runtime/voices/sample using tests/evidence/human_load.py. Word errors on 1,939 normalized reference words were 907 with the previous split, 898 for splits around 4–7 seconds and 879 for splits around 3–6 seconds. The final local recognizer reproduced 879 (45.33%), 204 matched Latin words out of 759 and zero empty outputs. No independent holdout. The optional long local path still requires VOCURA_LONG_MIXED=1. It excludes private verification, secondary passes, cloud recognition and clips up to 11 seconds. It does not measure hosted speech or short-turn accuracy. More splits can cost more inference time.

Whisper can reuse the same PCM array's features for language detection and transcription within a single turn. An array copy or different extraction settings bypass reuse. Mono PCM no longer takes the multi-channel averaging path.

## Concurrent trial

Run from the repository root with current local images and prepared fixtures using `python -B -X utf8 tests/evidence/worker_trial.py load`. The test uses an isolated network, hospital, database, API, LiveKit and local speech worker. Groq and paid speech are disabled. Two waves of three callers each exercise tests/browser/load_book.py. This is a brief repeated concurrency test. It does not establish sustained hospital capacity.

The English and mixed lanes replay ASI and RRBI a0390 from L2-ARCTIC. The Hindi and mixed lanes use a Hindi DataHive greeting from .runtime/voices/datahive/hi_000004.mp3. Other spoken prompts use Piper. The mixed lane switches languages across turns. Identity, doctor selection and confirmation are typed. Tests require phone and name readback, an offer in the visible slots, no booking before confirmation, matching final time and reference, farewell, room disconnect and an unchanged final slip. Latency measures estimated end of input to first received reply audio on spoken turns only. There is no live unscripted caller panel.

Before changes all six assembled journeys completed. An intermediate run under unrelated regression load had a 9.69 s reply and one test process aborted during native shutdown after checking its receipt. The client now releases resources while its event loop still runs. A separate rerun completed five of six. A Hindi request transcribed as “मुझे जनरल मेडिसिन का पॉइंटमेंट चाहिए” was routed to clinical staff. This led to the clipped-word fix. The date test fixture also leaked offers across cases. It now closes each synthetic call.

Final repeat after the clipped-word change completed 6/6 calls. On 22 spoken turns, median latency was 3.84 s, nearest-rank p95 5.35 s and maximum 5.73 s. This includes six short farewells. The four English recording replays across the English and mixed lanes took 4.89, 5.10, 5.73 and 5.11 s compared with 7.22, 6.40, 5.29 and 5.38 s in the initial trial. The samples are small, conditions varied and the overall speedup is unproven. This trial preceded the final inventory view filter. Separate DB-backed regressions cover that filter.

```text
load-en-1 first audio 1 book 3.82
load-en-1 first audio 1 human preference 4.89
load-hi-1 first audio 1 human greeting 3.61
load-mix-1 first audio 1 human greeting 3.54
load-mix-1 first audio 1 book 5.27
load-hi-1 first audio 1 book 5.06
load-en-1 first audio 1 thanks 2.02
load-en-1 PASS booking en 1
load-hi-1 first audio 1 preference 4.84
load-mix-1 first audio 1 human preference 5.1
load-hi-1 first audio 1 thanks 1.33
load-hi-1 PASS booking hi 1
load-mix-1 first audio 1 thanks 1.29
load-mix-1 PASS booking mix 1
load-en-2 first audio 2 book 3.86
load-en-2 first audio 2 human preference 5.73
load-hi-2 first audio 2 human greeting 3.82
load-mix-2 first audio 2 human greeting 3.53
load-en-2 first audio 2 thanks 2.3
load-hi-2 first audio 2 book 5.35
load-en-2 PASS booking en 2
load-mix-2 first audio 2 book 5.03
load-hi-2 first audio 2 preference 4.55
load-mix-2 first audio 2 human preference 5.11
load-hi-2 first audio 2 thanks 1.63
load-hi-2 PASS booking hi 2
load-mix-2 first audio 2 thanks 1.41
load-mix-2 PASS booking mix 2
passed [True, True, True, True, True, True]
```

## Final checks

- Chrome against rebuilt localhost using `node tests/browser/doctor_navigation.mjs` passed 20 selections at widths 1280 and 390 plus the dated Appointments link. On the no-clinic day the initial department now has two doctor buttons instead of zero. The next-day probe saw eight successful doctor-day API responses and two off-duty doctors. No original server crash reproduced.
- `python tests/v3_lab.py dialogue` passed 215 tests per API mode. The repairs group passed 152 per mode. Counts overlap between suites.
- Earlier smoke run passed 52 per mode, 234 voice tests, 82 hospital tests and linked smoke. The first smoke run exposed metadata access while the feature was disabled. That guard now runs first.
- Rebuilt web, API, worker and hospital containers reported healthy. Localhost returned HTTP 200. The runtime reported unified and Groq enabled with openai/gpt-oss-20b. No live Groq request was used for these fixtures.
