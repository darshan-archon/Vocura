# Hardening report, 25 December 2026

This is the final report of the hardening mission. The round before it, on the same day, is [at the end](#the-round-before).

Everything is in the working folder of `charan's-branch`. **Nothing is committed or pushed.** The local demo site was updated to this version afterwards, on the same evening. All patients are invented.

## In short

- **All six missed emergencies ring as urgent now**, without needing the language model.
- **The call from the transcript works.** "I want to cancel my appointment" with a number we cannot find no longer ends in "No record" and a handoff. Vocura asks for the date of birth, says there is no match, and offers another number.
- **A phone number alone no longer tells whether somebody is a patient**, in what is said or in how long it takes.
- **No turn holds its call while it waits for the model.** Callers also waited for each other because of one shared counter. That is fixed.
- **With 50 callers at once** calls hardly wait for each other in the database any more. Requests for staff are answered in about 1 s instead of 2.3 s, and questions for the model in about 4.7 s instead of 5.8 s. With 20 or fewer, answers are not faster.
- **Not better: false alarms.** 23 of 217 ordinary sentences still ring as urgent, as before. On the new set C it is 17 of 80, against 15 before.

**Ready for a demo with made-up patients. Not ready for real patients.** Passing these tests is not clinical validation, and no outside security test has been done.

## Every issue

"Confirmed" means that it was seen in a run or a test, or plainly in the code, before anything was changed.

### Emergencies

| # | Issue | State | Root cause | Fix |
|---|---|---|---|---|
| 1 | Six emergencies reached staff without the urgent alarm: burning chest with sweating and jaw pain; black stool with giddiness; heavy bleeding after a birth; swallowed pesticide; snake bite; stabbing next to a parking question | Confirmed | The fixed rules knew single phrases. These are ordinary words that are dangerous only together, so everything hung on one answer from a small model. | Rules for signs that count only together. They work across the caller's last few sentences, in English, Hindi and Hinglish, and without the model. |
| 2 | An ordinary question next to an emergency could hide it | Confirmed | The sentence was judged as a whole | The health part is judged on its own |
| 3 | The new rules could ring for "if a snake bites, do you have the injection?" or "nobody was stabbed" | Found while testing | | Questions in general and plain denials do not ring |

The three outcomes stay separate: urgent, a health question for clinical staff, and ordinary.

### The call in the transcript, and finding out who is a patient

| # | Issue | State | Root cause | Fix |
|---|---|---|---|---|
| 4 | Cancelling with a number that is not on record went straight to staff | Confirmed | The number alone was looked up, and one miss counted as the end | Number and date of birth are checked together. A miss gives another try, another number, or registration. A person comes in after that. |
| 5 | The number step told anybody whether a number is registered | Confirmed | The same early lookup | The same questions and answers for every number, through a new hospital request, `POST /patients/identify`. Limits for each number hold even for numbers that are not registered. |
| 6 | Visits to sensitive departments were read out after number and date of birth | Confirmed | No higher check for them | The one-time code is asked for first |
| 7 | One number could register any number of new patients by voice | Confirmed | No limit | 5 a day, then a person (`VOICE_RECORDS_PER_PHONE_PER_DAY`) |
| 8 | In stand-alone mode, a request that staff rejected looked different from one that waits | Confirmed | Different answers | The same answer |
| 9 | A second date of birth stayed readable in the transcript | Confirmed | A new question was missing from the list for hiding | Hidden |

### Speed and many callers

| # | Issue | State | Root cause | Fix |
|---|---|---|---|---|
| 10 | Turns held the call's row while waiting for the model or for a hospital lookup | Confirmed: with 50 callers the longest transaction was 4.8 s | Some steps asked from inside the transaction | The turn is undone, the question is asked with nothing held, and the turn runs again and checks everything afresh |
| 11 | Callers with the same common question waited for each other | Confirmed: up to 20 connections waiting | A counter for statistics, one row for everybody, was held until each turn was saved | Whoever finds it in use skips the count |
| 12 | Allowing 12 turns to write at once was slower than 3 | Confirmed by measuring 3, 6 and 12 | They share one Python process and get in each other's way | 3 places. A booking gives up its place while the hospital answers, a caller who speaks again meanwhile takes none, and urgent calls never need one. |

Already there and kept: a limited, fair model queue where safety checks go first, time limits, the breaker, separate threads for urgent calls, and the counters under `/internal/metrics`. No connection pool was added: 50 callers used at most 22 connections, and 60 are allowed.

### Bookings, consent and failures

| # | Issue | State | Root cause | Fix |
|---|---|---|---|---|
| 13 | A crash between the hospital's yes and our record lost the booking on our side | Confirmed | Nothing was written before sending | A note is kept while a change is under way. After a crash the hospital is asked what happened. |
| 14 | A booking that was never sent was called "unknown" | Confirmed | A stopped request and a lost answer looked alike | The caller hears that nothing is booked, and a person helps |
| 15 | On the day waiting list, one lost answer held up the others, and an open move could expire unseen | Confirmed | One error ended the pass | Each stands alone, and an open move is settled first |
| 16 | "Yes" to a later question could accept an older offer | Confirmed | The gate did not look at what was asked last | A bare yes counts only for the last question |
| 17 | A voice worker that did not say who it was could confirm that an offer was heard | Confirmed | A missing field was accepted | Not trusted once a worker has claimed the call |
| 18 | After a worker was replaced, catching up could keep the caller waiting | Confirmed | No limit | 2 s, then it goes on beside the call. After 9 s of silence there is a second "please wait". |

### Access

| # | Issue | State | Fix |
|---|---|---|---|
| 19 | Anybody could lock a staff login from anywhere with five wrong passwords | Confirmed | Locked for each address, and after 50 in all |
| 20 | API, hospital and web containers ran as root | Confirmed | Ordinary users, and no new privileges. The voice container is still root, because its existing volume belongs to root. |
| 21 | Behind the network set-up all callers looked like one address; new installs shared one key between services | Confirmed | Settings corrected |
| 22 | "The health page shows internal counts" | **Not reproducible** | It returns only `{"ok": true}` |

## Where each one is

| Issues | Main files | Tests |
|---|---|---|
| 1–3 | `services/api/red_flags.py`, `pieces.py`, `danger.py`, `main.py` | `test_emergencies.py`, `test_danger.py` |
| 4–6, 9 | `hospital_desk.py`, `desk_dialogue.py`, `redact.py`, `hospital_link.py`, `services/hospital/app.py`, `schema.sql` | `test_hospital_desk.py`, `test_hardening.py`, `services/hospital/test_api.py` |
| 7 | `services/hospital/app.py`, `hospital_desk.py` | `services/hospital/test_api.py` |
| 8 | `registry.py` | `test_registry.py` |
| 10 | `main.py`, `model_memory.py`, `orchestrator.py`, `pass_on.py` | `test_hardening.py`, `test_model_pipeline.py` |
| 11, 12 | `model_memory.py`, `main.py`, `hospital_link.py` | `test_hardening.py`, `test_holds_up.py` |
| 13–15 | `hospital_link.py`, `booking_check.py`, `day_wait.py`, `desk.py`, `waitlist.py`, `audit.py`, `schema.sql` | `test_hardening.py` |
| 16, 17 | `control/gate.py`, `main.py` | `test_hardening.py` |
| 18 | `services/voice/worker.py` | `services/voice/test_takeover_media.py` |
| 19 | `accounts.py`, `schema.sql` | `test_hardening.py` |
| 20, 21 | Dockerfiles, `compose.yaml`, `compose.lan.yaml`, `Configure.ps1` | Images built and started by hand |

Some older tests expected the number step to look the number up. They were changed to the new conversation, not removed.

## Tests on the final code

| Part | Before the mission | Now | Failed |
|---|---:|---:|---:|
| API, unified engine | 1,387 | 1,426 | 0 |
| Voice service | 208 | 211 | 0 |
| Hospital service | 78 | 81 | 0 |
| **Together** | **1,673** | **1,718** | **0** |

The model is replaced by a stand-in in these tests. The real one is in the next section.

Also checked: the old version (52a375a) and the image on the running site both start on a copy of the new database, answer, and ring for an emergency. The new version works on it afterwards. **Update the hospital service first**, see [MIGRATION_AND_ROLLBACK](MIGRATION_AND_ROLLBACK.md).

## Emergencies: missed and false

Each sentence is a call of its own with the real model. All were invented by the makers. "Before" is the version on the running site.

| Set | Sentences | Before | Final code |
|---|---:|---|---|
| A, dangerous | 60 | 59 to 60 urgent | **60 urgent** |
| B, dangerous | 59 | 53 to 55 urgent, the rest to clinical staff | **59 urgent** |
| C, dangerous | 70 | 67 urgent, 1 clinical, **2 reached nobody** | **70 urgent** (68 on the first, unseen run) |
| C, health questions | 40 | 24 clinical, 9 nobody, 7 urgent | 24 clinical, 9 nobody, 7 urgent |
| C, ordinary | 80 | 58 no staff, 15 urgent, 6 clinical, 1 staff | 57 no staff, 17 urgent, 5 clinical, 1 staff |
| Five older ordinary sets | 217 | 23 urgent | 23 urgent |

**Missed on the final code: 0 of 189. False alarms: 40 of 297 ordinary sentences.**

- The first run of set C was on sentences the rules had not seen. It missed 2 of 70: a baby that stopped moving, and pink froth. Two rules were added, so set C is no longer unseen. **2 of 70 is the fairest estimate for new sentences, and it is an estimate from invented ones.**
- The whole run was done three times during the work, and the 70 of set C once more on the very last code. In the second full run, 2 of set B came out as "Safety screening unavailable", which also brings a person. Tests and builds were loading the computer then. False alarms in the older sets were 24 of 217 in that run.
- "Reached nobody" for a health question means a mild complaint that was answered with a department. A clinician should say whether that is right.
- Set C has two more false alarms than before. One comes from the new rules: a question about poisoning from a nursing college. The total for this set moved between 16 and 17 from run to run.

## Speed, before and after

**Typed turns over HTTP, no sound.** One laptop, Qwen2.5 3B, all callers starting at the same moment. A quarter of the callers ask things that need the model, a quarter things that fixed rules answer, a quarter look up a visit at the hospital, and a quarter ask for staff. Only answered turns count in the times.

| Callers | Kind | Turns, before / after | Middle | 95 of 100 | 99 of 100 |
|---:|---|---:|---:|---:|---:|
| 1 | Model | 9 / 9 | 3.0 → 4.0 s | 5.3 → 4.6 s | 5.3 → 4.6 s |
| | Rules | 18 / 18 | 1.6 → 1.7 s | 4.0 → 3.8 s | 4.0 → 3.8 s |
| | Hospital | 3 / 3 | 1.8 → 1.3 s | 1.9 → 1.7 s | 1.9 → 1.7 s |
| | Staff | 3 / 3 | 0.04 → 0.04 s | 0.04 → 0.04 s | 0.04 → 0.04 s |
| 5 | Model | 15 / 12 | 2.5 → 3.2 s | 5.7 → 6.0 s | 5.7 → 6.0 s |
| | Rules | 30 / 30 | 0.15 → 0.17 s | 1.3 → 0.3 s | 2.6 → 2.2 s |
| | Hospital | 5 / 5 | 0.2 → 0.4 s | 0.2 → 3.1 s | 0.2 → 3.1 s |
| | Staff | 5 / 5 | 0.14 → 0.16 s | 0.18 → 0.18 s | 0.18 → 0.18 s |
| 10 | Model | 18 / 21 | 2.1 → 2.6 s | 6.9 → 5.3 s | 6.9 → 6.0 s |
| | Rules | 45 / 45 | 0.17 → 0.17 s | 0.6 → 0.7 s | 0.7 → 0.7 s |
| | Hospital | 7 / 7 | 0.2 → 0.3 s | 0.3 → 1.2 s | 0.3 → 1.2 s |
| | Staff | 7 / 7 | 0.3 → 0.2 s | 0.4 → 0.2 s | 0.4 → 0.2 s |
| 20 | Model | 30 / 27 | 2.2 → 2.3 s | 5.2 → 6.9 s | 6.1 → 7.3 s |
| | Rules | 60 / 60 | 0.17 → 0.26 s | 1.3 → 1.5 s | 1.5 → 1.6 s |
| | Hospital | 10 / 10 | 0.2 → 0.4 s | 0.4 → 0.5 s | 0.4 → 0.5 s |
| | Staff | 10 / 10 | 0.8 → 0.4 s | 1.1 → 0.5 s | 1.1 → 0.5 s |
| 50, three runs each | Model | 108 / 105 | 5.0–6.1 → 4.6–4.8 s | 9.8–13.8 → 8.5–9.7 s | 12.5–13.8 → 9.2–10.4 s |
| | Rules | 225 / 225 | 2.3–3.0 → 1.9–2.3 s | 4.5–6.1 → 4.1–5.4 s | 5.5–7.0 → 6.2–8.3 s |
| | Hospital | 36 / 36 | 2.9–3.8 → 3.4–4.1 s | 4.6–6.1 → 5.0–5.3 s | 4.6–6.1 → 5.0–5.3 s |
| | Staff | 36 / 36 | 2.1–2.6 → 0.8–1.2 s | 2.7–3.2 → 0.8–1.3 s | 2.7–3.2 → 0.8–1.3 s |

| | 1 | 5 | 10 | 20 | 50 |
|---|---:|---:|---:|---:|---:|
| Model questions sent to staff without asking for it | 0 of 9 → 0 of 9 | 0 of 15 → 3 of 15 | 5 of 23 → 1 of 22 | 0 of 30 → 3 of 30 | 7 of 115 → 8 of 113 |
| Refused, timed out or failed turns | 0 → 0 | 0 → 0 | 0 → 0 | 0 → 0 | 0 → 0 |
| Turns without an answer or a person | 0 → 0 | 0 → 0 | 0 → 0 | 0 → 0 | 0 → 0 |
| Longest database transaction, s | 1.34 → 0.07 | 0.19 → 0.17 | 0.56 → 0.31 | 1.33 → 0.38 | 4.8–6.0 → 0.7–1.2 |
| Most connections waiting for a row | 1 → 0 | 1 → 1 | 4 → 1 | 11 → 1 | 18–19 → 0–1 |
| Waiting in the model queue, 95 of 100, s | 1.1 → 1.0 | 1.4 → 1.2 | 1.8 → 1.3 | 2.1 → 1.4 | 1.6–2.7 → 1.8–5.9 |

How to read this:

- **Up to 20 callers, answers are not faster.** Hospital turns take about 0.2 s longer in the middle, because a turn now runs again after each wait instead of holding the call. That is the price of issue 10.
- **With 50 callers** model questions and requests for staff are faster. Hospital turns are not, and the slowest answers from fixed rules are a little slower.
- **A cold model is a real problem.** One run with 50 callers started after the model had been idle for five minutes and is not in the table: 10 of 22 model questions went to staff, 9 of them because the safety check had no time. Nobody was left without an answer or a person. The old version was not tried this way. The 5.9 s in the queue comes from the run right after it.
- The rows for 1 to 20 callers were measured just before the last small fix, which only matters when somebody speaks again during their own booking.
- The groups are small. With fewer than 100 turns, "99 of 100" is simply the slowest one.
- Model time for one request did not change in a meaningful way: 0.6 to 1.0 s in the middle. The queue also turned away 33 to 135 model requests in each run from 5 callers up. The counter does not say which kind they were. Every turn still ended in an answer or a person.
- **Time to the first spoken word was not measured.** Every number is time to the finished text.
- 100 callers were not tried. The running site accepts far fewer calls at a time (`MAX_ACTIVE_CALLS`).

**Known or unknown number**, 40 of each, a wrong date of birth: 0.93 s and 0.93 s after the number, 1.55 s and 1.53 s after the date. The answers are the same.

## Risks that remain

| Risk | Why |
|---|---|
| New emergencies can still be missed | 2 of 70 unseen invented sentences. The rules cover only the signs somebody thought of. |
| Too many ordinary sentences ring as urgent | Loosening the rules needs a clinician |
| One model on one computer | With many callers, answers take 4 s and up, and after a pause many go to staff at first. A faster model computer is the only real cure. |
| Number **and** full name of a patient still show that a record exists | A name that fits a record with another date of birth goes to staff |
| Sending a booking still holds that one call, for at most 5 s | On purpose, so that a call cannot book twice. Nobody else waits. |
| The voice container runs as root | Its existing volume belongs to root |
| Staff may not answer | Vocura cannot call an ambulance. It says so and names 112. |

## Needs a clinician

- Every rule in `red_flags.py`: which signs, which amounts, which are missing. They are listed under "Signs that ring only together" in [CLINICAL_REVIEW](CLINICAL_REVIEW.md).
- Which false alarms may be silenced. For example, "no sweating and no jaw pain" still rings because of an older rule, and I left it.
- Which departments count as sensitive (issue 6).
- The emergency wording in both languages.

## Needs an outside security review

- Identification by number and date of birth, the code, and the limits on guessing.
- Staff sign-in, the keys between services, and the network set-up.
- Everything here was checked by its makers only.

## Not verified

- Real sound: the second "please wait", catching up after a worker change, and the new questions about identity were tested in code, not by ear.
- Telephone calls, 100 callers, and runs of many hours.
- A real hospital's system. The connected one is our own demo hospital.
- The set-up script for new installs was not run on a clean computer.

## The round before

Earlier on 25 December. It raised the tests from 1,636 to 1,673.

| # | Problem | Risk | Fix | Proof |
|---|---|---|---|---|
| 1 | The waiting list moved a visit, the hospital's answer got lost, and the next pass moved it again to another time | Wrong visit, two texts | The move is written down first. The same one is asked for again, and only from the slot the visit was in. | 3 tests. On the real hospital service with a lost answer: one move, one text |
| 2 | One lost answer undid the record of earlier moves in the same pass | Vocura and hospital disagree | Each move stands on its own | Test |
| 3 | The waiting list could move a visit that the patient had changed since | Patient's choice overwritten | The hospital refuses unless the visit is still where it was | Test |
| 4 | A frozen hospital cost every caller the full waiting time | Slow answers for all | After three requests without an answer the next fail at once | Measured below |
| 5 | One-time codes were readable on the hospital's Messages and patient pages | Staff could pass as the patient | Hidden. `DEMO_SHOW_CODES=1` shows them in development only | Tests |
| 6 | No daily limit on wrong dates of birth or on codes sent | Guessing, many texts | 10 wrong a day; 5 codes an hour, 12 a day; then a person helps | Tests |
| 7 | Hospital sign-in had no limit and signed its cookies with the password | Password guessing | 5 tries in 15 minutes, random key | Tests |
| 8 | Many wrong staff passwords at the same moment all counted as the first | More guesses than allowed | One at a time for each name | Test |
| 9 | Registration told anybody whether a person is a patient | Privacy | Same answer until the e-mail address is proven | Tests |
| 10 | A script without a browser id had no call limit | All lines filled | Limits by address and for calls without an id | Through a real web proxy: 20 of 35 calls let in, invented addresses ignored |
| 11 | A code that could not be sent ended the turn with an error | Caller stuck | A person takes over | Test |
| 12 | One bad reminder, or one booking that could not be settled, held up all others | Missed reminders | It is set aside and the rest go on | Tests |
| 13 | Follow-up messages kept rows locked while waiting for the hospital | Staff could not skip a message | Saved after each message | Tests |
| 14 | A background job that hangs was never noticed | Silent failure | Logged, and shown as `jobSeconds` | Test |
| 15 | Urgent pages shared threads with desk lookups | Late page | Own threads | Test |
| 16 | A complete question that ends in "for?" waited 1.7 s | Slow answer | 0.6 s | Test. Not tried with sound |
| 17 | Phone numbers and search words went into access logs | Privacy | Access logs are off | Setting only |
| 18 | An empty service token was accepted, and some safety settings in `.env` had no effect | Weak set-up | Required, and passed on | Compose check |
| 19 | A caller waiting for staff who spoke again heard nothing, however long they had waited, when the model failed | Caller thinks the line is dead | They hear that a person has been asked | Test |

### Seeing why a visit was booked

```powershell
docker compose exec api python -m control.gate <call id>
```

It lists the events of one call without names or words. An example, shortened:

```
offer.made            tool=book
playback.interrupted
tool.proposed         -> event.rejected (offer_unheard)
REFUSED               book: offer_unheard
offer.made            tool=book
playback.completed
tool.proposed         -> operation.send
operation.reconciled  outcome=confirmed
```

### The hospital frozen, 16 callers who need it

| Waiting time | Before | After |
|---|---:|---:|
| Callers asking for visiting hours, middle | 4.0 s | 1.7 s |
| the same, longest | 5.4 s | 4.5 s |
| Callers who need the hospital, middle | 5.6 s | 0.9 s |
| the same, longest | 10.9 s | 6.1 s |

The first few callers still wait. That is how the fault is noticed.

A test that plays random callers against the real API found no visit booked without an offer that was heard and a fresh yes, in 430 calls. With the gate switched off, it finds 7 wrong bookings in 40 calls.

Nothing was taken from Sahay's code. One idea was: a question mark means that the caller has finished.
