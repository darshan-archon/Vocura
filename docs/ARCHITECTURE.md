# Architecture

Vocura answers a hospital's outpatient phone line in English and Hindi. It works inside the hospital's own system: patients, doctors, slots and appointments live there, and Vocura reads and writes them through the hospital's API, the way hospital staff do through its screens. This page shows the parts, how one caller turn is decided, and where the AI is and is not.

The hospital system in this repository (`services/hospital`) is a realistic stand-in for a hospital's existing software, built by us with fictional records (see [HOSPITAL_SYSTEM.md](HOSPITAL_SYSTEM.md)). Vocura talks to it only over its REST API, so a real hospital system with the same calls could take its place.

## The parts

```mermaid
flowchart LR
  subgraph callers [Callers]
    caller([Patient or relative<br/>browser call])
  end
  subgraph vocura [Vocura]
    lk[LiveKit room<br/>WebRTC audio]
    voice[Voice worker<br/>speech in and out]
    api[Vocura API<br/>decides every reply]
    vdb[(Vocura database<br/>calls, events, handoffs)]
    llm[Ollama qwen2.5:3b<br/>understands callers,<br/>words the replies]
    console[Staff desk<br/>live calls, urgent alerts, call history,<br/>appointment book, messages]
  end
  subgraph speech [Speech provider]
    sarvam[Sarvam saaras:v4 recognition<br/>Sarvam bulbul:v4-flash voice]
  end
  subgraph hospital [Hospital system]
    his[Hospital API<br/>/api/v1, API key]
    hdb[(Hospital database<br/>patients, slots, appointments,<br/>bills, lab, messages)]
    desk[Front-office screens<br/>book, patients, queue, billing,<br/>messages, integrations]
  end
  caller -- audio --> lk <--> voice
  voice <-- speech --> sarvam
  voice -- "POST /internal/turn (text)" --> api
  api --> vdb
  api -- "intent and urgency only" --> llm
  api -- "REST + Idempotency-Key" --> his --> hdb
  desk --> hdb
  staff([Hospital staff at any Vocura desk]) --> console --> api
  hstaff([Hospital staff]) --> desk
```

| Part | Code | Job |
|---|---|---|
| Patient page | `apps/web/patient` | Starts a browser call; shows captions. Nothing to fill in: the caller only speaks. |
| Voice worker | `services/voice/worker.py` | Joins the call, turns speech into text (Sarvam saaras:v4, streaming, `cloud_speech.py`), sends each finished sentence to the API, speaks the reply (Sarvam bulbul:v4-flash, with bulbul:v3 as the fallback). While the caller is still finishing, it sends the words heard so far to `/internal/think`, so the answer is often ready when they stop (`services/api/ahead.py`). Waits longer at the end of speech while digits are expected (`awaiting_digits`), so a caller can pause between groups of a phone number. Says the one-line greeting that discloses the virtual receptionist. With spare Sarvam keys (`SARVAM_API_KEY_2`, `SARVAM_API_KEY_3`), a key that runs out of credit mid-call hands over to the next without dropping the call (`sarvam_keys.py`, LiveKit fallback adapters). |
| Vocura API | `services/api/main.py` | The only part that decides anything. Every reply is a fixed sentence from code, filled in with values from the hospital system, then put into Hindi from a reviewed catalogue (`hindi_replies.txt`) for Hindi calls. |
| Hospital connector | `services/api/hospital_link.py` | Copies the hospital's departments, doctors and slots into Vocura's working copy (full sync every 5 minutes, change feed every 2 seconds), books through the hospital with an idempotency key, and notices when the hospital switches voice reception off. |
| Voice reception | `services/api/hospital_desk.py` | Finds the caller in the hospital's records by mobile number and date of birth, registers new patients by voice, sends a six-digit code before sensitive actions, and checks, moves or cancels appointments. Answers questions about departments, doctors, locations and preparation from the hospital's catalogue. |
| Hospital system | `services/hospital` | Its own database, seed, API and front-office screens. The source of truth for who the patient is and which slots are free. |
| Staff desk | `apps/web/staff` | One desk, the same for every member of staff: live calls and urgent callers by patient name and MRN (any desk can accept, listen, join or take over), the call history with transcripts, the hospital's appointment book laid out time by doctor, patient records, and the messages going out. `/wall` is a full-screen urgent view for a TV. |
| Desk reads and messages | `services/api/desk.py`, `outreach.py`, `calls.py` | Passes the hospital's day book, patients and SMS log to signed-in staff, and builds the call history and transcripts (private answers masked by `redact.py`). Writes reminders (24 hours before), after-visit and missed-visit messages from the day book in the patient's language and sends them on their own outside quiet hours; they hold no medical advice. Staff can stop one, send one early or pause a kind; the visit is checked again just before sending. |
| Pager | `services/api/pager.py` | If no desk accepts an urgent caller within a minute, pushes an alert to phones through an ntfy topic (`PAGER_URL`), and again at three minutes, without patient details. |
| Instant answers | `services/api/model_memory.py` | Remembers the model's decision for a question by a fingerprint of its normalised words (never the words themselves). Once the model has decided the same way twice, the answer is reused at once; a question it answered differently is never reused. Warm it with `python model_memory.py warm common_questions.txt`. |

## How one caller turn is decided

Each sentence the caller finishes goes through the same ordered checks. The first that applies gives the reply. Safety comes first and cannot be skipped by anything later.

