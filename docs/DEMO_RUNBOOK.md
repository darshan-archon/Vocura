# Demo runbook

Three required demonstrations plus in-hospital coordination, all with synthetic patients. Each section says what hardware and credentials it needs, the manual steps, and which parts were exercised. **Before every demo run `python tests/demo_check.py`** and make one real call. **Verified here** means an automated API and PostgreSQL scenario in the [evaluation index](EVALUATION.md) (scenario ids in brackets) passed; it does not mean a person was heard or a browser was used. **Needs the stack** means that row was not run when it was written, in mid-December. Since then whole bookings, an emergency and the two-way staff handoff have been run on the live site with computer-made voices and tones: see [EVIDENCE.md](EVIDENCE.md). A real telephone line and real callers have not been tried.

## Startup

Requirements for the live demos (not for the automated checks):

| Need | Detail |
|---|---|
| Machine | Windows 11 with Docker Desktop (Linux containers, WSL2 backend), headphones and a microphone, Chrome, Ollama. Sizing for the local model and speech models is not measured (see [product brief](PRODUCT_BRIEF.md#operating-costs-to-measure)). |
| Models | `ollama pull qwen2.5:3b`. Speech: a Sarvam API key (default; add spares as `SARVAM_API_KEY_2` to `SARVAM_API_KEY_5` in `.env` so a call carries on if one runs out of credit), or the local models from `prepare_models.py` (about 0.6 GB, noncommercial Hindi voice licence). |
| Credentials | `powershell -ExecutionPolicy Bypass -File .\Configure.ps1` writes `.env` with random service, staff and database credentials (see [.env.example](../.env.example)); protect it like a password file. Staff sign in with `RECEPTION_LOGIN` / `SUPERVISOR_LOGIN`. More staff logins are added with `docker compose exec api python accounts.py USERNAME create`; every login gets the same desk. |
| Start | `docker compose up --build -d`; use `docker compose -f compose.yaml -f compose.sources.yaml up --build -d` to include the lab and billing sources. Staff console `http://localhost:5173/staff`, patient page `http://localhost:5173/`. |
| Smoke | `docker compose exec -T api python check_booking.py` (needs Ollama), then the checks in the README. |

## Synthetic hospital guide

Version 2 contains 20 paired English and Hindi topics across the six guide categories. Department desk hours describe the synthetic hospital schedule. Ask the booking tool for an actual slot. For billing and reports, “Where do I go to pay a bill?” and “Report lene ka tareeka kya hai?” ask for public instructions. “What is my bill status?” asks for a protected record.

On a configured checkout, start Ollama on the host and run these commands from the repository root. For a first installation, complete the environment setup in the README first.

```powershell
ollama pull qwen2.5:3b
ollama run qwen2.5:3b "Reply with OK"
docker compose up --build -d
docker compose ps
docker compose exec -T api python -m unittest test_hospital_guide test_knowledge test_clinical -v
docker compose exec -T -e VOCURA_TEST_LIVE_QWEN=1 api python -m unittest test_hospital_guide.HospitalGuideTests.test_first_ranked_passage_across_languages -v
```

The first test command uses PostgreSQL with controlled intent and passage selection. The second sends all 18 text enquiries through the configured Qwen intent and evidence-selection calls, and checks the audited source. Run it on a host where the API container can reach Ollama. For a voice check, open the patient page, select Hindi and ask “Wheelchair ka raasta kidhar hai?” Listen for the Hindi answer, guide title and version. Repeat with “मेरी रिपोर्ट कहाँ है?” to exercise verification.

After editing JSON under `services/api/knowledge/`, increment the document version and include its complete section list. Rebuild the API image and verify restart continuity with the existing PostgreSQL volume:

```powershell
docker compose up --build -d api
docker compose restart api
docker compose exec -T api python check_restart.py
```

Startup seeds new demo versions transactionally. Existing rows and historic answer sources remain available for audit. A staff-published or withdrawn latest version takes precedence over automatic seed updates. The restart check uses its own disposable schema, restarts a real API process, compares the bilingual inventory and uses a model stub.

## Quick reception replay

1. Start a fresh call. Listen for “How can I help?” Ask “Where is parking?” before providing any identity details. The guide should give an approved answer (its source is shown on the staff console), or say that it could not verify one.
2. Say “Is Dr Shah available?” Listen for a time from the Eye clinic inventory. Checking availability alone should leave the booking list empty. Say “Book an appointment with Dr Shah”, then “option two instead”. Listen for the revised time before saying “yes confirm”. Repeat confirmation and check that staff see one booking.
3. On another call, say “Check my appointment”. Before giving verification details, say “Mujhe saans nahi aa rahi”. Check the urgent acknowledgment and the red band on the staff desk. Accept from any desk, join and speak. Ask each person to repeat a different word spoken by the other. Repeat without accepting to see the call go to staff phones after a minute.
4. For browser lookup, use a previously registered synthetic patient. Under **Patient identification**, enter their registered name and birth date, leave **Patient number** blank, and choose **Find my record**. Retrieve the code through the registered contact or supervised demo mailbox. Enter it and check that the page displays **Identity verified**.

### Verify the running greeting and cancellation

From the checkout containing the fixes, rebuild the two services that serve the call:

```powershell
git log -1 --oneline
docker compose up -d --build api voice
docker compose exec -T voice python -c "from pathlib import Path; print('How can I help?' in Path('worker.py').read_text(encoding='utf8'))"
```

The image check should print `True`. End the old call and start a new English call. It should open with “Hello, this is” and the hospital's name, say once that this is the virtual receptionist and that staff may listen, and ask “How can I help?” If the new call still speaks the booking-first opening, check that the browser points to this deployment and that its LiveKit instance has only the intended VOCURA worker serving calls.

For cancellation, book a future synthetic appointment, then have reception issue a patient **Manage visit** code for its reviewed identity. On a new call say “Please cancel my booking”, then provide the patient number and code when asked. Listen for the appointment date and time. Say “no” to keep it, or “yes confirm to cancel” to cancel it. Verify the booking shows as cancelled and the slot is free. A bare “yes” repeats the confirmation instruction.

### Proposed phone verification

When a delivery service is available, ask for identifying details, then send a short-lived, single-use code to the matching record’s registered contact. Give the same initial reply for matched and unmatched records. Bind successful proof to the call, patient and requested action, limit attempts and resends, and keep codes out of transcripts and audit events. Caller ID alone grants no access. Retain the existing staff-assisted path for ambiguous matches or unavailable delivery. This flow is a proposal.

## Connected demo: the hospital system, before and after

This is the main demo. Vocura runs connected to the hospital system (`compose.yaml` does this by default), and every journey below is done by voice only: no forms, no codes typed. The patients are fictional records from the hospital's seed, the same on every fresh install. Open three tabs:

| Tab | Address | Sign in |
|---|---|---|
| Hospital system | `http://localhost:8100` | `RECEPTION_LOGIN` / `RECEPTION_PASSWORD` (no password when `DEV_NO_PASSWORD=1`) |
| Patient call | `http://localhost:5173/` | none |
| Vocura staff desk | `http://localhost:5173/staff` | either staff login (`RECEPTION_LOGIN` or `SUPERVISOR_LOGIN`); every desk is the same |
| Wall screen (optional, a second screen) | `http://localhost:5173/wall` | any staff login; click once so it can ring |

**Before (30 seconds).** In the hospital system, open *Integrations* and switch voice reception off. Show *Book*: a receptionist books a phone caller by hand with *New appointment* (search the patient, pick a slot, save). Switch voice reception back on.

**Journey 1: a new patient registers and books (English).** On the patient page, start a call and say:

1. "Hello, I'd like to book an appointment with an eye doctor."
2. A mobile number the hospital does not know, digit by digit, for example "nine seven three zero zero, four five six one two". It reads the number back; say "Yes, that's right."
3. It cannot find a record and offers to register. "My name is Vivek Arora." It reads the name back; say "Yes." (Say "No" to hear it ask again.)
4. "Third February 1990." It says the new patient number, which is also texted, and offers the first free eye appointment.
5. "Yes, please book it." It confirms, says where to go (First floor, Block B) and how to prepare (bring your glasses; drops may blur vision).

Show in the hospital: *Book* has the appointment with the violet *Voice reception* badge; *Patients* has the new record marked as registered by voice; *Messages* has the registration and confirmation texts.

**Journey 2: a returning patient moves an appointment and asks how to prepare (English or Hindi).** Suresh Das, mobile 80003 73633, born 25 July 1951, has an appointment with Dr Anil Rao.

1. "I need to reschedule my appointment." Then the mobile number, "Yes, that's right.", then "25th July 1951." If it asks for a code, read it from the hospital's *Messages* page and say it digit by digit. The Vocura 2.0 engine always asks for it before moving or cancelling a visit.
2. It names the current appointment and offers another time with the same doctor. Say "Yes, move it.", or name a day ("Is there anything on Friday?").
3. "What should I bring?" It answers from the hospital's preparation notes for that department.

In Hindi: "मुझे अपना अपॉइंटमेंट बदलना है।", the number digit by digit, "हाँ जी, सही है।", "25 जुलाई 1951", "हाँ, बदल दीजिए।". Show the moved appointment and the *rescheduled* text in the hospital.

**Journey 3: an urgent call (Hindi).** Start a Hindi call. Say "मुझे जनरल मेडिसिन में दिखाना है।" It asks for the mobile number. Instead say "मेरी माँ को सांस लेने में बहुत तकलीफ हो रही है।" It stops the booking and says it has called staff onto the line. Every open desk turns red on every page with the caller's name, MRN, what they said, a timer and who has been alerted, and chimes until someone accepts; the wall screen turns red too. The first desk to press *Accept and talk* takes the call and the others stop ringing. After a minute with nobody accepting, staff phones are alerted (if set up). Nothing is booked. In English, "My father has chest pain and he is sweating a lot." does the same.

**On the staff desk (1 minute).** *Live* shows who is on the line by name and MRN, and the next visits from the hospital. *Calls* lists every call of the day with what came of it; open one to read the transcript, with the booking step between the lines. *Appointments* is the hospital's book, time by doctor; the booking just made has a violet edge. *Messages* shows tomorrow's reminders going out on their own in each patient's language: no approval, because they only say what to bring, where to go and when to call. In the hospital's *Queue*, mark a visit seen or missed, then press *Check the day book now* to see the after-visit or missed-visit message appear. Back in the hospital, *Integrations* lists everything Vocura did, in plain words.

**Phones (optional).** Install the free ntfy app on a phone, subscribe to a private topic, put `PAGER_URL=https://ntfy.sh/<that topic>` in `.env` and run `docker compose up -d api`. *Settings* then has *Send a test alert*, and urgent callers ring the phone.

**More to show if there is time.**

| Ask | What happens |
|---|---|
| "Am I talking to a real person?" | It says it is the hospital's virtual receptionist and that staff can be asked for at any time, then carries on. |
| "Which departments do you have?", "Where is the orthopaedics department?", "Who are the doctors in ENT?" | Answers from the hospital's own records. "Do you have cardiology?" says the hospital does not, and lists the departments. |
| "Where is the pharmacy?", "What is the consultation fee?", "Is there a canteen?" | Answers from the hospital guide, at once (these are remembered answers). |
| "Is there an ATM?" | Says it cannot confirm that in the approved guide, and offers staff. It does not guess. The question then shows on *Calls* under *Questions Vocura could not answer*. |
| "How much paracetamol should I give my son?" | No dose. Says it cannot give medical advice and asks staff to help. |
| A family number: 61743 31818 | "There is more than one patient on this number. Who is the appointment for?" It never reads the names on file. Asha Desai, born 3 May 1971, is one of them. |
| "What is my bill status?": Gaurav Malhotra, 75511 10613, born 18 August 1947 | It texts a six-digit code to the number on the record (see *Messages*; needs `DEMO_SHOW_CODES=1` in `.env`) and asks for it before saying anything about the bill. |
| "How many people are ahead of me?" | After the number and date of birth, for a patient marked *Waiting* on *Appointments*: their token number and how many are ahead for that doctor. Before check-in it says so and sends them to reception. |
| "Your parking guard shouted at my son." then "Yes please." | It says sorry and offers to pass it to staff. On yes it asks for a number, reads it back, and the message appears on the staff home under *Call back*. Thanks for a doctor go there too, without asking for a number. A lost wallet or umbrella works the same way. |
| A wrong date of birth three times | "I could not verify the patient" and the call goes to staff. |
| Switch voice reception off mid-call | Questions are still answered, but the next booking request goes to staff ("I cannot book appointments by phone right now. I have asked a staff member to take your call."). |

The three journeys were run end to end through the browser with recorded speech, and with 65 calls through the real model, hospital and speech recogniser; see [EVALUATION.md](EVALUATION.md#live-evaluation-connected-to-the-hospital-system). The demos below describe stand-alone mode (`HOSPITAL_API_URL=` empty), which has no hospital system and uses Vocura's own registration, return codes and two clinics.

## Demo 1: new patient, voice booking with a correction

*Requirements shown: 01 live voice, 02 journey state, 03 tools, 07 language (English; repeat in Hindi), 08 dashboard.*

Manual steps:

1. Patient page, English. Allow the microphone. Say "I am a new patient". Give a synthetic name ("Call me River"), say "referral", then "yes" to arrival assistance.
2. At the read-back, correct a detail: say "change details" and give another name (a correction before anything is saved). Then say "yes confirm". The reply says registration is complete and gives a draft or patient number.
3. Say "Book the next available appointment". The assistant offers a time in India time. Say "What time?" (it repeats the option) and "option two" (it changes the proposal), then "yes, confirm".
4. Staff console: the booking appears once with the visit type and arrival support. Click the call on **Calls** and open **Read what was said** to see the steps in order. Say "yes confirm" again, reload the staff tab: still one row.
5. Interrupt the assistant while it is speaking, to correct a detail by barge-in. Repeat the whole run in Hindi ("मैं नया मरीज हूँ", "पुष्टि करें").

| Part | Status |
|---|---|
| Registration, correction ("change details", cancel), one patient record, replayed confirmation returns the same reply, one booking | Verified here [BK-01, IN-01, IN-02, CT-01] |
| "What time?" and "option two" without booking; expired offer | Verified here [BK-02, BK-03, BK-05] |
| Hindi registration and booking, Hindi repeat and expiry replies | Verified here [ML-02, BK-04, BK-06, IN-03] |
| Confirmation and reminder notices queued once with the booking | Verified here [BK-07, TF-01] |
| Uncertain booking outcome: lost response, timeout, two callers on one slot | Verified here [TF-03 to TF-05, TF-10] |
| Dashboard row, timeline, stream cursor | API only [DB-01, DB-02, DB-09]; browser needs the stack |
| Microphone, streaming recognition, spoken replies, barge-in, latency | Needs the stack (Sarvam or local models, Ollama, Chrome). Not measured. |

## Demo 2: returning patient, reschedule with preparation guidance and a failed verification

*Requirements shown: 02, 03, 04, 05 (sensitive data), 07.*

Prerequisites: the booking from Demo 1 (note its reference), and reviewed identity linking by a member of staff.

1. Staff desk, **Link patient identity** (`POST /api/staff/identities`): enter the booking reference and a synthetic reviewed identity record.
2. New call (a new call id, no memory of the first): say "Reschedule my appointment". The assistant asks for the six-digit code and patient number and discloses nothing.
3. **Failed verification:** speak the patient number with a wrong code. The assistant says it could not verify. Say "What is my appointment reference?"; still nothing is disclosed. Three wrong attempts for a recognised number lock verification for ten minutes.
4. Reception, **Caller verification** (`POST /api/staff/access`, scope `reschedule`): issue the one-time code. The caller speaks the patient number and code. The assistant offers a new time; say "yes confirm". The reference stays the same and the old time is replaced.
5. Ask "What should I bring?" and a preparation question; the answer is read from the approved guide with its source and version (Hindi caller: Hindi guide). Ask "What do I take for fever?" to hear the deflection and request staff. In a fresh call, ask something the guide does not cover to hear the abstain and staff offer.
6. Optional: withdraw a guide version under `POST /api/staff/guides/{id}/{version}/withdraw` and ask again.

| Part | Status |
|---|---|
| Wrong code refused, nothing disclosed, expired or wrong-purpose code refused | Verified here [SD-03, SD-07, SD-08, CT-04] |
| Verified reschedule, lost response changes once, rejection keeps the appointment, notices replaced | Verified here [RE-01 to RE-06, TF-05] |
| Revoking access mid-call blocks the confirmation | Verified here [RE-08, SD-09] |
| Guide answers in both languages with audited source and version; abstain, conflict, withdrawal, expiry | Verified here [KN-01 to KN-20] |
| Clinical questions get the approved deflection, administrative ones do not | Verified here [AS-05 to AS-10] (Hindi wording needs native-speaker review) |
| Cross-call continuity after an API restart | Verified here [F-00 to F-07, subprocess] |
| Spoken digits through real speech recognition, Hindi voice | Needs the stack |

## Demo 3: urgent disclosure with two-way transfer and an unavailable-staff fallback

*Requirements shown: 05, 06, 08.*

Prerequisites: two staff logins signed in at `/staff` in two browser profiles, one with a microphone; headphones to avoid feedback. Every desk is the same, so either can take the call.

1. **Two-way transfer.** Start a call and request a booking so an offer is pending. Say "I have chest pain and need help". The booking pauses (a later "yes confirm" does nothing), the caller hears that staff are being alerted, and both desks turn red with urgency, reason, what the caller last said and a short summary (no codes or dates of birth). One desk chooses **Accept and talk**; the other stops ringing and shows who has the call. The caller's status moves from "Staff accepted" to "Staff joined" only when LiveKit sees an active, unmuted microphone. Speak a different phrase in each direction and compare what each person heard. Then press how it ended: **Sorted out on the call**, **Booked or changed a visit**, or **I will call them back**, which puts the caller on the call-back list as yours.
2. **Unavailable staff, timeout.** Repeat, but accept without granting microphone access. At 90 seconds the call goes back to every desk (**Waiting for staff**) and the caller hears the transfer update. Either desk accepts and joins, then presses how it ended.
3. **Nobody at a desk.** Repeat with no one accepting: after a minute the phones subscribed to `PAGER_URL` get a push, and again at three minutes.
4. **Hang-up and failure.** End the call before anyone joins: the handoff reads "Call ended" and can be resolved for the record. Stop Ollama and say something ambiguous: the call goes to staff with "Safety screening unavailable".
5. On *Calls* the row says why they called, what happened and what is left to do. Every event (`requested`, `alerted`, `accepted`, `token_issued`, `joined`, `fallback`, `resolved`) is in `GET /api/staff/calls/{call}/timeline`, in order.

| Part | Status |
|---|---|
| Urgent phrase pauses booking without the model; EN and HI red flags; negation; distress during intake, visit, report lookup | Verified here [RF-01 to RF-09, AS-01 to AS-04] |
| Every desk alerted, first to accept takes it, accept grant bound to its own call under concurrent urgent calls, 60 s microphone-only token | Verified here [HO-02, HO-06, HO-07] |
| Fallback: timeout, phones after a minute, pickup by another desk, hang-up, resolve | Verified here [HO-03, HO-08 to HO-15] with LiveKit participant state mocked |
| Staff packet content, history and transcripts without secrets | Verified here [HO-01, SD-01, SD-14, DB-09] |
| Real two-way audio with two desks: listen, join in, take over, lose the microphone, pass to the other desk, finish, hand back | Run on the live site on 24 December 2026: `node tests/browser/live-supervision.mjs`. Tones, not people. The 90 s wait was not part of it. |
| Two physical devices | Needs hardware (see README). Not run. |

## In-hospital coordination: visit day, records and callbacks

*Requirements shown: 03, 06, 08.*

1. Staff issue a patient-only **Manage visit** code for a booking dated today. The caller says "Check me in", verifies, says "yes confirm", then "queue status". Staff use **Start visit** and **Complete visit**.
2. Start the lab and billing sources (`docker compose -f compose.yaml -f compose.sources.yaml up -d --build`), set a status with `demo_source.py set`, and ask "Where is my report?" and "What is my bill status?". Stop `lab`, read again: the last verified value and its time are reported with the outage.
3. After the visit is completed, a later call asks to "follow up on my visit" and requests a callback. Reception sees it in **Visit desk**, records the contact outcome and closes it; the patient can ask for the outcome.
4. Check the call's row and what was said on *Calls*: private answers are masked. Watch the stream survive a dropped connection (cursor resume) in the console.

| Part | Status |
|---|---|
| Check-in, queue position, start and complete visit | Verified here [VS-01 to VS-03, IN-05] |
| Bill and report status labels, source outages and recovery | Verified here [VS-04, TF-15 to TF-17] |
| Follow-up callback and its staff event | Verified here [VS-05 to VS-07, DB-13] |
| Phone-channel status inquiry with a spoken code (no carrier) | Verified here [CT-05, CT-06] |
| Switching between open calls, late responses, updates beyond 50 events | Headless Chrome with synthetic network traffic: build `apps/web` and run `node tests/browser/timeline.mjs` from the repository root. Requires the locked dependencies in `tests/browser` and installed Chrome. |
| Event stream resume and reset, role-masked frames | HTTP and database frame checks [DB-02 to DB-08, SD-15]; no browser drop test exists |
| Carrier audio, real number, dashboards in a browser | Use `check_phone.py` for simulated Exotel audio and `check_journey.py` for browser checks. A handset test also requires a configured ExoPhone. |

## Waiting list, free times on the caller's screen, and Departments

1. **Earlier calls.** For a demo with history on the Calls page, run
   `docker compose run --rm tools seed_calls.py`. It plays nine short
   calls through Vocura's real turn handler against the hospital: bookings in English and Hindi, a move, a cancellation
   with a code, guide answers, an unanswered question, a caller who hung up waiting, and one urgent call (written directly,
   so no desk is alerted). Each one is moved back to a time today or yesterday. `--remove` takes them out again and
   cancels the appointments they booked.
2. **Free times while the caller talks.** On the caller page, ask "Book a skin doctor for Monday". The doctor, the free
   times grouped by day and the time on offer appear under the call as Vocura reads them out. No patient data is shown.
3. **The waiting list.** In the hospital front office (port 8100), block every open time for one doctor on a day.
   Call and ask for that doctor on that day. Vocura says the day is full, offers the first free time after it, and on
   "yes confirm" books it and puts the caller on the waiting list. The caller's slip shows "Waiting for a time on ...".
   Now cancel any appointment on the wanted day in the hospital front office (or unblock a time). Within about
   3 seconds Vocura moves the appointment there, releases the backup time, and the hospital texts the patient:
   "Good news! A time opened on the day you asked for." The call's steps show the move, and the
   Departments page lists the request as "Moved and texted".
4. **Departments.** The desk's Departments page reads left to right: up to three things worth doing (a department
   over 85% booked this week, doctors with free times for walk-ins, callers to call back), one card per department
   (patients, seen, waiting, free and the week's fill), then that department's doctors, then the chosen doctor's
   patients with notes: new to the hospital, last visit and doctor, lab work from it, missed visits, money owed,
   preferred language, moved up from the waiting list. **Print** prints only that list.
5. **A dropped call.** On the caller page, ask to book General Medicine for Friday, give the mobile number and date
   of birth, then hang up before choosing a time. Call again from the same browser: the receptionist says "Welcome
   back, ... Your last call ended before we finished booking General Medicine for Friday. Shall we carry on?" Say yes
   and it offers the next free time on that day. Say no instead and it starts afresh. The Calls page tags the second
   call "Called again".

## Failure branches that can be induced

Ollama stopped -> "Safety screening unavailable" handoff and guide abstain [AS-04, KN-11]. A write failure before commit rolls the transaction back. The turn returns 503 and the lookup reports `unknown`. If the response is lost after commit, the lookup returns the original booking and a retry of the same turn retains its reference [TF-03 to TF-05]. Lab or billing source down -> last verified value with its age [TF-15]. SMTP relay failure -> email retries until the message is no longer current. Restart the API during a booking -> the `check_restart.py` interrupted-write row [F-06, F-07].

## Automated checks to run before a demo

The API tests run in a separate copy: see [Tests](../README.md#tests).

```powershell
cd apps/web; npm run build; cd ../..; node tests/browser/desk.mjs; node tests/browser/timeline.mjs; node tests/browser/patient-orb.mjs
docker compose exec -T api python check_eval.py --output /tmp/eval.json
docker compose exec -T api python check_routing.py
docker compose exec -T api python check_restart.py
```

`check_restart.py` and `check_eval.py` need only PostgreSQL and the service environment, not Ollama or LiveKit.

## Validate staff audio on two devices

Use a synthetic caller and two consenting participants with headphones. Use separate browser profiles for the patient and for two staff desks. The staff page is `/staff`; any staff login works, since every desk is the same. The patient page is `/`. The caller sees a monitoring disclosure before starting.

1. On a configured demo host, set `VOCURA_MEDIA_IP` to the LAN address reachable by both devices. Set `VOCURA_TLS_CERT` and `VOCURA_TLS_KEY` to a certificate and key for the LAN hostname. Both devices must trust the certificate. Start the LAN stack with `docker compose -f compose.yaml -f compose.lan.yaml up -d --build`. Open `https://HOST:5443/` on device A and `https://HOST:5443/staff` on device B. Use working speech providers. Check signaling at `/media` and media connectivity on TCP 7881 or UDP 7882 if the room fails to connect.
2. Start an English or Hindi patient call on A. On B find the matching call under **On the line**. Click **Listen**. B should hear a fresh phrase from A and receive no microphone prompt. Confirm that A sees the staff-listening notice and still gets a response to a public reception question. Check the call timeline for the listen grant and the subsequent connection. Click **Leave the call** and check the departure.
3. Click **Join** on B and allow microphone access. Speak different, unpredictable phrases on A and B and have each participant repeat the other's phrase. Confirm that an ordinary patient request still reaches reception. Leave before switching modes.
4. Click **Take over** during an AI response. Confirm that the AI stops and the staff queue reports a connected microphone. Exchange new phrases in both directions. Say “book an appointment” on A while staff are connected. Check for silence from the AI and no new booking. Click **Mute staff microphone** or disconnect B. Hardware silence alone can leave the published track marked active.
5. Verify **Connection lost**. Click **Enable staff microphone** or rejoin with the same account within 15 seconds of detected loss. Verify **Joined** and exchange fresh phrases. Repeat the loss for longer than 15 seconds. Check that the call goes back to every desk. A request accepted without a functioning microphone should reach fallback after 90 seconds. Allow the monitor and dashboard polling intervals for state display.
6. In a fresh call, on A start a booking and say “Mujhe saans nahi aa rahi.” Check the acknowledgment. On B accept with **Accept and talk**. Repeat the disconnect test. Check that ordinary reception stays paused through fallback and reconnection. From the second desk accept the fallback, exchange phrases, enter a synthetic outcome and resolve it. Leave the staff room. On the still-open call click **Hand back to Vocura**, then ask a new public question. Check the timeline for resolution followed by explicit hand-back.
7. Repeat the test from a handset using the [Exotel Voicebot setup](../README.md#inbound-phone-calls). Check the staff join tone, the two phrase exchanges, staff disconnection, and hand-back. Record handset and browser results separately.

Record commit, call ID, device and browser versions, mode, observed timestamps, whether A heard B and B heard A, AI interruption, caller notices, and the timeline events. A published microphone or an audit entry alone establishes no evidence of audible speech. Use synthetic phrases and omit credentials, tokens and verification codes.
