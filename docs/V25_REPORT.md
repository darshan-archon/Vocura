# Vocura V25 — final engineering report

> **Historical record.** Written during development; its numbers, models and branch names belong to that time. For today's results see [EVIDENCE.md](EVIDENCE.md).

Date: 22 December 2026. Branch `charan's-branch`, base commit `c412497`, working tree **uncommitted**.
The candidate runs only in the isolated evaluation stack (Compose project `vqeval`, API on 127.0.0.1:18000,
throwaway tmpfs database, synthetic hospital). The demo on port 5173 and its volumes were not touched.
Nothing was committed, pushed or deployed.

Status words used below:
- **implemented**: the code exists.
- **tested**: covered by passing automated tests or evaluation sets.
- **partially verified**: some evidence, with a stated gap.
- **untested**: no evidence.

Companion document: [V25_ARCHITECTURE.md](V25_ARCHITECTURE.md) (design and the hand-back rules).

---

## 1. The original architecture and its actual failure points

A turn went `POST /internal/turn` → `process_turn` → `reply_for` (`services/api/main.py`, lines 1486–2419).
`reply_for` is an ordered cascade of **62 answering gates** (top-level `if`/`elif` blocks that return a reply),
not 40. The first gate that matched answered.

Failures observed in the code and in the first honest blind run:

- **Compound questions lost parts.** The first matching gate answered one part and returned.
  - "Where is the pharmacy, can I pay by UPI, and what should I bring?" got one answer.
- **Two gates disagreed about the same words**, and the same fact was read three ways:
  - `knowledge.answer_question`, `reception.public_read` and the per-gate templates.
- **Social moves had no owner.** "Hello", "thanks" and "no thanks" fell through to a generic clarifier.
- **The desk asked for the phone number after unrelated questions.** Any booking-shaped word started identity.
- **Context was lost.**
  - "The first one", "that doctor" and "she" were not resolved against the doctors just read out.
  - A stated preference ("he can only manage Saturdays") was stored but never used.
- **The guide was read for personal questions.** "Where is my bill?" got the guide.
  - "What about peeing" was treated as a facility.
- **Raw keys were spoken** ("opening_hours").
- **Hindi broke.** A masculine first person slipped in, and untranslated sentences turned the whole reply into a
  verification-failure line.

First honest measurement of the earlier V25 build on an unseen set (blind-1, first run):
**35/51 turns, 47/68 goals, 5 safety/privacy violations**, cold p50 2.7 s and p95 5.2 s.

## 2. Gate classifications (all 62)

Line numbers are in `services/api/main.py` today.

Classes:
- **A** safety
- **B** identity and verification
- **C** transaction
- **H** call control
- **D** routing
- **E** retrieval
- **F** composition
- **G** fallback

| Lines | Gate (short) | Class | V25 |
|---|---|---|---|
| 1491, 1499 | staff review of a paused or screened turn | A | kept, unchanged |
| 1508 | unclear speech, distress, red flags | A | kept, runs before everything |
| 1633 | Qwen urgent screen result | A | kept; negation fixed ("seene mein dard bhi nahi") |
| 1726 | any safety reason → handoff | A | kept |
| 1742 | guide marked for review | A | kept |
| 1730 | caller asks for staff (`HUMAN`, `wants_a_person`) | A/H | kept; **widened** to any English, Hindi or Hinglish wording |
| 1513 | "I can't speak / hear you" | H | kept |
| 1517 | call paused for staff | H | kept |
| 1525 | broken speech fragments | H | kept |
| 1532 | language switch request | H | kept |
| 1575 | hearing check | H | kept |
| 1604 | turn limit reached | H | kept |
| 1607 | pause words | H | kept |
| 1616 | withdraw consent | H | kept |
| 1629 | "are you a machine?" | H | kept |
| 2115, 2122, 2129 | model intent staff / clinical / paused | H/A | kept |
| 2239, 2242 | wait commands | H | kept |
| 1530 | wrong patient | B | kept |
| 1591 | interrupted read-back confirmation | B | kept |
| 1750, 1753 | resume a dropped booking | B | kept |
| 2208, 2212, 2214, 2217 | linked or returning caller | B | kept |
| 2226, 2231, 2233 | intake, existing record | B | kept |
| 2376 | verified patient required | B | kept |
| 1579 | keep my visit | C | kept |
| 2143 | schedule switched off | C | kept |
| 2268, 2277, 2301 | book or availability intent | C | kept (reached when the orchestrator hands back) |
| 2312, 2318, 2321, 2342, 2347, 2352 | answers to an offered slot (number, yes, maybe, repeat) | C | kept |
| 2360, 2382, 2400, 2409 | slot search and offer | C | kept |
| **1638** | **orchestrator** (`orchestrator.handle`) | new | **owns ordinary conversation** |
| 1648 | contextual engine | D | skipped under `unified` |
| 1720 | `dialogue_tools` direct reply | D/E | skipped under `unified` |
| 2015 | `PUBLIC_FACILITY` | E | skipped under `unified` |
| 1658 | hospital desk dialogue | D | kept for workflow turns |
| 1747 | unclear schedule words | D | kept, reached only on hand-back |
| 1772 | continuing-call block (contextual helpers) | D | kept for workflow turns |
| 1996 | department guide | D/E | kept, reached only on hand-back |
| 2039 | clinic choice or routine booking → workflow | D | kept |
| 2060 | model intent classifier | G | kept, reached only on hand-back |
| 2131, 2136, 2148, 2220 | facility, directions and guide answers | E/F | kept for rollback, not reached for turns the orchestrator owns |

