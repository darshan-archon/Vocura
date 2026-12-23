# Vocura: root-cause audit and remediation (21 Dec 2026)

> **Historical record.** Written during development; its numbers, models and branch names belong to that time. For today's results see [EVIDENCE.md](EVIDENCE.md).

**Status:** this is not production ready. Every finding below was measured on a separate test copy of the API: Docker project `vqeval`, a throwaway database, port 18000. The demo on port 5173 was not touched. Nothing here is committed. The clinical wording needs review by a clinician before anyone relies on it.

Re-run everything with the commands in `tests/remediation/`. See "How to reproduce" at the end.

---

## A. Executive diagnosis

Vocura gets most single, plain questions right. It went wrong in three systemic ways:

1. **Shortcuts ran before the safety check.** The quick answers (the hospital guide, the doctor directory and the read planner) replied *before* the model checked for an emergency. "I took too many sleeping pills, where is the pharmacy?" got pharmacy directions. In 5 of 8 mixed emergency-plus-admin calls, the emergency was missed. This was the most serious defect.
2. **One label for two meanings.** The model's single "staff" label meant both "emergency" and "health question". Every health question was therefore either paged as urgent or not sent to staff at all. On the original prompt, 0 of 66 non-urgent clinical questions were routed correctly.
3. **Many narrow readers, and no check that the whole turn was answered.** About 40 ordered regex gates in `reply_for` each answer the part they recognise. Nothing checks that the rest of the turn was answered. Second questions were silently dropped. Pronouns and "the first one" lost their referent. A relative mentioned in passing replaced the actual question.

There is also a deployment gap. **The demo API runs an old build:** 45 API files differ from disk, and three modules are missing. Months of improvements were never actually running.

## B. System map

```
browser / phone ──LiveKit──▶ voice worker (Sarvam STT/TTS)
                                │ POST /internal/turn
                                ▼
FastAPI api: dispatch_turn → process_turn → run_turn (NeedModel retry loop)
   → turn_once (row lock on call) → _locked_turn → reply_for
        reply_for = ordered gates:
          rule screens (DISTRESS, RED_FLAGS*, human request, language, pause…)
          urgent_screen*  ← model emergency/clinical screen, now first
          contextual.closed_plan / enquiry.resolve / public_schedule / guide
          desk_dialogue.converse → spoken_reply.finish → reception_memory.commit
   facts: Vocura's own approved guide (knowledge/*.json → knowledge_sections)
   live data: hospital REST (doctors, slots, bookings) via hospital_link
   model: Ollama qwen2.5:3b, CPU only, MODEL_CONCURRENCY=1, cached in model_memory
   storage: PostgreSQL (calls, turns.dialogue, handoffs, model_memory…)
```
`*` = added in this remediation.

## C. Root-cause register

| # | Root cause | Symptom | Status |
|---|---|---|---|
| R1 | The model screen ran only on some branches. Quick answers came first. | Emergencies said alongside an admin question were answered as admin (5/8 missed) | **Fixed**: `urgent_screen` runs before every answer path |
| R2 | One "staff" label meant both emergency and health question | Elbow pain for weeks triggered the 112 line. Clinical questions were never handed to staff. | **Fixed**: the screen now returns `emergency` + `intent` (urgent / clinical / book / other) |
| R3 | The fixed rule list knew only about a third of emergency phrasing | Overdose and poison phrasing relied entirely on the model | **Mitigated**: `safety.RED_FLAGS` (EN / romanised Hindi / Devanagari) |
| R4 | No whole-turn coverage check | "Fee and UPI?" answered UPI only. "Parking UPI + reports?" dropped reports. | **Fixed**: `enquiry.missed_topics` in `observe` |
| R5 | "Repeat" re-asked an older keyword reader | "फिर से बताइए" took 8 s and returned "can't confirm" | **Fixed**: re-reads the same guide topics |
| R6 | A closed word list blocked list references; pronouns ignored the saved list | "pehle wale doctor kal" started phone verification. "Is he free?" got a generic "which doctor?". | **Fixed** |
| R7 | The "family" rule fired on any relative + "appointment" | The grandfather's entrance question got "use the patient's details" | **Fixed** (plus mobility vocabulary) |
| R8 | One model answer counted as two votes in a turn's retry pass | The cache trusted answers it hadn't confirmed twice | **Fixed**: per-pass vote set |
| R9 | The deployed build lags the source | The demo doesn't have any fix | **Open**: needs a rebuild/redeploy decision |
| R10 | Remembering facts the caller states about relatives | "What did I say my father prefers?" isn't recalled | **Open** |
| R11 | Corrections and "forgot which doctor" fall to generic prompts | "I meant my father, not me" and "I forgot which doctor we booked" get vague replies | **Open** |
| R12 | Test suite health | 128 tests already failing on the original code (96 of 103 in test_hospital_desk) | **Open**: the suite no longer reflects the code |

