# Combined · matched speech and concurrent calls

Starting point 4f52399. Synthetic records only. [Counts and timings](../tests/evidence/combined_provider_replay.json). All timing samples here are development runs on one host. A completed appointment pair requires the booked reference, the original and moved slots, both disconnects, matching receipts and an independent hospital check.

## Recognition

Use the [pinned mixed corpus](MIXED_RECEPTION.md) and the previous [offline baseline](VOICE_REPAIR.md). The first calculation is 544 edits / 1,215 words (44.77%). A trial shortening the local quiet-cut integration window from 160 to 100 ms made 595 edits. Discarded. Local recognition has not been shown to improve.

The new tests/paired_saaras_endpoints.py checks the 16 CoSHE-500 recordings and references against a digest. It segments audio in the offline voice image, then optionally uses the host TLS stack for Saaras v4 REST in Hindi codemix mode. The initial container TLS connection failed before any scored request. The script checks request count and rounded duration before submission. Run without arguments first. Set SARVAM_API_KEY privately and pass --confirmed-free-only only with confirmed free credits. Each opted-in run sends the public speech again. No transcript files.

Same clips, scoring and 39 endpoints. One segment required two requests to stay under 30 seconds. 40 requests, 435 rounded seconds, 0 empty results, 202 edits (16.63%). This is 342 fewer edits, 62.9% relative. Results vary by clip (including 28 edits in 56 words). This comparison does not estimate live streaming accuracy or demonstrate a local decoder improvement.

## Booking and rescheduling

The three originally configured Sarvam credentials returned 402. A replacement first credential returned 200 on the synthetic probe. The local worker was recreated and checked without printing secrets. Run python tests/evidence/visit_load.py --free-demo 1 with the two provider secrets in the process environment. The lab was configured for Sarvam, Groq and local fallback. The appointment run logged zero Groq attempts. Do not credit Groq with the booking results.

All three simultaneous English, Hindi and mixed pairs passed. Six successful disconnects, no handoffs. 33 matched first audio times, median 1.229 s, nearest-rank p95 2.348 s, maximum 2.364 s. English answered the number-purpose question in 1.987 s. A separate regression submits the exact previously misheard wording to the API. A full English call passing does not prove identical transcription. Calls use a real DataHive greeting, Piper-generated questions and typed test identity fields. No unscripted human appointments or sustained capacity claim.

The first voice greeting used to require a cloud feature flag even for the existing provider-independent history reply. The same tightly matched greetings now use that route offline. Other requests and uncertain turns retain the ordinary controller checks. Run python tests/evidence/visit_load.py --offline 1 for the local comparison. The optional --groq-local mode separates live dialogue from local STT. It was added but not evaluated.

The offline three-caller replay passed all three pairs, with one additional mixed confirmation after clarification. Of 34 matched audio replies, median 2.090 s, p95 7.539 s, max 8.022 s. The earlier development run had a maximum of 9.724 s and one incomplete English booking. It was a different run, not a controlled speed comparison. The slowest Hindi confirmation showed 6,839 ms STT and 257 ms API. Both timing groups are small. Some delays remain in recognition, and one offline readback showed 4,695 ms in the API.

## Public conversation

Use python tests/evidence/live_dialogue.py --free-demo en hi mix with VOCURA_ASSEMBLED=1, VOCURA_REPLAY=0 and free demo credentials in the process environment. Questions are generated under topic constraints. No patient conversations are sent as prompts. The caller uses a recorded greeting, then Piper. The harness checks interaction and disconnect, not correctness of every answer.

* First wave, only Hindi completed. The test caller generator got two HTTP 429s. The receptionist logged four live provider answers. A vague facilities question received generic help. One parking answer unnecessarily requested repetition.
* Second wave after generator pacing and Hindi location improvements, none verified a full closing. Two caller generation 429s, four live receptionist answers and two receptionist rate limits. A mixed question about a book store mistakenly started phone collection. Added whole-question retail recognition inside the controller. It now acknowledges the lack of verified shop details. It cannot treat the noun as a command to book. Synthetic API tests cover that question, a partially collected number and unrelated requests. The location tests cover extra symptom and identity clauses. Run tests in the isolated V3 API environment using run_tests.py test_booking_check test_navigation test_hospital_desk test_reception_dialogue test_call_history test_model_router. 282 tests passed in each mode. The short shop reply is informational to avoid inviting ambiguous yes/no consent.

* Third wave, VOCURA_IMPROVISE=1 with VOCURA_ASSEMBLED=1 kept caller generation local (Qwen2.5 3B). English and Hindi reached disconnect. Two live receptionist answers were logged. The mixed caller model produced invalid input and the lab stopped that call. The English generator repeated a question. The Hindi caller attempted to return to parking, but the speech service supplied a doctor name and the receptionist incorrectly gave doctor directions. Completion is not semantic success.
* Separate single mixed replay with the Groq caller finished all four topics and disconnected. No receptionist Groq attempts in this replay. All questions included public locations and the longest first audio took 4.28 s. Prompt language is a goal, not a guarantee of how much code switching was actually spoken.
* Subsequent API changes recognize polite location wording and additional bathroom terms. Known Hindi topic requests can use the prior subject. Unresolved Hindi and Romanized return cues take a clarification path after safety screening rather than starting a directory lookup. This does not correct underlying ASR. These changes were regression tested at the API, not revalidated in another complete speech wave.

Next use consented multilingual volunteers for spontaneous booking calls. Keep the test caller separate from the service provider when measuring rate limits. Do not treat any of the simulated calls as medical validation.
