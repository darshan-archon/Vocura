# Brief to myself: Vocura desk v2 and fast answers (17 Dec 2026)

## What the user asked

1. **One role.** No separate supervisor or triage nurse. Reception handles everything: urgent callers, listen, join, take over, settings.
2. **Follow-ups send themselves.** Reminders, after-visit and missed-visit messages are generic (no medicine, no diagnosis, no treatment advice, which the problem statement puts out of scope), so they go out without anyone approving them.
3. **No developer screens.** The Hospital link page (API paths, milliseconds) is for developers. This is a product used by hospital staff in real life.
4. **Transcripts of past calls.** Staff must be able to read what was said on any earlier call.
5. **Fully autonomous.** Vocura is the virtual receptionist. Do not mention a "front desk" anywhere in Vocura.
6. **Alignment.** Several layouts are off. The Appointments page should be like the hospital system's Book page: time rows, doctor columns, the patient's name, MRN and visit type in each cell.
7. **Add what is needed and suggest improvements** to the site.
8. **The hospital system is mine to change**: its screens, schema and seed. Add or remove anything.
9. **Speed.** qwen takes 1.3 to 1.7 s per caller sentence. Store the most common requests and answer them without the model.
10. **Quality bar.** Neat, simple, not wordy, not sloppy. A new person understands each screen without reading instructions.

Standing rules: push only to `charan's-branch`; never print keys or `.env`; fictional patients only; no local speech (Sarvam only, two keys); the name and MRN of the patient wherever a person appears; never claim to be human; don't delete the user's test records without asking.

## My freedom

I choose pages, layout, names, data and the hospital system's screens and schema, and I delete code and pages that no longer serve the product. I may add what a real reception needs. Not negotiable: no clinical advice in any text, no pretending to be human, no real data, no push to main.

## Product decisions

- **Desk role.** Every signed-in staff member can do everything. The sign-in page is a plain sign-in; with passwords off it signs in the demo receptionist in one click.
- **Urgent callers.** Every open desk rings at once (red band on every page, chime, title flash, pop-up). If nobody accepts within 60 seconds, phones (ntfy) ring too. The wall screen stays. No duty roster.
- **Messages.** Vocura sends them through the hospital on its own. The desk shows what went out and what is due next. A pause switch per kind exists for emergencies (a hospital may need to stop reminders on a holiday); it is not an approval step. Every text is checked for clinical wording.
- **Calls.** A Calls page lists every call: name and MRN, time, length, language and the outcome (booked, moved, cancelled, answered, passed to staff, urgent). Opening one shows the transcript, caller and Vocura line by line, with what Vocura did in the hospital in plain words and any staff handoff.
- **Hospital link.** Gone from the desk. A dot in the rail says the hospital records are connected; a banner appears only when they are not. The technical request log moves into the hospital system's Integrations page, where hospital IT would look, so the integration is still easy to show.
- **Wording.** "Vocura" for what the virtual receptionist did; "Hospital" for what hospital staff did in their own system. No "front desk" in the desk or in spoken replies.
- **Appointments.** The hospital-style grid: sticky time column and doctor headers, a cell per slot with name, MRN and visit type, violet edge for Vocura bookings, state as a small tag, open slots quiet.
- **Fast answers.** Before calling qwen, look the caller's sentence up in a table of common requests, keyed by what Vocura was waiting for (the stage) and the normalised sentence. A hit decides the intent at once. The urgency screen always runs first and a sentence with any urgent cue never uses the table. The table is seeded from the routing fixtures and evaluation calls, and grows from the model's own answers only after the same sentence in the same stage got the same answer several times.

## Order of work

1. Study: roles and permissions in the API, where turns are stored, how qwen is called and what already skips it, message texts, every "front desk" string.
2. Backend: one desk role, automatic messages with pause, call history and transcript endpoints, fast-answer table.
3. Hospital system: Integrations page with Vocura's activity and request log, seed and screen fixes.
4. Desk UI: sign-in, Live, Calls with transcripts, Appointments grid, Patients, Messages, Settings; remove Hospital link; wording; alignment pass at 1440 and 390.
5. Verify: unit tests (new ones for each change), routing and latency checks, browser tests, screenshots of every page reviewed, docs, then push.

## Done means

All suites pass with new tests for the changes, every page is screenshotted at 1440 and 390 and looked at, a measured latency before and after for common sentences, docs updated, and the work pushed to `charan's-branch`.

## From the organisers' own product (Cassette Labs "Frontdesk"), added 17 Dec

Their console has: live calls, a count of calls answered today and calls by hour, handoffs with the summary and a short timeline, a callbacks board (needs review, ready to call, in progress), a call list with "caller asked", reason, flags, channel and who handled it, top call reasons, and call reviews scored against scenarios. Handoffs go to named teams (triage nurse line, billing, diagnostics).

What we take, in our own form:
- **Calls page**: what the caller asked (first real request), the outcome, flags ("couldn't answer", "passed to staff", "urgent", "verification failed"), language and who handled it; today's totals and calls by hour at the top.
- **Handoff card**: the last few things the caller said, from the transcript, so staff never ask them to repeat.
- **Call back list**: callers who hung up before staff answered become a short list to call back and mark done.
- **Questions Vocura could not answer**: listed for staff, so gaps in the hospital's information are visible.

Where we go further than they show: Hindi and English on the same line, the hospital's live day book and records inside the desk, automatic reminders and missed-visit messages, urgent alerts that reach a wall screen and phones, private transcripts (codes, phone numbers and dates of birth hidden), and instant answers for common requests.

Kept different on purpose: one desk role (the user's decision), not separate nurse and billing lines.