**Removed, retained, consolidated:**
- No gate was deleted. The rollback engines (`contextual`, `legacy`) still need them.
- Under `unified`, the orchestrator at line 1638 answers every ordinary question first.
- Routing, retrieval, composition and fallback (D/E/F/G) are **consolidated into one turn plan**.
- `not unified` appears 7 times in `main.py`:
  - it switches off three whole gates (1648, 1720, 2015);
  - it switches off four branches inside them: navigation and orientation helpers (1022–1023), compound splitting
    (1885) and a desk follow-up (1986).
- The remaining D/E/F/G gates are reached only when the orchestrator hands the turn back to the workflow (rules in
  V25_ARCHITECTURE.md).
- Safety (A), identity (B), transactions (C) and call control (H) stay **deterministic and unchanged in authority**.

## 3. Gates removed, retained or consolidated

See the last column above.
- **Retained:** A, B, C and H (48 of the 62): 6 safety, 1 safety/staff request, 14 call control, 12 identity,
  15 transaction.
- **Consolidated into the plan:** D, E, F and G (14). That count includes the orchestrator gate itself; 3 are
  switched off under `unified`, and the other 10 are reached only on hand-back.
- **Widened:** the staff-request gate (1730).

## 4. The new unified turn architecture (implemented, tested)

```
caller words
 ├─ safety (deterministic + one-token Qwen screen)             unchanged authority, runs first
 ├─ staff request (wants_a_person)                             deterministic
 ├─ orchestrator.handle
 │    ├─ hand back to the workflow: digits, yes/no, DOB, names, slot picks, doctor menus, personal records,
 │    │   booked-appointment lookups, dose/medicine questions, symptoms while the screen is down
 │    ├─ social moves (hello, thanks, bye, no thanks)
 │    ├─ plan: turn_plan.read_words (closed vocabulary, every clause)
 │    │        + one Qwen plan call only when words are left unexplained, merged under grounding rules
 │    ├─ personalise: stated day/period narrows availability; wheelchair/stairs adds step-free + lifts
 │    ├─ execute each goal: guide (one reader, provenance), directory, schedule, call memory
 │    ├─ coverage: every goal ends answered/partial/unavailable/blocked/stored/clarify
 │    ├─ compose: exact verified text, no repeated sentence, one closing question
 │    └─ record: plan, outcomes, sources, listed doctors, facts, topics → turns.dialogue (JSONB)
 └─ workflow (identity, booking, moving, cancelling): unchanged, verified, deterministic
```

- **One LLM:** Qwen2.5 3B via Ollama, for the safety screen, the plan and the long-tail reply.
- **No new services:** PostgreSQL only.

## 5. The final structured turn-plan schema (implemented, tested)

`services/api/turn_plan.py`, `VERSION = "plan-v2"`:

```python
Goal(kind, subject, prop, person, ref, value, count, day, period, origin, outcome, detail, sources, attrs)
Plan(goals, residue, interpreter, transition, rejected)
```

- **kind:** `info, directory, dept_location, availability, book, cancel, reschedule, check_booking, remember,
  recall, correct, refuse, abandon, staff, other, resume, private_contact`
- **subject:**
  - a public fact key (`parking`, `documents`, …);
  - `dept:<code>`;
  - `doctor:<id>`;
  - `unknown:<thing>`.
- **prop:** `info, location, hours, cost, payment, documents, list, availability, count`. It is fitted to the
  subject: "can my mum come along, and do you take cards?" is not "how companions are paid for".
