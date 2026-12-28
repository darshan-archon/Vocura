# State

**28 December:** the 4.0 branch is joined into this one. What runs by default and what is not connected: [MERGE-2.0-PLUS.md](../MERGE-2.0-PLUS.md). The notes below were written before that.

Updated 2026-12-25. **M0 to M5 and M7 are done. M9 is in as a simulation, off by default. M8.1 is built but not connected, and its trial needs the owner's approval.** The newest website from Charan's branch is in. M6 (natural conversation) is in, off by default (`V2S_ENGINE=legacy`). On 2026-12-23 the owner asked to continue automatically until M9, so M6, M7 and M8 need no further go-ahead. Paid or outside services, spending and live hosting still need separate approval. Commit messages must not mention any AI tool.


**26 December, 17:51:** conversation fixes from the two real calls and 30 new guide topics (EN and HI) are in, with the hosted connection (off) and the phone frame changes. API 1,417, voice 343, hospital 39, lab 9, demo call 3 of 3. Hindi of the new topics is not checked by a person yet: [HINDI-CHECK.md](HINDI-CHECK.md). Next: the hosted model in the conversation (task 4 on the [board](AGENT_COORDINATION.md)).

**26 December, 19:07:** the hosted model is in the conversation, off by default ([evidence/GROQ.md](evidence/GROQ.md)). Also fixed: "is it booked?" after a booking, "go ahead and book it" as a yes, a wish for a lady doctor, "I don't remember which number I gave". New spoken modes `move` and `urgent` in `tests/browser/voice-local.mjs`. Next: full run, spoken journeys, push, then the voice tests on Sunday morning.

**26 December, 20:35:** full run passed on the code of this commit: API 1,448 of 1,448 at default and raised limits, voice 343 (1 skipped), hospital 39, lab 9, images match the source. Moving a visit by voice passed 2 of 2, urgent, new patient, blood test and demo call passed earlier this evening. After the review the hosted model only chooses approved texts and writes nothing. New: `tests/v2s/eval65.sh` runs the 65 scripted calls as text on two throwaway databases. Next: its results into `docs/EVALUATION.md`, then real voices on Sunday morning.

**27 December, morning:** seven more ways to say yes (owner), `Phone.cmd` for the phone line, and Groq on (key G) now keeps the exception for administrative emergency questions. Full run passed: API 1,505 twice, voice 343 (1 skipped), hospital 39, lab 9, images match. 65 calls: 62 pass, the same three as before. Spoken: urgent 2 of 2, demo, move. Pretend phone call passed, no real one yet: Exotel must enable the Voicebot after its KYC check. G and 3 were both tried. **Local commits only: the owner said not to push for now.**

**27 December, 15:41: first complete real phone call through Exotel** (question, new patient, one booking, staff takeover). Fixed from the phone calls: "apartment" for appointment, a new patient who has a record, an unclear "yes confirm", the idle model. Full run afterwards passed: API 1,511 twice, voice 343 (1 skipped), hospital 39, lab 9, 65 calls: 62 (same three), spoken urgent twice, demo, move. Open: other sound during the greeting is taken for speech, and a new patient's date of birth is not read back. Local commits only.

**27 December, evening:** a new patient's date of birth is read back before registering. General bill and report questions need no identity check. The model now fits on the graphics card (`MODEL_NUM_CTX=2048`, `MODEL_NUM_GPU=99` in the lab): typed questions take 0.1 to 2 s, the hardest about 3.6 s. New: medicine refills, a third narrow exception to the urgent alert (planned admission, blood sample at home; owner approved for the prototype, clinical review needed), other sound over the greeting, no wrong page for prices of tests or home delivery. API 1,523 twice, voice 343 (1 skipped), hospital 39, lab 9, 65 calls: 62 (same three), spoken urgent twice, demo, move, new person. The replay benchmark failed once in that run for one missing recording (D07, the guide has a new page); recorded and passed after it. The new engine has no waiting list: it offers the closest free time. Next: demo script, diagram, brief, rehearsals. Local commits only.