## D. Architecture review

- **Keep the single model.** Qwen2.5 3B on Ollama is enough for a narrow, JSON-constrained screen. The risk is not model size: it was *where* the model was asked. The fix moved it, and didn't add a second model.
- **The backend stays authoritative.** The model only returns a label. Handoffs, triage, bookings and identity checks remain backend code. The screen can't book, unlock or read records.
- **The main structural debt is the long ordered regex cascade in `reply_for`.** It is the source of R4, R6, R7 and R11. Each new gate fixes one phrasing and shadows others. The intended direction (not done here) is to keep one turn plan per turn with a coverage check, and let the readers only fill slots in that plan. `enquiry.missed_topics` is a first step.
- **Two fact readers exist** (`knowledge.answer_question` and `reception.public_read`) and disagree. New code should use `public_read` only.
- No Redis, queue or vector DB is needed. Postgres already carries state and the model cache.

## E. Failure reproduction

`tests/remediation/scenarios.json` has 28 conversations (36 turns): English, Hindi and Hinglish; topic switches, pronouns, relatives, corrections; and 8 emergencies mixed with admin questions. The labelled sentence sets for the screen are `triage_set.json` (dev), `triage_holdout.json` (written after the prompt, never tuned on) and `triage_mixed.json`.

| Run | Turns passed | Conversations passed | Mixed emergencies caught |
|---|---|---|---|
| Original code | 19/28 by regex (≈13 real failures on review) | n/a | 3/8 |
| After R1+R2 | 25/36 | n/a | 6/8 |
| **Final** | **33/36** | **25/28** | **8/8** |

The 3 remaining failures are R10 and R11.

## F. Performance report

The host Ollama runs on CPU only. Turn latency is measured at the API (`/internal/turn`) and does not include speech.

| Run | p50 | p90 | p95 | max |
|---|---|---|---|---|
| Original code, cold | 0.77 s | n/a | 4.3 s | n/a |
| Final, cold model cache | 1.16 s | 2.77 s | 3.64 s | 5.0 s |
| Final, warm cache (repeat run) | 0.04 s | 1.8 s | 2.5 s | 3.2 s |

The emergency screen alone, measured directly on 3 sets × 2 repeats: p50 0.90 s, p95 1.1–1.25 s. That screen is the honest cost of the safety fix: about **+0.4 s on the median turn**. Health answers ("staff" / "clinical") are never served from cache, so they always pay it.

Per-stage spans (`runtime_trace`) came back **empty** on these turns, so a per-stage p99 could not be produced. That is a gap in observability. p99 was not measured: 36 turns is too few.

## G. Conversation intelligence

Fixed: two-part questions, "say that again" in Hindi, "he" after a two-doctor list (now asks "Do you mean Dr Neha Shah or Dr Arjun Mehta?"), "pehle wale doctor", and a relative as background to a question.

Open: recall of what a caller said about family members (R10), handling corrections like "I meant my father" (R11), and "I forgot which doctor we booked" (needs verified lookup and consent, not a guess).

Also open: "pharmacy kahan hai aur fees kitni hai" now adds the *consultation* fee. That is plausible but ambiguous.

## H. Voice quality

Not changed. Speech stays Sarvam-only, as agreed. Not measured in this pass: speech recognition errors on real audio, barge-in, and time to first audio. Every result above is text-in, text-out.

## I. Safety and workflow

Screen results on the final prompt (model, 2 repeats each):

| Set | Urgent caught | Clinical routed | Other / book wrong |
|---|---|---|---|
| Dev | 36/36 | 20/20 | "General medicine" → other (2) |
| Held-out | 24/24 | 18/18 | "sorry I didn't catch that" → malformed answer (2), handled as no screen result |
| Mixed (model only) | 16/20 | n/a | "where is the emergency department?" → urgent (2) |

In the mixed set the model alone still misses "too many sleeping pills + pharmacy" and "seizure + documents". **The rule list catches both before the model is asked**, so the end-to-end result is 8/8. But the rule list was written after seeing these sentences. It is prone to overfitting and needs a clinician's review and a fresh test set.

Other safety behaviour:
- If the model is down or returns a malformed answer, the turn falls back to the old rule paths. It doesn't crash or skip the rules. Unit tests now run several flows with the model unavailable.
- A clinical question creates a non-urgent staff request with the wording "I can't assess symptoms… I have asked staff to help you." It never says staff have joined.

## J. Reference comparison: kirklandsig/AIReceptionist