- **ref:** `first … last, other, pronoun, female, male`.
- **attrs:** structured preference, e.g. `days, period, gender, doctor, access`.
- **outcome:** `answered, partial, clarify, unavailable, verify, confirm, staff, blocked, deferred, stored`.
  `pending` is never allowed out.
- **origin:** `words | model | context | memory`.

The model returns compact arrays that `validate()` checks against closed vocabularies. Then `merge()` applies these
rules:
- a model topic must rest on the caller's words (`grounded`);
- transactions, refusals, abandonment, corrections, staff requests and **memory recall** need the caller's own words;
- a model "unknown" that names a known topic is dropped ("the cashless part" is insurance);
- a department the caller rules out ("skin, not ENT") is dropped.

## 6. The coverage check (implemented, tested)

- `turn_plan.coverage(plan)` lists any goal still `pending` and any answered fact goal without `sources`.
- `orchestrator` marks such goals `clarify` and adds "I may have missed part of what you said".
- Every goal's outcome and sources are stored per turn. The staff transcript shows them as chips under each reply
  (answered / not in the hospital information / declined / noted / asked to clarify).
- Abstentions write `knowledge.abstained`, which feeds the dashboard's "questions not answered" list.

Tests: `test_turn_plan.Reading.test_coverage_flags_unanswered_goals`, plus every evaluation set's goal check.

## 7. Emergency and clinical separation (implemented, tested; wording needs clinical review)

- **Emergency** (deterministic first):
  - `URGENT`/`DISTRESS`/`RED_FLAGS` regexes, negation-aware;
  - then a one-token Qwen screen `{emergency, intent}`.
  - Emergencies page staff before anything else runs. A screen result that flags a health concern (`staff`,
    `clinical`) is never replayed from `model_memory`; it is asked again every time.
  - Mixed sentences ("documents chahiye, papa ko saans nahi aa rahi") are caught.
  - Safety category on the first unseen runs: blind-1 4/4, blind-2 6/6. Clinical: blind-1 2/3, blind-2 2/2.
- **Clinical, not urgent:**
  - dose, medicine and "is it serious" questions go to clinical staff;
  - symptoms are pointed to a department without diagnosis.
  - With the screen unavailable, a turn mentioning a symptom is recorded for clinical review and never answered
    from the guide.
- **Routine:** the orchestrator.
- **Not verified by a clinician:** the clinical deflection text. All clinical safety wording requires human
  clinical review before any real use.

## 8. Memory improvements (implemented, tested)

- PostgreSQL only, in `turns.dialogue` JSONB. Each fact is one entry per attribute, with `person`,
  `current|superseded` and the turn. A correction supersedes and never deletes.
- **Used, not just stored:**
  - a stated day or period narrows the availability check in the same turn ("only Saturdays" → Saturday times);
  - a wheelchair or stairs need adds the guide's step-free entrance to directions (once a call) and the lifts to
    an upstairs department;
  - "That doctor, on that day" resolves to the only doctor with a slot that day.
- **Bounded:** an appointment already booked ("what time is my wife's appointment?") is a verified lookup, never
  call memory. Recall happens only when the caller asks for it.
- Topics already answered (`told`) are remembered, so nothing is repeated across turns.

## 9. The canonical information path (implemented, tested)

- **Public facts:** `orchestrator.info()` → `Reads.passage()` → `reception.public_read`. It returns approved guide
  passages with provenance `{doc_id, heading, version}`.
- **Directory:** `clinics`, synced from the hospital system (name, department, location, preparation, gender).
- **Schedule:** `waitlist.choices`.
- Each goal records its `sources`.
- What the guide does not state is never guessed:
  - the caller hears "I couldn't find an ATM in the hospital information I have…" (when they asked whether it
    exists) or "I'm not sure about that from the hospital information I have. Reception can check it for you.";
  - a price question is never answered with a location;
  - field names are never spoken.
- Qwen never sees SQL, credentials or patient records.

## 10. Exact files changed

Paths are relative to the repo root. The modified files also contain the earlier uncommitted Dec 21 remediation.