**27 December, late evening:** from the owner's calls: goodbyes end the call politely, talk in the room over the greeting is not answered as a question, "the code is ..." needs no model, a "no" right after registering says who can correct a detail. After an unanswered staff request that was not urgent the next call starts normally (owner). Urgent requests and failed safety checks still go back to staff. Full run passed: API 1,531 twice, voice 343 (1 skipped), hospital 39, lab 9, replays 24/26/27, 65 calls: 62 pass (the same three), spoken urgent twice, demo, move and new patient.

**Dates (owner, 26 December, evening):** deadline Monday 28 December afternoon, demo probably Monday night to Tuesday 29 December afternoon.

**26 December, 22:00:** full run passed on this commit (API 1,458 twice, voice 343, hospital 39, lab 9). 65 calls: 62 pass. Spoken: urgent 3 of 3, demo call passed. Results in [EVALUATION.md](../EVALUATION.md). New: a kit for a backup laptop (`Make-Laptop-Kit.cmd`, `Setup-Laptop.cmd`, steps in [MANUAL-TEST.md](MANUAL-TEST.md)), not tried on a second laptop. Next: real voices on Sunday from 9 AM.

## Done
- Lab hardened: `tests/v2s/` (`v2s.sh`, `compose.v2s.yaml`, `guard.py`, `test_guard.py`, `manifest.py`, `rtc.v2s.yaml`).
- `tests/check_running_release.py` now requires `--project`, `--env-file` and `-f`, so it cannot inspect the demo by accident.
- Lab recreated with disposable markers. Outside access blocked and checked for api, hospital and voice. Images match source.

- Baseline suites on unchanged application code (logs in `.runtime/v2s/`):
  - lab 2 OK, hospital 38 OK, voice 138 OK, API with raised limits 600 OK.
  - API with default limits: 600 run, 98 failures and 1 error. Tests leave calls open and fill the 12 lines. The 98 are HTTP 429 in `VoiceJourneyTests`. The error is in `test_call_resume` and passes with `MAX_ACTIVE_CALLS=500`; raising only `MAX_CALLS_PER_MINUTE` does not help. Fix in M1, without raising limits.
  - Web build OK. `desk`, `timeline` and `patient-orb` UI fixture checks pass.
- `tests/v2s/README.md` matches the current runner.

- All four replays and both English synthetic voice calls pass. `speech_contrasts.py` fails with 4 misses in 24 ("paying" heard as "peeing", "pain" as "peen").
- Full report: `docs/v2s/evidence/M0.md`.

## M1 progress
- Call leakage fixed in `ConnectedCase.setUp` (`everyone_hung_up`). API suite at default limits: 600 of 600 pass (was 98 failures, 1 error). Limits unchanged.
- `test_visits` raced the 15 second reminder worker on slow runs. The worker is now patched out of `VisitCase`.
- `v2s.sh test all` runs lab, hospital and voice together, then the API in four shards at default limits and again at raised limits. Four lock-sensitive files run alone. A dropped test counts as a failure. About 6 minutes.
- Six known failures characterized: `docs/v2s/evidence/M1-known-failures.md`. Three are `expectedFailure` tests. A misheard "pain" can miss staff.
- Benchmark runner in `tests/benchmarks/` (read its README first). Legacy baseline on the 30 development conversations: **23 pass**. Replay is part of `test all` and fails if a conversation gets worse. The 40 locked conversations are written, format-checked and never run. Do not read `locked.json` while tuning.
- Open legacy failures: changing doctor after an offer (D10), a Hindi food question (D12), switching to Hindi during an offer (D13), "haan confirm kar do" clears the offer (D15), model timeout goes to staff (D28), misheard "paying" (D29) and "pain" (D30). D10 and D30 hit the planner's 4.5 s limit.
- Turn tracing: `services/api/tracing.py`, `services/voice/engine/tracing.py`, `turn_traces` table, `api_log.trace` in the hospital, `/engineering` page. First change to application code. It adds timing only: no reply or decision changes. Results in `docs/v2s/evidence/M1.md`.
- Finding for M5: on turns without the model, speech recognition is most of the wait (about 3.6 s of 4.4 s).