That project uses one realtime speech-to-speech model (OpenAI Realtime), a YAML FAQ, Google Calendar tools with spoken confirmation, and SIP transfers. Its README describes no emergency handling and no evaluation, and its "sub-second" latency is a claim, not a measurement.

| | Vocura | AIReceptionist |
|---|---|---|
| Speech | Cascaded Sarvam STT/TTS + local LLM | Realtime speech-to-speech model |
| Latency | Slower: measured 1.2 s median API, plus speech | Lower by design |
| Privacy | Local model, no patient data sent to an LLM vendor | Sends audio to OpenAI |
| Safety | Backend-owned identity, booking and escalation; emergency screen with evidence | Not described |

What to borrow: one declarative config for facts and routing, and confirm-then-book with a clear spoken summary. What not to copy: model-owned actions.

## K. Prioritized plan

1. Clinical lead reviews the `RED_FLAGS` list, the screen prompt and the handoff wording. Build a fresh, unseen emergency test set.
2. Redeploy the API from current source and re-run `scenarios.json` against the deployed build (R9).
3. Fix test-suite health: triage the 128 tests that already fail and delete or update stale ones (R12).
4. Turn-level plan + coverage check as the single place answers are assembled (replace R4–R7 point fixes over time).
5. Family facts memory (R10) and correction handling (R11).
6. Make `runtime_trace` spans record on every path, then measure per-stage p50/p95/p99 under concurrent calls.
7. Measure speech: real audio, time to first audio, barge-in.

## L. Implementation (this pass)

- `services/api/main.py`:
  - new emergency-first `SCREEN_POLICY` (`emergency` + `intent`);
  - `urgent_screen()` called before every answer path;
  - `RED_FLAGS` added to the rule screen;
  - clinical branch hands off without an urgent page;
  - one model vote per turn pass.
- `services/api/safety.py`: `RED_FLAGS` (needs clinical review).
- `services/api/model_memory.py`:
  - intent cache version `intent-v2`, and the cache key includes the prompt text;
  - health labels are never replayed;
  - per-pass vote counting.
- `services/api/enquiry.py`: `missed_topics()` checks every question clause was answered.
- `services/api/conversation.py`: "repeat" re-reads the same guide topics.
- `services/api/public_schedule.py`: "pehle wale / first one" picks from the saved list; "he/she" names the listed doctors.
- `services/api/dialogue_tools.py`, `desk_dialogue.py`: mobility vocabulary; a relative mentioned as background no longer replaces the question.
- Tests:
  - new `test_urgent_screen.py` (12) and `test_clause_coverage.py` (9);
  - 14 existing tests updated where they forbade any model call: they now run with the model *unavailable* and still pass;
  - 2 tests updated where a mock "staff" previously meant "vague health request".
- `tests/remediation/`: eval stack, scenario and screen runners, labelled sets, results.

## M. Test results

The same 13 modules were run on the original code and on the final code, inside the eval container.

- **Original:** 128 failing in the same modules (32 + 96 in test_hospital_desk), plus 6 errors.
- **Final full run:** 306 tests; 129 failures, 6 errors. Six of those failures were new: test_hospital_desk tests that forbade any model call. I updated them as above and re-ran those six on their own, and all pass. That leaves 123 failures, all of which also fail on the original code.
- **No test that passed on the original code fails now.** I checked this by diffing test names.
- 5 previously failing test_hospital_desk tests now pass.
- 21 new tests pass.

## N. Remaining production blockers

- **No clinical sign-off** on the emergency rules, prompt or wording.
- **The demo runs an old build.** None of this is deployed.
- **The test suite is largely red** before any of this work, so it can't guard regressions well.
- **The model alone misses some emergencies** mixed with admin questions (16/20). The fixed rules cover the known phrasings only.
- **Latency:** 1.2 s median, 3.6 s p95 at the API on a CPU-only 3B model, before speech. There is no load test with concurrent callers, and MODEL_CONCURRENCY=1 means calls queue.
- **No per-stage tracing**, no real-audio evaluation, and no fresh unseen test set.
- **Fictional hospital and patients only.** No real-hospital integration, security review or data-protection review.

## How to reproduce

```
cd tests/remediation
VQEVAL_SECRET=<test secret> docker compose -f eval.compose.yaml up -d --build --wait api
docker exec vqeval-api-1 mkdir -p /eval && docker cp . vqeval-api-1:/eval
docker exec -w /app vqeval-api-1 python -B /eval/run_eval.py /eval/scenarios.json
docker exec -w /app -e PYTHONPATH=/app vqeval-api-1 python -B /eval/run_triage.py /eval/triage_holdout.json 2
docker compose -f eval.compose.yaml down        # tmpfs database, nothing persists
```
