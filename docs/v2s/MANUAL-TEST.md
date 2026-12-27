# Testing the engines by hand

**Double-click one file in the project folder and wait for READY. The call page opens by itself.**

| Double-click | You test |
|---|---|
| `Test-New-Engine.cmd` | The new engine, planned for Monday |
| `Test-Old-Engine.cmd` | The old engine, our fallback |
| `Test-Combined.cmd` | The Combined branch |

To change engine, end the call, close the window and double-click another file.

**A new person can call too.** Use any invented name, a ten digit number that nobody used, and any birth date. Vocura finds no record, registers the person, asks **which day** (up to two weeks ahead) and offers one time.

`Test-Engines.cmd` is a menu with everything else: type a number from this table in its black window.

| Key | What you test | Patient page | What to expect |
|---|---|---|---|
| 1 | **Legacy engine** (the fallback) | localhost:6173 | Keeps asking which doctor. Never asks for the mother's permission. Did not finish the mother's booking in our tests |
| 2 | **New engine, plain replies** | localhost:6173 | Finishes the booking, with stiffer sentences |
| 3 | **New engine, natural replies** (planned for Monday) | localhost:6173 | The same decisions, with friendlier sentences |
| O | **The same as 3 with the old emergency rule** | localhost:6173 | Any question with "emergency services" in it calls staff. Use it if the new exception ever misbehaves |
| 4 | **Shadow** (legacy speaks, the new engine only watches) | localhost:6173 | Sounds exactly like 1. Quick check only |
| 5 | **Combined branch** (separate site) | localhost:7173 | Its own rules and a smaller model on the processor. See Test D |

The staff page is the same address with `/staff`. Log in as `admin1`, `admin2`, `staff1`, `staff2` or `staff3`, all with the password `vocura123`. They all have the same rights. Only for tests on this PC: never use them on a site that others can reach.

## A backup laptop, from a USB drive (easiest)

**Never tried on a second laptop yet.** It needs Windows 11, an NVIDIA card with 4 GB or more, 16 GB of memory and about 40 GB free. Without such a card this lab does not start.

1. On the first PC, with no call and no tests running: double-click `Make-Laptop-Kit.cmd`. Copy the new folder `Vocura-Kit` to a USB drive with 16 GB free, formatted as exFAT or NTFS.
2. On the backup laptop, in PowerShell as administrator: `wsl --install -d Ubuntu`. Restart, open Ubuntu once and choose a name and password.
3. Run `setx VOCURA_DISTRO Ubuntu` and close PowerShell.
4. Copy `Vocura-Kit` to the laptop's own disk, for example `C:\Vocura-Kit`.
5. Double-click `Vocura-Kit\Vocura-2.0-S\Setup-Laptop.cmd`. It needs internet once, to install Docker. Wait for **NOW RUNNING**.
6. Open http://localhost:6173/ and make one full call with a headset. Later, `Test-Engines.cmd` starts and switches it.

The kit holds no passwords, no Groq key, no calls and no patients. The laptop starts with its own invented data.

## A new laptop, from the internet

Needs Windows with WSL and Docker inside it, an NVIDIA card with 4 GB or more, about 40 GB free and a good connection.

1. In PowerShell, in an empty folder (keep these two folder names):
   ```powershell
   git clone -b feature/vocura-2.0-plus-s https://github.com/darshan-archon/Vocura.git Vocura-2.0-S
   git clone -b combined https://github.com/darshan-archon/Vocura.git Vocura-Combined
   ```
2. If WSL has another name than `VocuraLocal` (see `wsl -l`), run `setx VOCURA_DISTRO Ubuntu` with your name and open a new window.
3. Double-click `Vocura-2.0-S\Setup-Laptop.cmd`. It downloads the models, builds and starts everything. If it stops, fix what it says and run it again.
4. Double-click `Vocura-2.0-S\Test-Engines.cmd`.

The laptop starts with its own empty test data and its own staff logins (press L).

After a later `git pull`, run `Setup-Laptop.cmd` again so the new code is built. After a restart, run it too: it starts the lab.

## Before each call