## M2
- `contracts/v2/`: events, reducer rules, 51 worked sequences. Edit there only, then run `python contracts/v2/sync.py`.
- `services/api/reception/`: pure reducer, storage with replay, shadow mode. `V2S_ENGINE=legacy` is the default. `shadow` watches real turns and records where the new rules differ. `event` refuses to start until M6.
- `v2s.sh test shadow` compares both engines over the 30 conversations. It is part of `test all`, which takes about 10 minutes.
- Results, review findings and limits: `docs/v2s/evidence/M2.md`.

## M3
Design: `docs/v2s/M3-DESIGN.md`. Results, review findings and limits: `docs/v2s/evidence/M3.md`. In `services/api/reception/`:
- `memory_manager.py`, `extract.py`: what the caller wants, kept per family member. Runs only in shadow mode, through `orchestrator._remember`.
- `context_builder.py`: the summary the model will get in M6.
- `tool_gateway.py`: 13 typed tools. None can write. Nothing calls them until M6.

## M4
Every model call goes through `services/api/models.py` (`models.ask`). Results and limits: `docs/v2s/evidence/M4.md`. Notes: `docs/v2s/M4-WIRING.md`.

## Website
The patient and staff pages follow the newest redesign on Charan's branch (`2fb5870`, 2026-12-24), by the owner's decision. Fetch that branch before website work, because it changes often. They were copied, and no branch was merged. Ours adds `/engineering`. M7 supplies the call briefs, recap, step times, call-back, notes and playback. Still missing in the API: `/api/hospital/guide`, `understood`, a `correction` action, and the worker listening to `vocura.ask` for tapped times. The browser checks open `apps/web/dist`, so run `npm run build` first.

## M5
`services/voice/engine/{playback,interruption,session}.py`, connected to `worker.py`. Results, review findings and limits: `docs/v2s/evidence/M5.md`. Notes: `docs/v2s/M5-WIRING.md`. The 250 ms target for silence after an interruption is not met. Real calls: `tests/browser/voice-local.mjs [book|early|hindi|mixed|drop|back]`, run on Windows with `VOCURA_ISOLATED_URL=http://127.0.0.1:6173`.

**Clock:** WSL's clock was measured jumping back about 1.7 s, twice in a minute. `_locked_turn` in `main.py` therefore saves every turn as later than the one before it. Do not order events or judge age by wall-clock time alone.

## M7
Results, review findings and limits: `docs/v2s/evidence/M7.md`. Design: `M7-DESIGN.md`. Still to connect: `M7-WIRING.md`. The control link works in the lab (median 67 ms) but is off (`V2S_CONTROL_PUSH=0`). It must stay off until the live failure checks listed in the evidence are done. `v2s.sh` ignores shell variables, so set it in the lab's env file. Live check: `tests/browser/live-supervision.mjs` with `TEST_WEB_URL=http://localhost:6173 TEST_LAB_API=vocura-v2s-api-1` and two staff logins.

## Port from Charan's branch
Urgent phrases, Hindi lines, stricter redaction and taking back a staff request: `docs/v2s/evidence/PORT.md`. `hindi_voice.py` is not connected (`PORT-WIRING.md`, section 2). Needs a clinician and a Hindi reader.

## M6
Design and changes: `docs/v2s/M6-DESIGN.md` (section 10). Results, reviews and limits: `docs/v2s/evidence/M6.md`. Switch on with `V2S_ENGINE=event` and `V2S_NATURAL_REPLIES=1`. The model chooses a meaning and never writes words a caller hears, although the owner asked for fuller replies: the local model was too slow and its Hindi often wrong. `v2s.sh test event` replays the new engine.

## M8.1 and M9
- M8.1: `docs/v2s/evidence/M8-1.md`. Do not connect it (`M8-1-WIRING.md`) before the owner approves a real trial in writing.
- M9: `docs/v2s/evidence/M9.md`. `V2S_DOCUMENTS=off`. No encryption, real scanner, mail or screens. Choices to confirm: `M9-WIRING.md`, section 4.

## In progress by others (one writer per file)
| Work | Files | Wiring notes |
|---|---|---|
| M6 conversation | `main.py`, `schema.sql`, `reception/`, `tests/benchmarks/` | `M6-DESIGN.md` |

