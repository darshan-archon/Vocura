# VOCURA · Monday 28 December · browser demonstration

**Use invented patients only.** One operator at the desk, one caller with a headset, one person recording outcomes. Keep private screens, credentials, verification codes and patient identifiers out of the projection and recording. Reserve the lab on the [board](AGENT_COORDINATION.md#lab). End every call before switching. Use the frozen, rehearsed build.

## 1. Start before the audience arrives

1. On the prepared Windows laptop, use the V2S lab only. If stopped, use the parent `Start-V2S.cmd` shortcut and wait for readiness. From this repository open [Test-Engines.cmd](../../Test-Engines.cmd), choose **3** for event with natural replies. Verify `engine=event natural=1` in the window. Opening browser tabs alone proves nothing. Leave the lab window open.
2. **Choose the engine before creating test bookings.** Options 1–4 and 6 run test-patient setup that can cancel earlier visits for the rotating demo patients. Never switch or reset between A and B. Avoid the duplicate Kamala record. Prepare a separate verified returning patient with a future visit as backup. Stay on port 6173.
3. Open [patient](http://localhost:6173/) and [staff](http://localhost:6173/staff) in separate sessions. Sign in privately. Check microphones, speakers, a two-way headset exchange, [hospital schedule](http://localhost:9100/) and a spare slot within 14 days. Keep three labelled local recordings ready. Default to local speech and local inference. Use Groq only after Sunday's decision and a successful rehearsal of that exact configuration. The menu alone starts local mode.

## 2. Show the three required journeys

| Journey | Say and do | Verify before moving on |
|---|---|---|
| A · Register and book | “I’m a new patient. I need an eye appointment.” Give an unused synthetic phone, name and birth date when prompted. Answer intake questions. Pick a day and hear the complete offer before “Yes, confirm.” | One new patient, correct intake and exactly one confirmed appointment in the hospital. Save its reference privately. End call. If identity is ambiguous, stop and use the A recording. |
| B · Move and prepare | Start a new call as the **same patient**. “Please move my appointment to another day.” Complete identity and any requested code privately. Hear and confirm a different available slot. “What should I bring for this visit?” | Check the original time changed once, no duplicate, and the guidance agrees with the approved guide. If no visit is found use the prepared returning patient or B recording. Never bypass verification. |
| C · Urgent handoff | In a fresh simulated call say “I have chest pain.” The desk operator accepts and takes over. Exchange “Blue door” and “Green chair.” Hang up. | Booking stops, urgent alert and appropriate safety message appear, staff see reason, urgency and summary. Both voices reach the other side, bot is silent, card clears and timeline remains. If unsuccessful, stop and show C recording. |

## 3. Optional bilingual family call

“I need an eye appointment for my mother after five on Wednesday the thirtieth of December. Is parking free?” Check that the parking answer preserves the visit request. At **“Do you have your mother's permission to make this appointment?”** say **“Yes, I have her permission.”** This authorizes only the request. Verify the supplied test patient separately. Interrupt the offer with “नहीं, सोमवार चार जनवरी को। हिंदी में बताइए।” Hear the full corrected time **after** 17:00 on Monday 4 January before “हाँ, पक्का कर दीजिए।” Confirm one booking. Ask for a person and check both audio directions.

## 4. Recovery and recording

- If speech or booking status is unclear, check the hospital and timeline before retrying. Never repeat a write to recover missing audio. If the caller disconnects, check the desk and assign any unresolved alert.
- **Groq off** after all calls end and the operator has the lab. If hosted mode was enabled, run the following from PowerShell and verify local mode on a fresh call. If it fails, use the recording.

```powershell
wsl.exe -d VocuraLocal -u root --cd /mnt/g/Vocura-local/Vocura-2.0-S -- bash tests/v2s/v2s.sh hosted-off
```

- If the event engine fails, option **1** selects legacy. Use only a rehearsed legacy flow. It previously failed the family call. Never switch mid-journey.
- For each A/B/C clip, capture audible patient and staff audio where applicable, outcome, timeline and hang-up. Record build, mode, first useful reply delay, dropped audio and failures privately. Replay all three files offline before presenting. Label recordings clearly. This sheet describes rehearsal steps, not passing results.