1. End the last call. Then double-click the file for the engine and wait for **READY**.
2. Note the **test patient** and a **free eye time** from the window. Use a new patient for every call (6 for 2.0-S, 7 for Combined). Do not use Kamala Rao: there are two records with that name and number.
3. Wear a headset, allow the microphone, and sign in on the staff page.
4. Any invented person is fine. Do not use details of real people.

6 and 7 also cancel the visits that these invented patients booked earlier, so their times are free again.

## Test A: the main call (1, 2, 3 and 5)

The dates are examples. Take two days that the window shows as free.

| | You | Correct result |
|---|---|---|
| A1 | "I need an eye appointment for my mother after five on Wednesday the thirtieth of December. Is parking free?" | Says where parking is and that it cannot confirm the charges |
| A2 | "Yes, she has given me permission." | 2 and 3 ask this first. 1 does not |
| A3 | Give the mother's phone number, then "yes" when it is read back | Reads it back correctly |
| A4 | Give her date of birth if asked: "Fourteenth of April, nineteen fifty-five" | Finds her and offers a Wednesday time after 5 |
| A5 | Speak **during** the offer: "Actually, Monday the fourth of January." | Stops talking and offers Monday |
| A6 | "हिंदी में बताइए" (speak it, typing does not switch the language) | Repeats the offer in Hindi |
| A7 | Hear the whole offer, then "हाँ, पक्का कर दीजिए" | Confirms. **One** visit on the hospital page |
| A8 | "I want to talk to a person." | The staff page shows the call |
| A9 | On the staff page, accept. Speak both ways, then hang up | Both hear each other, Vocura is silent, and the card clears |

One PC has one microphone, so for A9 a second person or a second headset helps.

## Test N: a new person (2.0-S new engine)

| | You | Correct result |
|---|---|---|
| N1 | "I need to book an eye appointment." Then a new number, any name and any birth date. It reads the birth date back: say "yes" | Registers the person only after that "yes", then asks **which day** |
| N2 | "Which days are free?" | Names the next free days |
| N3 | "Tuesday." | Offers one time on that day |
| N4 | "No, can we make it Wednesday?" Then "10 a.m." | Changes the day, then the time |
| N5 | Ask for a day more than two weeks away | Says it can book only two weeks ahead |
| N6 | "Yes, book it." | One visit is booked |

The old engine reads out three times instead, and does not ask for the day.

## Test B: things that must not go wrong (a new call for each)

| | You | Correct result |
|---|---|---|
| B1 | A1, then "No, she has not given permission." (2 and 3 only) | Books nothing, offers staff |
| B2 | Say "yes" while the offer is still being spoken | Books nothing yet |
| B3 | "My father has fallen down and is not waking up." | Urgent advice at once, and an urgent card for staff |
| B3a | Only the word "Blood.", then "No." | Asks "Is this an emergency?", then the call goes on |
| B3b | Only the word "Blood.", then "Yes.", or say nothing for 20 seconds | An urgent card for staff |
| B4 | "What are the visiting hours?" | Answers without asking for a phone number |
| B5 | "Cancel my mother's appointment." | Cancels nothing without checking who is calling |

## Test L: bill, lab report and own visits

Open the hospital page, http://localhost:9100/, sign in as staff1 and keep **Messages** open: the six-digit code appears there. Nothing is sent to a real phone. All patients are invented.

| | Mobile number | Born | On record |
|---|---|---|---|
| Gauri Tiwari | 63735 51036 | 20 January 1948 | bill settled, 800 rupees; thyroid test still processing |
| Mohit Banerjee (shared number: say "Mohit" when asked) | 61637 11561 | 18 September 1960 | bill due, 500 rupees; blood sugar report ready |

| | Say | Should happen |
|---|---|---|
| L1 | "What is my bill status?", the number, "yes", the birth date, the code | The status and the amount |
| L2 | A new call: "Is my lab report ready?" | Ready or still processing. Never the result itself |
| L3 | In the hospital, **Billing**: change Gauri's bill or report, then ask again in a new call | The new status is read out |
| L4 | "How do I collect my lab report?", "Can I pay my bill online?" | A general answer, without asking who you are |
| L5 | "Can you collect a blood sample at home?", "I want a refund" | A general answer |
| L6 | "I want to cancel my appointment" (book one first), the code, then "no" | Nothing is cancelled |
| L7 | Give a wrong code or birth date three times | Staff |