## Testing while others work
- Quick checks: `bash tests/v2s/try.sh <lane> api|voice|bench ...` in WSL. It builds nothing.
- Full runs use a clean copy in `.runtime/v2s/int` (committed code plus only what is about to be committed), so half-written files cannot affect them. Run its own `tests/v2s/v2s.sh`.
- `v2s.sh test` refuses while the demo is running.

## Engine decision (owner, 2026-12-25)
- **The legacy engine stays in operation.** It is the default and gets the fixes first: appointment accuracy, verification, consent, false urgent alarms, recovery in conversation.
- **The event engine's promotion is paused.** This is not a removal. It stays off by default with its code, structured memory, provider interfaces and tests kept, and shared safety and correctness fixes still go to both engines. No other work on it until the plan for conversational intelligence is settled.
- **Before any promotion:** a new unseen set by an independent author, live voice tests, and both engines on the same scenarios.
- **No clinical threshold without a clinician**, if it could hold back an escalation. List it for clinical review instead.
- **No commit or push of the current work until the owner has read the report and approved it.** This replaces the standing permission for this step.

## For clinical review
- Is a question about a blood sugar reading ("is 300 high"), with no symptom named, urgent? Today the model decides, and it usually alerts staff as urgent. A rule for 100 to 300 was written and removed again.
- **CLINICAL REVIEW NEEDED before real use** (the owner's decision, 26 December 2026; `one_word.py`, all engines): one word of a closed list ("blood", "chest", "khoon"), said alone and flagged only by the model, is first asked about: "Is this an emergency?" A clear no goes on. A yes, an unclear answer, 20 seconds without an answer (counted from the question, which includes speaking it) or hanging up alert staff as urgent. After silence the caller also hears that staff were called, and 112. Everything a rule knows ("bleeding", "chest pain", "help") still alerts at once. To review: the question itself, the word list and the 20 seconds.
- **CLINICAL REVIEW NEEDED** (owner's approval for the prototype, 27 December 2026; `fewer_alarms.py`, only with natural replies): a plain question about the hours or place of the emergency department is answered instead of calling staff, and "हा कुछ ठीक करे" at an offer is asked again once. `evidence/NIGHT-CALLS.md`.
- "Nobody ever helps me" and "I don't understand what to do" (in fixed sentences) go to staff, not urgent.
- "What medicines should my mother take" and "can my mother take her medicines before the visit" go to staff as a clinical question, not as urgent.

## Calm calls (2026-12-25, approved by the owner)
False urgent alarms, and answers that are not the detail asked for: finished, tested and approved for commit. Results, review and limits: `evidence/CALM-CALLS.md`. The owner's commit `26ded29` holds an earlier version with a known blocker, so it should not be used for a demo.

On 68 unexpected answers to our own questions legacy passes 13 and the event engine with natural replies 63. On unseen conversations they were equal (30 and 29 of 40). The conversation plan should start from that difference.

## Next step
0. **Hackathon demo (Monday 28 December, freeze Sunday evening).** The owner reopened the event engine for it on 2026-12-25; legacy stays the default. Codex works beside us on Groq, routing and quotas: read `AGENT_COORDINATION.md` first. Done: the demo call on both engines, and the fixes in `evidence/DEMO-CALL.md` (`test_demo_call.py`), not committed. Live calls pass on the event engine, also with everything spoken. The official full run passed. Lab: legacy again, normal TCP audio, api, hospital and voice built from the working tree. Still to do, in this order: an independent review of the latest fixes (asked of Codex in `AGENT_COORDINATION.md`), a rehearsal with a real microphone, permission before booking for somebody else, the backup recording, three rehearsals, the final report. Nothing is committed. Known: a cancelled time is never offered again (`waitlist.choices` and the unique key on `bookings`); clear the times after each rehearsal.
   - **26 December:** added the permission question for relatives, quiet speech, Hindi date fixes, `Test-Engines.cmd`, `Setup-Laptop.cmd` and `MANUAL-TEST.md`. Full run: API 1,345, voice 340, hospital 39 and lab 9 pass at default limits. **Later that day, new engine with natural replies only:** it asks which day before it offers one time, never later than 14 days ahead (`AHEAD` in `event_desk.py`); it reads exact hours, "another option" and "which days are free"; an open booking always continues with what is missing; "no, she has given permission" is a yes. All engines: "पक्का कर दीजिए" confirms. Full run at both limits: 1,366 of 1,367 API tests, the last one expected the old order, was updated and passes; benchmarks no worse (event 26, natural 27 of 30). **Open:** one word such as "blood" still calls staff at once (a safety decision for the owner); `Setup-Laptop.cmd` and Combined are untested.
   - **26 December, evening:** the question "Is this an emergency?" for one unclear word (all engines, see For clinical review). Full run at default and raised limits: API 1,380, hospital 39, lab 9; voice 341 after the last voice change. Spoken: no, yes and silence each right; the demo call with staff takeover 3 of 3 in a row, before this change. Not done: a call with a real microphone on this version. Quick lanes for `test_calls` fail while the lab runs the event engine, because it expects legacy
   - **Real call at 15:42 (event, natural):** "... on Wednesday the 30th of December is parking free" came without a full stop. The whole turn was read as the parking question, so the booking, the mother (no permission question) and the hour were lost, and the old doctor menu came. Fixed with `extract.split_run_on`; the safety screen and the record keep the original words
   - **27 December, morning:** the owner's 20 night calls read, fixed and replayed; the approved exception for questions about the emergency department; other wordings (`reception/wordings.py`); requests to move or cancel in more words. Full run at both limits: API 1,504, voice 343, hospital 39, lab 9. 65 calls: 62 (the 3 others expect old answers). Emergency tests also with the exception on. Evidence: `evidence/NIGHT-CALLS.md`. **Next:** the owner's calls from `WAKE-UP-CALLS.md`, the Hindi check (37 sentences), an independent review by Codex, the Groq decision, three rehearsals and the backup video.
1. M6 is **not better than the old engine on unseen conversations (29 against 30 of 40)** and must stay off. L15 and L39 are fixed (2026-12-25). **Next step: the failures of all engines, above all false urgent alarms (evidence/M6.md)**, and the conversation improvements the owner is planning. Live calls with the event engine wait for its promotion to resume. The locked set is used up: a new unseen set must come from an author who does not work on the engine.
2. Live failure checks for the control link, then decide whether to switch it on.
3. Charan's newer commit `52a375a` (seen 2026-12-24, not taken yet), after M6 because both touch `main.py`: permission before booking for somebody else (`permission.py`), an emergency told over several turns (`pieces.py`), denied or long past events (`not_now.py`), faint voices, four urgency levels (`urgency.py`), and the matching staff pages without step times.
4. M8.2 with local parts only. Hindi recognition is done: the lab uses `LOCAL_HINDI_MODEL=indic`, and live Hindi calls take 1.2 to 1.7 s for it (6 to 10 s before). A short "haan" is still often misheard, and the caller is asked again. The demo still uses `small`. `OMP_WAIT_POLICY=PASSIVE` also slows speech; test with several calls before changing it. Evidence: `docs/v2s/evidence/M8-2.md`. Then compare the local models, and do M8.3 as a rehearsal on this PC.

## Known limits
- Seen once, cause unknown: the shadow comparison reported a different reply in D27 during a full run (evidence/M6.md). Look into it if it returns.
- Windows stops WSL when nothing uses it, which kills the lab and any build. Keep `wsl -d VocuraLocal -u root -- sleep infinity` open in another window. `Start-V2S.cmd` does this.
- If WSL stops during a build, Docker can cache empty files ("app not found in module main"). Rebuild with `v2s.sh build --no-cache <service>`.
- `qwen2.5:3b` is not installed, so the two-model comparison cannot run.
- The recorded Hindi greeting fixture is missing, so `dialogue_calls.py hi` cannot run.
- The GPU has 4 GB. Run one stack at a time.
- Benchmarks use days relative to today, because PostgreSQL's clock cannot be faked here.
- `free_checks.py` needs Docker and Node on the same system. Here Docker is in WSL and Node is on Windows, so it needs a wrapper.

## Files changed so far
Use `git diff --stat 680e774`. `VOCURA-Team-Roadmap/` is untracked and belongs to the owner.
