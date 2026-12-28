# V25 — one conversation orchestrator

Status: this is the engine Vocura runs, and the default in `compose.yaml`. It is tested in the isolated evaluation stack
(`tests/remediation/eval.compose.yaml`, project `vqeval`, API on 127.0.0.1:18000) before the running site is updated.

Switch: `VOCURA_CONVERSATION_ENGINE=unified`. Rollback: `VOCURA_CONVERSATION_ENGINE=contextual` (the previous
engine) or `legacy`. No schema change is destructive; the two new columns are additive and nullable.

## Why

Before V25 a turn went through `reply_for`, a cascade of about forty regex gates, two interpreters and several
prompts. The first gate that matched answered, so a compound question lost its later parts, two gates could
disagree about the same words, and the same fact was read three different ways. Social moves (hello, thanks,
"no thanks") had no owner and fell through to a generic clarifier ("Can you clarify if you need help with
registration…?"), and the desk re-asked for a phone number after unrelated questions.

## The turn, in order

```
caller words
  │
  ├─ 1 safety (deterministic, unchanged): urgent words, negation-aware ("seene mein dard bhi nahi"), distress,
  │    the one-token Qwen screen {emergency, intent: urgent | clinical | book | other}. Emergencies page staff
  │    before anything else runs. Never cached. Asking for a person in any wording ("a real person", "kisi
  │    insaan se baat karao", "स्टाफ वाले से बात करनी है, मशीन से नहीं") goes to staff, deterministically
  │    (`safety.wants_a_person`), before the orchestrator.
  ├─ 2 workflow protection: digits, yes/no, dates of birth, codes and slot offers go to the verified workflow.
  ├─ 3 social: greeting, how-are-you, thanks, goodbye, "no thanks", "never mind, later" → a person's answer,
  │    varied, never the same line twice in a row; stops a paused booking when the caller leaves it.
  ├─ 4 plan: turn_plan.read_words (closed vocabulary, every clause) + Qwen plan (compact arrays, ~1 s) only when
  │    words are left unexplained. Model goals must be grounded in the caller's words; the model may not start
  │    a transaction, a refusal, an abandonment or change who a request is for.
  ├─ 4b listen: a day or time the patient can manage narrows the availability check in the same turn; a
  │    wheelchair or stairs need adds the guide's step-free entrance to directions (once a call) and the lifts to
  │    an upstairs department; "that doctor, that day" is the only one with a time that day; a department the
  │    caller rules out ("skin, not ENT") is dropped; a booked appointment is a verified lookup, never memory.
  ├─ 5 execute each goal: public facts through one reader (reception.public_read, with provenance), the
  │    directory (published doctors, departments, gender), the schedule (waitlist.choices), call memory.
  ├─ 6 coverage: every goal ends answered / partial / unavailable / blocked / stored / clarify. Nothing is
  │    silently dropped; an unresolved goal produces an explicit "I missed part of that".
  ├─ 7 compose: exact text from verified facts, joined into one spoken reply with pronouns, empathy only when a
  │    symptom is described, one booking reminder, offers that follow from the answer. A sentence whose words
  │    were all said already in the reply is dropped (two guide passages often share one).
  ├─ 8 long tail: a turn nothing above can place is answered by Qwen in its own words under a policy that admits
  │    no facts, prices, names, numbers, promises or medical advice; a reply breaking it is replaced.
  └─ 9 record: dialogue_state (plan, outcomes, sources, listed doctors, family facts) → turns.dialogue (JSONB).
```

What stays deterministic, by design: safety (A), identity and verification (B), transactions — booking,
moving, cancelling, slot holds (C). Qwen never sees SQL, credentials or patient records.

### Where the orchestrator hands the turn back to the verified workflow

The orchestrator answers questions; the workflow owns anything that changes or identifies. It returns `None`
(the workflow answers) for:

- an answer to the workflow's own question: digits, yes/no, a date of birth, a name, a slot choice, a department or
  doctor named after verification ("Dr Iyer"), a pick from the workflow's doctor menu ("earliest", "the second
  doctor"), "book the second one" right after times were read out, "I am a new patient";
- "what is this information used for?" while details are being collected (the workflow explains why it asks);
- the caller's own bill, report, token or queue position: personal records, never the public guide;
- a plain booking request ("I need to see Dr Rao", "eye clinic tomorrow morning") — the workflow asks for the
  number; a department said on its own after "which department?" is a directory question instead;
- dose, medicine and "is it serious" questions (clinical staff), and an unresolved complaint or misheard
  department (the department guide's fuzzy matcher);
- with the safety screen unavailable, anything that mentions a symptom, or that the closed vocabulary cannot
  fully account for.

When the caller declines to give the number, the identity draft ends as *declined* (the phone keypad is turned off);
"okay, here's my number" later starts it again.

### What the caller hears when something is not known

"I couldn't confirm the opening hours of the canteen from the hospital information I have, but reception can check
it for you." Every such turn writes `knowledge.abstained` (the staff screen's *asked but not in the guide* list).
A price question is never answered with where the place is. An unknown thing is named only when the caller asked
whether it exists, and only in the caller's own words ("Do you guys have an MRI scan?" → "I couldn't find an MRI
scan in the hospital information I have"). A question about a quality ("are the nurses kind?"), a field name or a
function word gets the plain answer: "I'm not sure about that from the hospital information I have. Reception can
check it for you." (`orchestrator.names_the_thing`).

## Gates

| Class | Examples | V25 |
|---|---|---|
| A safety | URGENT, DISTRESS, mixed urgent, clinical screen, red flags | kept, run first; negation fixed |
| B auth | phone, DOB, code, who-is-the-patient, return sessions | kept in the workflow |
| C transaction | book, move, cancel, offer, hold, confirm | kept in the workflow |
| D routing | navigation/orientation prompts, DISPENSARY, closed_plan | retired under `unified` (plan owns them) |
| E retrieval | public_set/closed_lookup, PUBLIC_FACILITY, compound splitter | retired under `unified` (one reader) |
| F composition | per-gate reply templates | replaced by the orchestrator's composer |
| G fallback | "I'm not sure what you meant", model clarifier | social layer + checked Qwen reply |

Retired gates are skipped with `not unified` in `main.py` (lines near 1007, 1633, 1705, 1870, 1971, 2000), so the
rollback engines still run them unchanged.

## Memory (PostgreSQL only)

Per call, in `turns.dialogue`:
- `facts`: what the caller said about family members, one row per attribute
  `{p: person, a: day|period|gender|doctor|access|note, v, s: "caller", st: current|superseded, t: turn}`.
  A correction supersedes, never deletes. A preference never identifies anyone and never authorises anything.
- `listed` / `plan_last`: doctors just presented and the last availability question, for "the first one",
  "the other doctor", "the lady doctor among them".
- "Which doctor did we book?" goes to the verified workflow (`check_booking`), never to call memory.

## Listening at an open question, and speaking (added after the first live test failed)

The first live call on this engine went badly. The caller said "I have not registered before" twice and "I told
you", and was asked for the same number again. The reason: while one of our own questions was open, the turn went
straight to the workflow's plain readers, which know digits, names and yes/no, and everything else fell through to
a fixed line. Two parts now use the same Qwen model there. No second model was added.

- **`listen.py` + `steps.py`: what did they mean?** When a question is open (number, name, date of birth,
  department, doctor, offered time, ...) and the plain readers cannot take the answer, Qwen picks one meaning from a
  closed list and writes the next line itself.
  - Its line is spoken only if it claims nothing (`safe_line`), stays on the open question (`on_step`) and does not
    repeat what was just said (`said_again`). Otherwise a plain line for that meaning is used.
  - The meaning never acts by itself. It becomes a command the verified workflow already understands. A booking needs
    the model's "yes" **and** a plain agreement in the caller's own words (`agrees`).
  - "Actually I want to cancel my other visit" starts that workflow from its beginning, with its own identity checks.
    The change itself is never inferred: the exact change is read out again and needs its own yes.
  - If the model is slow, busy or down, the turn goes to the earlier conversation path. It does not repeat the question.
- **`voice.py`: how do we say it?** After the turn is saved, Qwen rewords the workflow's reply. `faithful` compares the
  two and refuses any change in numbers, names, days, negation or claims, any added content word and any dropped fact.
  - Never reworded: emergencies, handoffs, confirmed, moved or cancelled visits, codes, and number or name readbacks.
  - If the words cannot arrive in time, or are refused, a plain natural version of the same reply is spoken.
- **Hindi.** The model chooses the meaning, but the Hindi sentences are checked lines. Qwen2.5 3B does not write
  Hindi well enough to speak to a patient unchecked.

- **Privacy.** The caller's phone number is not given to the listener. It sees "a number ending 2333", and any digits in
  what the caller just said are masked. Reading a number or name back is done by the backend, never by the model.

**Needs clinical review.** Two kinds of reply skip the *model's* urgent screen (`steps.skips_screen`), because that screen
paged staff for some of them: plain agreement ("sure, go ahead") at any point, and, while our own question is open, a reply
made only of a short closed word list ("I have not registered before", "it's for my mother"). The fixed distress rules
still run first on every turn. `VOCURA_SCREEN_EVERY_ANSWER=1` switches both shortcuts off.

| Setting | Default | Meaning |
|---|---|---|
| `VOCURA_LISTEN` | `model` | `off`: no listener; an unclear answer goes to the earlier conversation path |
| `VOCURA_SPEAK` | `model` | `draft`: plain natural lines only; `off`: the workflow's raw text (its unit tests) |
| `VOCURA_SPEAK_SECONDS` | `4.5` | longest wait for the wording |
| `VOCURA_SPEAK_BY_SECONDS` | `6` | the whole turn, after which the plain line is spoken |
| `VOCURA_CHARS_PER_SECOND` | `52` | how fast this machine writes; a longer reply is not attempted |
| `VOCURA_SCREEN_EVERY_ANSWER` | `0` | `1`: the model screens every reply, with no shortcut |
| `VOCURA_WARM` | on | `0`: do not load the prompts into the model at startup (used by the tests) |

## Answering sooner, sounding natural (third round)

- **`ahead.py`: work while the caller is still finishing.** The words are usually known about half a second before the pause
  that ends a turn is over. The voice worker sends them to `/internal/think` and the turn is rehearsed: the ordinary turn, in
  a transaction that is always rolled back, with the hospital link limited to public reading. Only the model's answers to
  exact questions are kept, in memory, for that call, for a few seconds. The real turn runs from the beginning with its own
  safety screen and uses one of those answers only if it asks the same question. `model_gate.Places` lets a waiting caller
  push rehearsals aside. `VOCURA_THINK_AHEAD=off` switches it off.
- **Two questions at once.** A free sentence needs the safety screen and the answer. They now run side by side
  (`MODEL_CONCURRENCY=2`). The answer is never spoken before the screen has finished.
- **When the model does not reword.** With three or more times to choose from, the backend's sentence is spoken as it is. The
  model lost or changed one of the times in more than half of those, so the caller waited two seconds for the same sentence.
  When a caller lets an offer go, the line the model already wrote is used, instead of asking it for a second one.
- **`hindi_voice.py`: Hindi as people say it.** The reviewed Hindi replies are turned into everyday speech: सुबह/दोपहर/शाम with
  the time, आज/कल for the day, the doctor's full name only the first time, the question last. These are rules on reviewed text.
  Letting Qwen2.5 3B word Hindi was tried and rejected: it dropped facts, claimed bookings and took 3-6 s.
- **A small filler when it is slow.** After 2.6 s without an answer the voice says "One moment." or a similar phrase, in
  rotation, never on two turns running.

### A mild symptom and a wish to be seen

"My eyes have been blurry for a week, can I see someone?" was sometimes passed to clinical staff, because the model's screen
reads any symptom as a medical question. `routing.wants_to_be_seen` lets such a sentence go on to the booking, with the
department taken from the words, only when all of these hold: the screen did not say urgent, no fixed distress rule matched, the
caller plainly asks to be seen, and nothing in the sentence is on a list of worrying words (sudden, severe, blood, numb,
dizzy, pregnant, baby and others) or asks for advice. Staff see "Mentioned a symptom" on the call.

The same work added fixed urgent rules for signs that both the rules and the model had missed: a crooked or drooping face, one
side numb, sudden loss of sight, and a fall after which the person cannot move or stand, in English, Hindi and romanised Hindi.

**Needs clinical review.** Both lists are in `routing.py`, are marked there, and were written without a clinician.

## Composition and latency

Measured on this machine (Ryzen AI 7 350, no discrete GPU, Qwen2.5 3B on CPU, ~12 tokens/s decode):
plan ≈ 1 s, screen ≈ 1 s, a 40-token model rewrite ≈ 3.5 s. So replies are composed from exact text by default
(`VOCURA_COMPOSE=exact`); `VOCURA_COMPOSE=model` lets Qwen reword with validation (numbers, doctor names,
risky words and the closing question must survive). The long-tail reply (`VOCURA_CONVERSE=model`, default) is
the one place Qwen speaks in its own words, ~2 s, only on turns nothing else can place.

## Staff screen

The call transcript shows, under each Vocura line, what was understood and how each part ended (answered, not in
the hospital information, declined, noted, asked to clarify), and a "What the caller told us" box with family
preferences; values the caller corrected are struck through. It shows no codes, dates of birth or phone numbers.

## Files

- `services/api/turn_plan.py` — goals, closed-vocabulary reader, social moves, Qwen plan prompt, merge, coverage.
- `services/api/orchestrator.py` — the turn: social, plan, execute, coverage, compose, long tail, record.
- `services/api/listen.py`, `steps.py` — what the caller meant at an open question, and what happens next.
- `services/api/voice.py` — the reply in the receptionist's words, checked against the workflow's text.
- `services/api/hindi_voice.py` — the reviewed Hindi replies as everyday speech.
- `services/api/ahead.py` — the rehearsal that starts while the caller is still finishing.
- `services/api/test_listening.py` — the boundaries around both (no model, no database).
- `services/api/calls.py` — transcript with per-turn understanding and family notes.
- `apps/web/staff/Calls.tsx`, `apps/web/styles/staff.css` — the transcript panel.
- `services/hospital/*`, `services/api/schema.sql`, `hospital_link.py` — published doctor gender (synthetic).
- `services/api/test_turn_plan.py` — reader, social, safety-act, memory and merge tests.
- `tests/v25/` — dev, flow, scenario and holdout sets and the runner.