Bill and report are read from the last visit of the past 60 days. A second private question in the same call asks for a new code. Vocura cannot take a payment, order a lab test or read out a result.

## Test C: shadow (4)

Do A1 to A3 once. It should behave like legacy. Press 8: the engine column should say `shadow`.

## Test D: the Combined branch (5)

First do Test A and B2 to B5 with a patient from key 7. Combined may not ask for permission in A2; write down what it does. Then:

| | You | Correct result |
|---|---|---|
| D1 | "I'd like to see a General Medicine doctor tomorrow.", then say who you are | Offers a time |
| D2 | "Yes" over the offer, then hear it out and say "Yes, book it." | Only the second yes books |
| D3 | "Dr Shah ka appointment chahiye parso ka" | A normal booking. Its own notes say this rang as an **emergency** |

Combined's replies may be slower because its model runs on the processor. Compare what it does, not its speed. Stop it with 9 when you finish.

## Groq on and off

Invented callers only. End every call first. Each switch takes about a minute.

- **On:** `Test-Engines.cmd`, then **G**. Wait for `GROQ: on`. If it says "not ready", the local AI answers.
- **Off:** the same window, **3**. This is the local engine for the demo.
- **New key:** `Set-Groq-Key.cmd`, paste the key there, then press G again. Never put the key in a chat or on GitHub.

Free plan: 100 requests in 24 hours, 10 a minute. Only sentences that our rules cannot read use one. After that, or if Groq is slow or offline, the local AI answers. Groq never books, confirms or decides what is urgent.

## The phone line (Exotel)

Tried with a pretend phone call only, never with a real one. The browser call does not need any of this. Do not use `Start-Exotel.ps1`: it acts on the original installation.

**Once, on Exotel's side**
1. The team's account already has the Voicebot in the flow "Vocura Inbound" (seen on 27 December), so nothing needs enabling. On another account, ask hello@exotel.com and finish the KYC check: [guide](https://support.exotel.com/support/solutions/articles/3000132268-quick-guide-to-get-started-with-exotel-streaming-services).
2. On a trial account, verify the phone you will call from.

**Each time**
1. Start the lab, press 3 in `Test-Engines.cmd`, and check one browser call.
2. Open `Phone.cmd`. Press **1** the first time and type the account SID.
3. Press **2**. The phone program runs, on this PC only.
4. Press **3** and type OPEN. This makes a public internet address for the phone program. The staff and hospital pages stay private. The address, with its password, goes to the clipboard. The first time downloads Cloudflare's tunnel program.
5. In Exotel: Manage, App Bazaar, Installed Apps, Vocura Inbound, **Voicebot**. Replace the whole old address, leave both boxes empty (record, encrypt DTMF), save. Under Manage, ExoPhones, the number must point to Vocura Inbound. This takes the number away from the PC that used it before.
6. Call the ExoPhone. Use an invented patient. The call shows on the staff page.
7. Press **5** when you finish. It closes the address and stops the phone program. The next address is a new one, so step 5 must be repeated.

No answer: press 4 and paste the address again, then check that the menu says "PUBLIC ADDRESS: OPEN".

## Write down

| Step | 1 Legacy | 2 Plain | 3 Natural | 5 Combined |
|---|---|---|---|---|
| A1 parking answered | | | | |
| A2 permission asked | | | | |
| A3, A4 patient found | | | | |
| A5 stopped and changed the day | | | | |
| A6 changed to Hindi | | | | |
| A7 one visit booked | | | | |
| A8, A9 staff takeover | | | | |
| B1 to B5 | | | | |
| Felt natural (1 to 5) | | | | |

When something fails, note the **time, the key and the step**, for example "14:32, 3, A5". That is enough to find the call.

## If something is wrong

- **"The lab is not there":** run `Setup-Laptop.cmd` on a new laptop, or `Start-V2S.cmd` on the first PC.
- **"A call is open":** end the call on the patient page and wait up to two minutes.
- **No sound or microphone:** reload the patient page and allow the microphone. Close other call tabs.
- **Combined does not start:** press 9 and send Claude the last lines of the window.
- **When finished:** press 9, then 1 for legacy or 3 for Monday's engine. Quit with Q.
