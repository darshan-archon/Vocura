# Consolidation record

> **Historical record.** Written during development; its numbers, models and branch names belong to that time. For today's results see [EVIDENCE.md](EVIDENCE.md).

Branch `integrate/pro-iron-consolidation` brings the evidence-driven ideas of the PRO-IRON prototype (reference commit `42c9afc`, read-only, a different architecture) into the Vocura target (base `a1bbc81`) without changing the target's stack or module layout: Python and FastAPI in `services/api`, PostgreSQL through psycopg, React and TypeScript in `apps/web`, LiveKit with a Sarvam voice worker, optional Twilio bridge. No second backend, no competing state machine, no migration runner. Schema changes are additive and idempotent blocks in `schema.sql`, re-run on every API start. Patient verification, booking authorisation, tool execution and safety precedence stay server-side. Results quoted here were produced on the consolidated branch (see [evaluation](EVALUATION.md#current-results)); the two baselines below are historical and are not comparable.

## Migration table

| # | Item | Target at `a1bbc81` | What changed | Commits | Verification on this branch |
|---|---|---|---|---|---|
| Pre | Repeat the selected time | "What time?" routed to the guide; no Hindi; no expiry | Selected option repeated, expired offers cleared, Hindi renderings | `cc90d36` | `test_offer_repeat` (5 tests); BK-03 to BK-06 |
| Audit | Call event log (supports B to E) | No per-call audit | `call_events` table and `audit.record` with a kind whitelist, secret-key guard and commit-ordered `seq` | `a108967`, `4c4fea1` | `test_audit` (4 tests); SD-13, DB-14, RF-09, KN-20 |
| A, B | Bilingual guide with deterministic boundaries | Two English passages, model picks verbatim | Bilingual guide aligned to General medicine / Dr Rao and Eye clinic / Dr Shah (`knowledge/hospital-guide*.json`); language and category columns; validity dates; deterministic conflict, expiry, withdrawal and availability gates; answered, abstained and conflict audit | `a094857`, `f1974ff` | `test_knowledge` (19 tests); KN-01 to KN-20 |
| B | Clinical deflection | Distress rules only | Clinical-advice phrases (EN, HI, romanised Hindi) get a bilingual deflection and a staff handoff; administrative questions are not caught | `70d0be4`, `c88e629`, `4fcd990` | `test_clinical` (7 tests); `check_routing.py`; AS-05 to AS-10 |
| C | Uncertain booking outcomes | Atomic booking, generic apology after two worker failures | `booking_attempts` keyed by call and turn for book, reschedule and waitlist; 503 with `booking.unknown`; read-only `GET /internal/calls/{call}/outcome`; worker asks it before apologising; notification failure rolls the booking back | `80c5931`, `9fc53f7`, `3678baa` | `test_booking_outcomes` (19 tests); TF-01 to TF-14, RE-01 to RE-03 |
| D | Takeover binding | Accept token; monitor confirms staff microphone | Closed-call refusal (409), 60 s microphone-only grant with the call in the response, handoff history in `call_events`, `ended_at` for hang-up, UI holds the queue under the pointer and checks the grant's room | `5b7eb72`, `c0e5cc6`, `8010731`, `7c5971f` | `test_takeover` (14 tests); HO-06 to HO-15; browser script `tests/browser/takeover-binding.mjs` written, not run |
| E | Dashboard stream reconnect | Snapshot plus tail, ignores `Last-Event-ID` | Cursor `b<n>.e<m>`, resume without duplicates, `stream.reset`, role-masked call events, per-call timeline endpoint and `CallTimeline.tsx`, client high-water mark | `3fac4af`, `1292333`, `4b84d20` | `test_events` (13 tests); DB-01 to DB-10; no browser drop test |
| F | Restart continuity | All state in PostgreSQL; no restart test | `check_restart.py`: real uvicorn process killed and restarted on one database, JSON rows | `6cd9b54`, `efc4362` | F-00 to F-07, 8 of 8 PASS |
| G | Optional local speech | Sarvam only, key required | `STT_PROVIDER=sarvam\|local`, `local_speech.py` (faster-whisper, Piper), `prepare_models.py`, `providers.py` start-up check, `check_local_speech.py`, compose model mount, `Configure.ps1` prompts | `361a53c`, `89d14d7` | Voice unit tests 14 of 14; models not downloaded, so the provider loop is unmeasured (SP-03 NOT RUN) |
| H | Traceability | Tests and scripts, no index | `services/api/check_eval.py` (175 scenario ids, JSON rows and summary), `turn-examples.json`, [EVALUATION](EVALUATION.md) | `3d98f3d`, `df3132f` | Run on the consolidated branch; see below |
| I | Handoff documentation | README only | `docs/` (this record, EVALUATION, INTEGRATION, DEMO_RUNBOOK, PRODUCT_BRIEF), `.env.example`, README purpose block and check table | Documentation commit containing this record | Docs checked against the code; claims about unrun parts are marked |