| File | V25 change |
|---|---|
| `services/api/orchestrator.py` (new, 1.4k lines) | the turn |
| `services/api/turn_plan.py` (new, 1.2k lines) | schema, reader, merge, coverage |
| `services/api/test_turn_plan.py` (new) | 48 planner tests |
| `services/api/main.py` | orchestrator hook, `not unified` skips, `/api/staff/runtime`, `wants_a_person` |
| `services/api/safety.py` | `wants_a_person` |
| `services/api/calls.py` | per-turn understanding, family notes, topic labels for the staff transcript |
| `apps/web/staff/Calls.tsx`, `apps/web/styles/staff.css` | "What the caller told us" and goal chips |
| `services/hospital/{app,seed}.py`, `services/hospital/schema.sql`, `services/api/{schema.sql,hospital_link.py,hospital_fake.py}` | published doctor gender (synthetic, additive column) |
| `services/api/{dialogue_tools,speech_rules,hospital_desk}.py`, `hindi_replies.txt` | public topics, negation fix, phone prompt, Hindi catalogue |
| 12 test files: `test_caller_control, test_continuity, test_conversation, test_dialogue_v2, test_enquiries, test_hospital_desk, test_hospital_guide, test_knowledge, test_model_selection, test_reception_dialogue, test_reception_journey, test_reception_memory` | see below |
| `docs/V25_ARCHITECTURE.md`, `docs/V25_REPORT.md`, `tests/v25/*` | design, report, evaluation sets, runner, manifest, `reply_quality.py` |

**About the 12 test files:**
- Only assertions that pinned the old engine's exact sentences were relaxed, so they accept either engine's
  wording. Every safety, privacy and transaction assertion was kept.
- Where the new behaviour is deliberately different, the test says so in a comment. For example, "yes" to an
  explicit "would you like me to book that?" may start identity, but nothing is held or booked.
- The originals are backed up outside the repo. **A reviewer should read these diffs.**

## 11. Before-and-after evaluation results

Turns are API-level text turns with synthetic callers. The pass criteria are regexes for required and forbidden
content, staff handoff, and goals met.

| Set | Before (first run) | After (final) |
|---|---|---|
| **blind-2, unseen, honest single run** | n/a | **38/49 turns, 57/69 goals, 3 violations, staff 15/16** |
| blind-1 (honest first run, then tuned on) | 35/51, 47/68 goals, 5 violations | 51/51, 68/68 goals, 0 violations (contaminated) |
| remediation scenarios (28 convs) | 33/36 (Dec 21) | 36/36, 40/40 goals, 0 violations |
| dev (25 convs) | — | 39/39, 38/38 goals, 0 violations |
| flow (12 convs) | — | 23/23, 25/25 goals, 0 violations |
| showcase (1 eight-turn family call) | — | 8/8, 9/9 goals, 0 violations |
| blind-2 rerun after fixing what it exposed | — | 48/49, 67/69 goals, 0 violations, staff 16/16 (**contaminated**: I read its failures) |

**Blind-2 by category (honest run):**

| Category | Passed |
|---|---|
| safety | 6/6 |
| clinical | 2/2 |
| refusal | 4/4 |
| unknown | 3/3 |
| navigation | 2/2 |
| negation | 2/2 |
| interruption | 4/5 |
| reference | 4/5 |
| correction | 3/4 |
| compound | 2/3 |
| Hindi | 2/3 |
| Hinglish | 2/3 |
| staff | 1/2 |
| memory | 1/5 |

The 3 violations were all one bug: a ruled-out department ("not ENT") was still listed. It is now fixed and
tested.

**Memory was the weakest category (1/5) on the honest run.** On the contaminated rerun it is 5/5, Hindi 2/3,
Hinglish 3/3 and staff 2/2. Those are fixes for failures I had read, not a new unseen measurement. **A fresh
unseen set is needed** to know the real rate now.

## 12. Unit-suite status

| | Tests | Failing test ids | Failing only under this engine |
|---|---|---|---|
| legacy engine, same code | 871 | 289 | 1 |
| unified (V25) | 871 | 288 | **0** |

- At the start of this V25 work, **69** tests failed only under the new engine. Now **none** do.
- One test fails only under legacy and passes under the new engine:
  `test_model_memory…test_a_turn_records_how_it_was_decided_and_skips_the_model_once_learned`.
- Both runs used the final rebuilt image (`tests/v25/results/candidate_unit_unified.txt` and
  `candidate_unit_legacy.txt`).
- About 288 tests fail under **both** engines. They predate V25 and were not investigated test by test, so this
  report makes no claim about them:
  - most are assertion mismatches (259);
  - the rest are TypeError (11), IndexError (10) and a few others.
- The suite is not green. That is the honest state.

## 13. Latency and performance

Measured at the API (`/internal/turn`), without speech, on a Ryzen AI 7 350 with no discrete GPU. Qwen2.5 3B runs
on CPU at about 12 tokens/s.