```mermaid
flowchart TD
  t([Caller sentence]) --> red{Emergency words?<br/>chest pain, can't breathe, collapsed,<br/>seizure, stroke signs, self-harm, heavy bleeding}
  red -- yes --> urgent[Urgent: every staff desk alerted<br/>nothing is booked]
  red -- no --> ai{Asks if it is a person or a machine?}
  ai -- yes --> disclose[Says it is the hospital's virtual receptionist<br/>and that staff are one word away]
  ai -- no --> asked{Asks for a person,<br/>or a clinical question?}
  asked -- person --> staffq[Handoff to staff]
  asked -- clinical --> deflect[No advice. Asks staff to help]
  asked -- no --> closed{Every word from a closed list?<br/>a department, a plain booking request,<br/>digits, a date, yes or no}
  closed -- no --> remembered{Decided the same way twice before?}
  remembered -- yes --> off
  remembered -- no --> model[Language model screens the sentence:<br/>book, other, or needs staff]
  model -- needs staff / model down --> urgent
  closed -- yes --> off
  model -- book / other --> off{Hospital switched voice<br/>reception off?}
  off -- yes --> fd[Staff take the booking]
  off -- no --> info{About the hospital?<br/>departments, doctors, where, what to bring}
  info -- yes --> cat[Answer from the hospital's catalogue]
  info -- no --> who{Caller identified?}
  who -- "no, and needs to be" --> id[Mobile number, read back,<br/>date of birth, or register by voice]
  who -- yes / not needed --> act{What do they want?}
  act --> guide[Approved hospital guide<br/>parking, visiting hours...<br/>or says it cannot confirm]
  act --> book[Offer a free slot from the hospital,<br/>book on a clear yes]
  act --> change[Check, move or cancel<br/>cancel, bill and report need a texted code]
```

Two consequences of this order:

- **Urgent beats everything.** A caller halfway through giving their date of birth who says "my husband's face is drooping" rings every staff desk at once; the half-finished booking is dropped.
- **Most turns never reach the model.** Phone numbers, dates, yes/no answers, department names and plain booking requests use closed word lists, and common questions the model has already settled twice come from memory, so they answer in tens of milliseconds. Other free speech, which could hide a symptom, is screened by the model first; if the model is down, the call fails closed to staff. Emergency words are always checked before memory.

## Where the AI is, and where it is not

| Decision | Made by |
|---|---|
| Speech to text, text to speech | Sarvam models (cloud), with spare keys used in turn |
| Is this sentence urgent, clinical or routine? | Fixed phrases first, then qwen2.5:3b on Ollama. Either one can send the call to staff |
| What did the caller mean, and how should the reply be worded? | qwen2.5:3b. Facts, times, prices and names in a reply are checked against what Vocura looked up; a reply that adds one is dropped and the plain wording is used |
| Everything else: emergency phrases, identity checks, which slot, booking, moving, cancelling | Code and the hospital system. The model never sees the database and cannot book anything. Phone numbers, dates of birth and codes are read by code |

So the model does the listening and the wording, and code does everything that must be right: who the caller is, what the hospital's records say, and whether something was booked. If the model is slow or down, the plain checked wording is used and booking carries on.

**The AI boundary for callers.** The greeting says once that this is the hospital's virtual receptionist and that staff can be asked for at any time. If a caller asks "Am I talking to a real person?", it says what it is and carries on. It never claims to be human.

## Booking through the hospital

A booking is one write to the hospital, keyed by the turn's id, so a retried turn cannot book twice:

```mermaid
sequenceDiagram
  participant C as Caller
  participant V as Vocura API
  participant H as Hospital API
  C->>V: "Yes, please book it"
  V->>V: savepoint, local booking row
  V->>H: POST /appointments (Idempotency-Key: turn id)
  alt booked
    H-->>V: 201 appointment + confirmation SMS queued
    V-->>C: "Your Ophthalmology appointment is confirmed... please come to First floor, Block B. Bring your current glasses."
  else slot taken at the desk meanwhile
    H-->>V: 409 slot_taken
    V-->>C: next free time
  else voice reception switched off
    H-->>V: 403 integration_disabled
    V-->>C: a staff member takes the booking
  else no answer
    V-->>C: outcome unknown; the voice worker asks again and Vocura looks the key up (GET /appointments?idempotency_key=)
  end
```

## Who owns what

| Data | Owner | Vocura keeps |
|---|---|---|
| Patients, appointments, bills, lab orders, messages | Hospital system | The hospital patient id on the call, and the hospital appointment id on each booking |
| Departments, doctors, slots, locations, preparation | Hospital system | A working copy, refreshed every 2 seconds from the change feed |
| Calls, turns, handoffs, audit events, guide content | Vocura | Everything; the hospital never sees transcripts |
| Reminders and follow-up messages | Vocura | The message, the visit it is for, and whether it went out, was stopped or paused; the SMS itself is sent by the hospital, which logs every request Vocura made on its Integrations screen |

## Running it

`docker compose up -d` starts all of it: `db` (PostgreSQL with the `vocura` and `hospital` databases), `hospital` (:8100), `livekit`, `api` (:8000), `voice`, `web` (:5173) and `backup` (a daily copy of both databases). Without `HOSPITAL_API_URL` (for example in the unit tests), Vocura runs stand-alone with its own two clinics, as it did before the hospital system existed.
