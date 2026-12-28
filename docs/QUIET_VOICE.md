# Quiet voice conversations

> **Historical record.** Written during development; its numbers, models and branch names belong to that time. For today's results see [EVIDENCE.md](EVIDENCE.md).

## Claim and handoff

Charan · darshan-archon/Vocura · charan's-branch · base 35087fa. Changes cover recognition, interruption and voice delivery in services/voice, conversation state, redaction and hospital synchronization in services/api, the patient language display, replay scripts and evaluation. Only synthetic patient records and public research audio were used. No provider uploads, paid calls or patient communications.

## How it behaves

* The local and hybrid worker keeps both configured decoders available. That costs more memory for a Hindi room that previously released Whisper. “Can we speak in Hindi please?”, “Hindi mein bolo” and “इंग्लिश में बात करो” are examples of complete requests. A bare language name, incidental English word or doctor preference is insufficient. The server checks warnings first. It changes the call language under the call lock and reconstructs a question from the current step. Verification digits, a doctor menu and a pending offer can survive a switch. Normal expiry still applies. The patient display follows the transfer poll. Recognition, playback and the assistant's spoken notices follow the server response. A replacement worker can recover the language from the poll. A switch does not grant upload permission.
* This is explicit switching for workers that advertise support. The separate streaming Sarvam-only adapter, typed commands and automatic detection of arbitrary mid-sentence changes were outside this pass. Starting in English and asking for Hindi in English is easier to recognize than asking in an unfamiliar language during local verification. Unhandled steps may get a generic help question. The previous private answer is never used as a switch prompt.
* During number, birth date or code collection, “Give me a second” can get a short acknowledgement. Pausing does not consume a failed attempt or extend expiry. The transcript masks the next response. Short requests for repetition use the existing context. Contact checks during an offer restate the selected time with a fresh request for confirmation.
* If the patient starts talking while a digit prompt or unconfirmed offer is still arriving, the worker skips that stale prompt. A reply to an interrupted or in-flight question cannot confirm a booking by an early yes. Urgent guidance, uncertain outcomes and receipts remain eligible for playback. Human takeover still suppresses the assistant. A false voice start can suppress a question until a repeat or check-in.
* A test logged a background PostgreSQL deadlock despite green assertions. A full catalogue refresh writes clinics and then slots. The waiting-list pass updates slots before checking a clinic foreign key, potentially after a remote move. A full refresh now takes the waiting-list advisory lock before writing the catalogue. Incremental polling stays separate. The new test checks exclusion from an independent connection. A slow full refresh can delay a move. This does not prove atomicity across the two databases.

## Human speech and speed

Offline Whisper Small int8, two decoder threads, one warm-up, alternating order on each pair, the same mono 16 kHz audio and the same word scorer. L2-ARCTIC v5 readers ASI, RRBI, SVBI and TNI have Hindi as a first language. Use the verified noncommercial research archives under .runtime/voices. These are read sentences, with no added interference. We simulated the private decoder settings. These recordings are not patient verification utterances.

| Sentences | Eligible | Full median | New median | Edits before and after | Different transcript strings |
| --- | --- | --- | --- | --- | --- |
| 1–16 | 9/16 | 2.652 s | 1.557 s | 13 and 13 / 155 words | 2 |
| 33–48 | 5/16 | 2.745 s | 2.413 s | 6 and 6 / 155 words | 1 |

[Paired times](evaluation/quiet-english.csv) give a pooled median of 2.652 to 2.300 s. Local tests shared the machine during parts of this run. Results measure decoding only. No guarantee about tails, phone lines, other accents or equal safety follows from equal aggregate edits. The 14-second path removes only trailing padding for known private English turns of 1–8 seconds with at least 28 dB frame-power contrast. The public 10-second path, language probe policy, beam width, word alignment and full-window fallback are preserved. High contrast does not prove clean speech.

A separate exploratory replay of 16 quiet synthetic Piper clips with added silence produced identical text and 2.38 versus 0.935 s median with 30 versus 14 seconds of context. The phrases included grouped digits, dates, names, confirmation, refusal and a breathing warning. Turning off word alignment and increasing threads did not improve the human baseline here. A smaller search had limited exploratory gains and changed some transcripts. None of those changes shipped.

Local IndicConformer original-audio replays used the existing 24 test items per group in .runtime/voices/sample. FLEURS Hindi had 53 edits / 520 words (10.19%). CoSHE-500 Hinglish had 1,298 / 1,939 (66.94%). The scorer counts differences in writing system. Zero of 759 Latin-script words matched as Latin. These clips were not screened for room noise. Do not interpret this as intent accuracy or compare directly with a different cloud run.

## End-to-end evidence

In a disposable linked hospital with local speech, three warm workers and zero provider allowance, the first switch script timed out expecting a pause acknowledgement. The dependent lookup then lacked its prerequisite booking. The server had returned a number prompt on the failed turn. Its input was masked, so the exact cause is unresolved. A smaller replay and the full rerun both accepted the pause. The full rerun logged synthetic ASR for diagnosis only.

The 17-turn LiveKit rerun used Piper callers. It changed language four times, booked General Medicine after registration, preserved a split number through a pause and two switches, and required confirmation. Median end of input to first observed reply audio was 2.75 s (1.37–3.56). A separate eight-turn lookup used the same record, verified identity again and gave directions, with a 2.99 s median (1.62–4.74). Both had zero detected hold messages. All 25 turns were rule-decided. One booking matched the appointment ID, patient, slot, time, source and status in the hospital database during and after lookup. A separate Hindi call repeated the mobile prompt and reached urgent status on a spoken warning. A routine English staff request reached transfer without urgency. An English warning during audible verification prompted urgent status without an offer or booking. These checks cannot establish that staff heard the caller.

## Reproduction

Use the [isolated setup](DIRECT_DIALOGUE.md) with a fresh disposable project, linked synthetic hospital and no cloud credentials. In the voice image mount tests at /tests, the local models at /models and .runtime/voices at /fixtures, all read-only. Set LOCAL_HINDI_MODEL=indic and PYTHONPATH=/app:/tests. For recognition-only runs disable networking. For the room scripts use the test network and the /browser mount.

~~~sh
python /tests/check_quiet_english.py /fixtures
python /tests/check_quiet_english.py /fixtures --offset 32
python /tests/score_speech.py --root /fixtures/sample --split test
python /browser/direct_calls.py switch check
python /browser/interrupt_offer.py --verification
python /browser/direct_calls.py hindi staff
~~~

Run unittest discovery in each service image against isolated fixtures. Final runs passed 485 API and 114 voice tests. No waiting-list deadlock was logged in that API run. The web type check and production build passed. This pass did not include a live cloud comparison, browser interaction test, a human speaking a complete booking, a physical telephone, or sustained capacity testing with the extra retained decoder.