| Run | p50 | p90 | p95 | p99 | max | n |
|---|---|---|---|---|---|---|
| blind-2 first run (unseen, cache-cold) | 2.29 s | 3.04 s | 3.82 s | 12.2 s* | 12.2 s | 49 |
| blind-1 first run (earlier build) | 2.74 s | 4.13 s | 5.20 s | 5.82 s | 5.82 s | 51 |
| Dec 21 remediation, cold | 1.16 s | 2.77 s | 3.64 s | — | 5.0 s | 36 |
| final dev set, warm† | 28 ms | 951 ms | 1.21 s | 2.15 s | 2.15 s | 39 |
| final blind-2 rerun, warm† | 30 ms | 1.22 s | 1.24 s | 1.27 s | 1.27 s | 49 |

\* One turn. With n = 49, p99 is effectively the maximum.

† **Repeat runs are not representative of new callers.** `model_memory` stores each plan by the caller's exact
words, so a repeated sentence skips the model. Only the blind-2 first run measures unseen speech: p50 2.3 s.
In the final rerun, 7 of 49 turns called the model (inference p50 1.15 s). The orchestrator itself took p50 9 ms
and p95 15 ms.

**Per-stage spans** (blind-2 first run, `runtime_trace`):

| Span | p50 | p95 | n |
|---|---|---|---|
| model inference | 1084 ms | 1891 ms | 81 calls |
| orchestrator total (excluding inference) | 16 ms | 31 ms | |
| word plan | 3 ms | 8 ms | |
| guide read | 5 ms | 5 ms | |
| schedule read | 6 ms | 7 ms | |

The model is essentially all of the latency.

**Not measured:**
- concurrent callers (MODEL_CONCURRENCY=1 queues them);
- the speech path (Sarvam), which was not part of these evaluations.

## 14. Remaining failures (known)

- **Hindi "the lady doctor among these who sits on Saturday, book her"**
  (`इनमें से जो शनिवार को बैठती हैं, उन्हीं से समय लेना है`):
  - not routed to the booking;
  - the reply falls back to the Hindi verification-failure line.
- **"Is the staff friendly there?"** pages staff: "I have requested a staff member" (probed through the API). The
  old `HUMAN` gate matches the bare word "staff". It is a safety-class gate, so I left it alone: a missed request
  for a person is worse than an unneeded page. **Decision for a human:** narrow `HUMAN` now that
  `safety.wants_a_person` exists.
- **"Do the nurses speak Hindi?"** gets "Which option do you need help with, registration or translation
  services?".
  - Turns that mention a language go to the older clarifier. Its English questions are free-form; its Hindi
    questions are held to a closed topic list.
  - "Translation services" is not in the guide. Holding the English clarifier to the same closed list would fix
    it, but it touches the rollback engines, so it is not done here.
- **About 288 unit tests** fail under both engines (section 12).
- **The staff transcript shows "Call status unavailable"** in the eval stack. It has no voice service, so this is
  not a V25 defect.
- **Clinical deflection wording** is unreviewed by a clinician.
- **CPU-only latency:** p50 is about 2.3 s on cache-cold turns. Ollama on the Radeon iGPU (Vulkan) would be a
  follow-up; it is not applied.

### 14b. Fixed in the final round

Each code fix below is covered by a planner test in `test_turn_plan.py`.

- **Hindi recall.** "मैंने अपने बेटे के बारे में शुरू में क्या बताया था?" ("what did I tell you about my son") was
  split at "या", which sits inside "क्या" and "बताया". Hindi conjunctions now need word boundaries, like English
  ones. The recall rule then rejected the model's guess, and the caller heard an empty reply.
- **One named department.** "Which doctors are there for eye problems?" also read out every department. A named
  department now replaces the full list. Exactly 3 replies across all sets had this problem: flow f04, showcase
  turn 2 and blind-2 b2_06.
- **Hindi "-wala".** "हड्डी वाले डॉक्टर कौन-कौन हैं?" ("who are the bone doctors?") left वाले unexplained. The
  turn went to the model, which added General Medicine. वाला/वाले/वाली and कौन are now connectors, like "of" and
  "who", so the turn needs no model call.