## Verification summary (this branch)

On 12 December 2026, Windows verification on `f25b151` passed all 157 API-suite tests. The evaluation runner reported 161 PASS, 14 NOT RUN and zero failures across 175 scenarios, including eight checks across an API process restart. The 14 voice unit tests and the production web build also passed. Headless Chrome exercised the production dashboard separately with synthetic HTTP responses and SSE events, including a delayed call switch and a full event window. See the [evaluation index](EVALUATION.md#current-results) for evidence types and the open live checks.

## Branch review fixes

| Finding | Change | Regression evidence |
|---|---|---|
| Booking ownership | `2e9efd6` scopes writes, replay and outcome lookup to the call and turn. An additive index supports historical rows. | The concurrent confirmation test initially returned failed and none for the winner and loser. It now returns succeeded and failed, with one booking and two visit messages after both retries. TF-10 and TF-20 cover collision and legacy lookup. |
| Failure privacy | `cfea0e6` writes a fixed failure category. The staff views also mask legacy exception text. Existing append-only audit rows are retained. | The producer and staff visibility tests both failed with free-text reasons. TF-03 and SD-15 verify the stored event and role-filtered output. |
| Routine handoff history | `4ec3b49` records the first verified routine microphone join from either the monitor or the queue. | Two regressions initially found zero join events. HO-17 through HO-19 verify monitor-only observation, repeated polling, muted audio and hang-up. LiveKit participant state is simulated. |
| Call timeline | `8b0b053` binds fetched details to the current selection and refreshes on the latest sequence. The API serves the latest 500 visible rows chronologically. | Chrome reproduced the previous call remaining visible, and the API returned older rows. The browser test covers delayed selection, an out-of-order reply and a full 50-event window. DB-15 checks the 500-row boundary. |

## Rulings recorded during the work

- The workspace note that implementation is paused predates and is superseded by the explicit consolidation assignment; the shared PRO-IRON folder stayed read-only and nothing was pushed.
- `audit.record` shares the booking-feed advisory lock (870042) so `booking_updates` and `call_events` have one commit order for the stream cursor; the registry lock is distinct and the two are never taken in opposite order.
- Reconciliation of an uncertain booking is an idempotent same-turn retry plus a read-only outcome lookup. Attempt rows commit atomically with the booking, so no durable "pending" row exists to reconcile; `unknown` means nothing committed. Lookups write no audit event.
- A notification enqueue failure rolls the booking back with it (PRO-IRON keeps the booking). Chosen to keep one transaction per confirm.
- Intake names appear in the call timeline for supervisors only, matching the handoff list where receptionists see no names.
- A hang-up after staff joined is not a failure; a hang-up before is recorded once as `call_closed` and is not relabelled as a timeout.
- Commit trailers on the branch name the authoring model; the trailers differ between tasks and history was not rewritten.

## Historical baselines (not current results)

| Source | Figure | Note |
|---|---|---|
| PRO-IRON `42c9afc`, own documentation | Fixture suite `eval/run.py` 77 of 78 passing on 10 December 2026, one proxy-policy case open; local Whisper first-caption times 10.6 s, 15.8 s, 15.3 s (one observation each) | A different codebase and harness. Not reproduced here and not comparable with this branch's figures. |
| Darshan target, earlier API result | 74 of 74 | Reported earlier in the engagement, not reproduced in this task. The measured baseline at `a1bbc81` on this machine was 73 of 73 unittest tests (log `G:/work/baseline-unittest.log`). |
| This branch | See [current results](EVALUATION.md#current-results) | The only figures that describe the consolidated commit. |