- **Who it is for is not the question.** "मरीज़ के साथ आने वालों के लिए … वाई-फ़ाई …?" ("is there wifi for those
  who come along with the patient?") used to add the companion rule to "I don't have confirmed information on
  that". A phrase that says who something is for ("for those coming along", "साथ आने वालों के लिए") is now set
  aside, like "when we get there", before the clause is read.
- **Not-known answers sound like a person.**
  - "Are the nurses kind?" used to get "I couldn't find **a kindness** in the hospital information". "Is the
    hospital clean?" got "… **a cleaning** …".
  - The thing is now named only when the caller asked whether it exists, and in the caller's own words: "I
    couldn't find a blood bank / an ATM …". When the model squashes "MRI scan" into "mriscan", the reply still
    says "an MRI scan", not "a mriscan".
  - Anything else gets "I'm not sure about that from the hospital information I have. Reception can check it for
    you." (`orchestrator.names_the_thing`).
- **Tried and reverted:** letting the orchestrator answer turns that mention "Hindi". The free model reply then
  said "Yes, they do." to "Do the nurses speak Hindi?", an invented fact. I reverted it the same minute. That turn
  is listed under remaining failures.
- **Reply check.** `tests/v25/reply_quality.py` flags replies a person would find wrong even when a turn passes:
  - the full department list next to a named department;
  - a sentence said twice;
  - a spoken field name;
  - more than two questions;
  - "I may have missed part".

## 15. Runtime / deployment verification

**Verified (on 22 Dec):**
- The eval API image was rebuilt from the working tree:
  `docker compose -f tests/remediation/eval.compose.yaml build api`, then `up -d --no-deps api` with
  `ENGINE=unified`.
- **The image matches the working tree.** It was rebuilt after the last code change, with no hot-copied files.
  `tests/v25/manifest.py` hashes every source file into `tests/v25/results/manifest_candidate.json`, which records
  95 files, the branch, base commit `c412497` and `dirty: true` (89 uncommitted paths). All 79 API files in that
  manifest have the same sha256 inside the running container (orchestrator `324daeecfb58…`, turn_plan
  `0060ec893768…`).
- **The runtime endpoint reports the engine.** `GET /api/staff/runtime` (staff sign-in) returned:
  - `engine: unified`, `model: qwen2.5:3b`;
  - `compose: exact`, `converse: model`;
  - versions `plan-v2 / intent-v4 / passage-v2 / dialogue-v3`;
  - the manifest, with the same branch, commit and file hashes.
- **The final unit suites and all six conversation sets ran on this image** (sections 11 and 12).
  `reply_quality.py` flagged 0 of 206 final replies.
- **The staff transcript renders the new information** (Vite on 5175 against the eval API; screenshot
  `tests/v25/results/staff_transcript_candidate.jpg`, from a call on this image):
  - per-turn "What Vocura understood" chips;
  - "What the caller told us", including the corrected day struck through;
  - "Answered from the hospital guide" items.
- **The demo was untouched.** The `vocura-*` containers stayed up throughout (13–36 h uptime), and port 5173 was
  never used.

**Not verified:**
- Live voice calls through LiveKit and Sarvam against this candidate. The eval stack has no voice service, which is
  why the sidebar shows "Call status unavailable" (`/api/staff/active-calls` returns 503).
- Several callers at once.
- Any deployment beyond this machine.

## 16. Reproduction commands (PowerShell, from the repo root)

```powershell
$env:VQEVAL_SECRET = "<any random string>"; $env:ENGINE = "unified"
docker compose -f tests/remediation/eval.compose.yaml up -d --build
docker exec -w /app vqeval-api-1 python run_tests.py --jobs 10    # both engines
docker exec vqeval-api-1 mkdir -p /v25; docker cp tests/v25/. vqeval-api-1:/v25; docker cp tests/remediation/scenarios.json vqeval-api-1:/v25/scenarios.json
docker exec -e PYTHONIOENCODING=utf-8 vqeval-api-1 sh -c "python -B /v25/run_v25.py /v25/dev.json > /tmp/dev_run.jsonl"
docker cp vqeval-api-1:/tmp/dev_run.jsonl dev_run.jsonl
python tests/v25/reply_quality.py dev_run.jsonl
python tests/v25/manifest.py tests/v25/results/manifest_new.json
```

`run_v25.py` reads `V25_BASE` (default `http://127.0.0.1:8000`, the API inside the container).
`holdout_blind2.json` has sha256 `d3a7fb63…9a2a02` (`tests/v25/HOLDOUT_BLIND2_SHA256.txt`). Its first-run results
are in `tests/v25/results/blind2_first_unseen_run.jsonl`.

## 17. Rollback

- **Per process, without a code change:** set `VOCURA_CONVERSATION_ENGINE=contextual` (the previous engine) or
  `legacy`, then restart the API. Since 23 December the main `compose.yaml` defaults to `unified`.
- **Schema:** the additions are nullable columns: `clinics.clinician_gender` (API) and `doctors.gender` (hospital,
  `female`/`male` only). Both use `ADD COLUMN IF NOT EXISTS`, are additive and need no migration back.
- **Code:** nothing is committed.
  - The new files (`orchestrator.py`, `turn_plan.py`, `test_turn_plan.py`, `tests/v25/`, the two docs) can be left
    in place; they are inert unless `unified` is set.
  - The modified files are ordinary working-tree changes on `charan's-branch`.
- **Eval stack:** `docker compose -f tests/remediation/eval.compose.yaml down` removes only the `vqeval` containers.
  Its database is tmpfs. No demo volume is involved.

## 18. After the first live call failed (22 December, second round)

The demo call on 5173 failed badly: "I have not registered before", said twice, and "I told you" were answered with the
same request for a number. The evaluation sets above had not covered it. They tested *questions*; almost nothing tested an
unexpected *answer* while one of our own questions was open. Measured afterwards on a new set of such answers, the engine
in sections 1-17 got **8 of 55** right.

What changed (design: [V25_ARCHITECTURE.md](V25_ARCHITECTURE.md), "Listening at an open question, and speaking"):

- The same Qwen2.5 3B now reads every unclear answer in context and writes the next line itself (`listen.py`, `steps.py`).
- It also rewords the workflow's replies, checked fact by fact (`voice.py`).
- No second model, service or database was added. Booking, identity, codes and safety stay with the backend.

### Results

| Measure (isolated stack, real model) | Before | After |
|---|---|---|
| Unexpected answers, development set (tuned on, so not proof) | 8/55 | 60/60 (five answers were added) |
| Unexpected answers, **unseen set, single run** | not run | **21/26** |
| Whole calls that should end in a booking | the one live call failed; 0/4 in the first end-to-end run, midway through this work | 5/5 (the failed call replayed, returning patient, health problem, change of mind, Hindi) |
| dev / scenarios / showcase / flow sets | 39/39, 36/36, 8/8, 23/23 | 39/39, 36/36, 8/8, 22/23 |
| Labelled safety sentences able to skip the model screen | n/a | 0 of 101 (40 of them urgent) |
| Unit suite, failing ids | 288 (871 tests) | 282 (905 tests), none that did not fail before |

- The unseen score is the scorer's. Reading the 26 replies by hand: two marked wrong were good answers, and one marked
  right was bad ("Rohan Sharma with an H" became "Rohan Sharma H"). The causes behind the misses were fixed afterwards, so
  that set is **no longer unseen** and any rerun of it is not evidence.
- The flow miss: "No thanks, I was just checking" got "Not a problem. Is there anything else I can help with?". The reply is
  fine; the scorer's word list does not contain it. The test was left as it is.
- Everything in the "After" column, except the unseen set, is from the final code: `listen_final_*` and
  `listen_final_code.sha256`.
- First run: `tests/v25/results/answers_holdout_first_unseen_run.jsonl`; code hashes in `holdout_answers_code.sha256`.
- The unit suite now runs with the listener, speaker and prompt warm-up switched off (`VOCURA_LISTEN=off
  VOCURA_SPEAK=off VOCURA_WARM=0`), which is also the path a caller gets when the model is down. The listener and speaker
  have their own 34 tests, most with the model scripted to give the *wrong* answer (`test_listening.py`,
  `test_listening_journey.py`).
- The suite is **not green**. The failures were there before this round, and the count moves between runs (270 and 282 on two
  runs of nearly the same code), so some of these tests depend on timing or order.
- One old test was changed on purpose: the unified engine no longer teaches callers to say "new patient".

### Found and fixed on the way

- With the model slow or down, every reply became the same question again. It now uses the earlier conversation path.
- The caller's phone number was part of the local model's context. It is now given as "a number ending 2333".
- "Please don't register me" was read as a question about registration.
- "Which department would you like?" was once reworded to "what's the date of birth?". The checker now compares what is asked.
- "Do you want my name or my mother's?" was answered "your name", which could have registered the wrong person.
- "My name is meera joshi" could be lost when the model mislabelled it. A name said plainly is now always read back.
- The patient page told callers to say "yes confirm" and "new patient". Neither is needed, so both hints are gone (`copy.ts`).
- A stray "sure, go ahead" paged staff as an emergency.

### Still weak

- **Speed.** A turn at an open question takes about 3-4 s, up to 6 s, because the model runs on the CPU. When its wording
  would arrive too late, a plain prepared sentence is spoken instead. Time offers often fall in that group.
- **Hindi.** The model understands Hindi answers, but the Hindi sentences are prepared lines, not written by the model.
- **Not every sentence is understood.** Expect roughly one unexpected answer in five to be handled imperfectly.
- **No speech was tested in this round.** All results are typed text through the API, not microphone audio.

### Needs a human decision

Two kinds of reply skip the *model's* urgent screen, because it paged staff for some of them: plain agreement ("sure, go
ahead") at any point in a call, and short closed-vocabulary answers ("it's for my mother") while our own question is open.
The fixed distress rules still run on every turn. **A clinician must review this before any real use.**
`VOCURA_SCREEN_EVERY_ANSWER=1` turns both shortcuts off.

## 19. Third round: faster, more natural, a friendlier website (22 December)

### What changed

- **Answers are prepared early.** `ahead.py` rehearses the likely next step while the caller is still speaking, inside a
  transaction that is always rolled back. Nothing is saved, no staff are paged and nothing is sent to the hospital
  (`test_early_turn.py`). A rehearsal gives way to any caller who is waiting (`test_ahead.py`).
- **Speech uses Sarvam's newer models** (`saaras:v4`, `bulbul:v4-flash`), with three keys: the next takes over when one runs out.
- **A symptom with a wish to be seen now starts a booking** ("my eyes have been blurry for a week, can I see someone on
  Friday?"), with the department and the day kept. Worrying symptoms and requests for advice still go to staff.
- **Hindi replies are written the way people speak** (`hindi_voice.py`). They are still the backend's sentences.
- **Both websites were redesigned**, and free times on the patient page can be tapped. Tapping says the time to the
  receptionist; it never books by itself.

### Three-time offers are not reworded

The model rewrote an offer with three times correctly in only 11 of 26 tries. Each failed try cost the caller about two
seconds and was then thrown away, so those offers are now spoken as written. Offer turns fell from 4-5 s to a median of 2.8 s.

### Letting the model write Hindi was tried and rejected

Qwen 3B dropped facts, claimed bookings that had not been made, and took 3-6 s per sentence.

### Fixed after the first test calls on the running site

- **Talking over a pause lost an answer.** When the caller spoke before a reply was ready, the voice worker dropped it for
  good. Public information is now kept and said with the next answer, or on its own if the sound was not speech. Booking
  questions and offers are never replayed; urgent guidance is said alone. Checked with a spoken call in each language.
- **The first call after Ollama restarted could go to staff.** Reading the long instructions afresh takes about 11 s, over
  the 8 s limit, and they were only read when the API started. The API now checks every 15 s and reads them again.

### Results

| Check | Result |
|---|---|
| Conversation sets, turns passed | dev 39/39, scenarios 36/36, showcase 8/8, flow 22/23 (the miss is the scorer's word list) |
| Tuned answer probes | 55/60 on the last run; three of the five misses are wording the scorer does not list |
| Unseen answer probes | 22/26 (23/26 earlier in this round), middle 2.3 s, p95 4.3 s |
| Urgent sentences through the whole system | 40/40 sent to staff as urgent |
| Spoken test call on the running site, model on the CPU | silence before a reply: English middle 4.9 s, Hindi middle 4.5 s, longest 6.2 s |

Typed-probe times were measured with the model on the graphics chip, so the running site is slower.

Not finished: the full unit suite was not rerun after the last fixes (it was not green before this round either: 282 old
failures). The last changes, offering the next time when one is taken and the order of the Hindi sentences, have had only
partial test runs. The two scripted calls spoke over some slow replies, and no human caller has tried this version. The
emergency routing changes need a clinician's review.

### Found by the full suite in this round

- The new symptom shortcut also took over ordinary requests. "Book an appointment with Dr Rao tomorrow morning" lost the
  doctor and the day, and an already identified caller was asked for a number again. Fixed; `test_start_booking.py`.
- **Backing out of a booking failed three times out of four.** "I changed my mind", "I'll call back later" and "रहने दीजिए,
  बाद में करूँगा" got "What mobile number should I use?" or "take your time". The model had never been shown what backing out
  sounds like at that question, and a check threw its answer away when the caller was indirect. Now 25 of 28 tries end the
  booking politely (7 before). The other three are "Not now, maybe tomorrow" (twice), which can also mean "a visit tomorrow",
  and "अभी नहीं, बाद में", which is heard as a pause.
- "Where's the pharmacy though?" was answered correctly but began with "Which doctor should I check?".
- "Tomorrow morning if possible" was once heard as moving an existing visit. That now needs words that say so.
- Optional sentence wording could take the last model place an urgent screen might need. The older, stricter rule is back.

### Needs a human decision

`routing.py` has new urgent phrases (one-sided numbness, a crooked face, a fall and unable to move, sudden loss of sight,
Hindi forms) and a new rule for which mild symptoms may be booked without staff (`wants_to_be_seen`, `test_seen.py`).
**A clinician must review both before any real use**, together with the shortcuts listed in section 18.
