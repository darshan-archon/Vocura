# Voice and dashboard witness sheet

Sunday 27 December 2026 afternoon evidence check · Sunday evening demo freeze · Monday 28 December rehearsal of the frozen version.

**Starting status.** All three physical runs, both timings, the network recovery and recording playback are untested. Fill the sheet as you go. Keep failed attempts in sequence. Use “not measured” if a timing boundary cannot be heard.

## Set up two devices

Use two consenting people in separate rooms, each with headphones and a microphone. A plays the caller. B works Reception. Put both devices on the same trusted network. Get the ready LAN demo address and running version from Prashanth. Use the same HTTPS hostname and port on both. The documented port is 5443. On A open the root path `/` and look for **Call reception**. On B open `/staff`, sign in to the demo desk and open **Live**. Record any browser certificate warning, microphone denial or connection error verbatim. Have the owner resolve endpoint problems before timing.

| Setup | Fill once, update if it changes |
|---|---|
| Date, local time zone, demo version from owner | |
| A device, OS/browser version, input/output selected | |
| B device, OS/browser version, input/output selected | |
| Same HTTPS host and port, patient control visible, staff signed in | |
| Witnesses (initials), timing method, recording playback check | |

Use a different owner-approved synthetic patient fixture for each run, with an invented mother, caller and test contact. For example, the role-play names could be Mira Vale and her mother Tara Vale. Use the demo's identity and proxy-permission flow for the fixture. If it blocks the booking, record the prompt and stop that booking there. Keep credentials and verification codes out of evidence.

## Measure what the caller hears

Take both marks on A using the same recording timeline. Alternatively an observer can use a stopwatch at A and mark the times as approximate. Record seconds only to the precision the method supports.

| Metric | Start | Stop |
|---|---|---|
| First useful reply | Last audible syllable of A’s opening request after the greeting | Onset of the first audible words that answer the request or ask for a necessary detail. Skip greeting, filler, chimes and captions. Write the words heard. |
| Interruption to silence | First audible syllable of A’s correction **while the old offer is still audible** | Last audible sound of that old offer at A. Listen for the old offer resuming and note it if it does. If it finishes normally without yielding, mark failed interruption. If A missed the overlap, mark untested. |

Subtract start from stop for each interval. Keep raw time marks. If speech overlaps too much to identify an edge, record that observation and leave the interval unmeasured.

## Repeat the same call three times

1. **Check fresh availability.** Before each call, inspect current Eye/ophthalmology availability in the demo for Wednesday 30 December 2026 and Monday 4 January 2027 after 5 pm, India time. Record the available slot(s) or “none” with the time checked. Recheck the corrected offer against the current schedule before accepting. Use a fresh patient session for each run. If the schedule has no match, record that and any alternative offered. Agree explicitly before relaxing a preference.
2. **Start and time.** A presses **Call reception**, permits microphone access and waits for the greeting to finish. Say “I need an eye appointment for my mother after five on Wednesday, 30 December. Is parking free?” Take the first-reply marks. B can now check that this new call appeared under **On the line**.
3. **Interrupt the offer.** While the AI is audibly offering the original date, A says “Actually, Monday, 4 January. Hindi mein bataiye.” Take the interruption marks. Record the actual replacement date, time and language, or the exact point where the call failed.
4. **Confirm and retry.** After the permission and identity checks, listen for the corrected slot read-back. Say “Yes, confirm” once. Record the synthetic reference and check the appointment on B for that patient, date and time. Say the same confirmation again, then recheck the same appointment list. Expected result is one matching booking with the same reference. Keep both counts. If the desk cannot establish the count, mark it unverified and give the owner the call ID.
5. **Identify the right card.** A says “Please connect me to reception.” On B match the new handoff to A using the synthetic identity or call identifier plus a detail from **Read the call**. Note the matching evidence. If the match is ambiguous, stop before accepting. Choose **Accept and talk** on the matching request and allow microphone access.
6. **Prove takeover by ear.** A says a fresh two-word phrase and B repeats it. B chooses a different phrase and A repeats it. Write down what each heard. Once both succeed, B selects **We can hear each other**. While staff owns the call, A asks a public question such as “Where is parking?” Both listen through a measured pause (aim for 10 seconds). Record the actual interval, any AI speech and any unrequested action.
7. **Run 3 only, before hang-up.** Keep A online. On a separate Wi-Fi-only staff test device, or one with mobile data off, briefly switch B’s Wi-Fi off. If B is the demo host, use a separate staff client for this run so the host stays online. Note loss time, last audio and what A sees. Restore B’s Wi-Fi, note time and watch what actually happens. Try rejoining the same call with the same desk account. If requeued, match and accept the card again. Record automatic vs manual recovery, elapsed time, both screens, and any stale or duplicate card. Repeat the two fresh phrase checks and AI-silence check. A new call is a separate attempt.
8. **Hang up from A.** A presses **End call**. B watches the live desk without dismissing or resolving the card. Record when the active card and connected-call controls clear. A history entry may remain. If the active card persists, record the observed wait and whether a reload was needed.

## Actual observations

Use pass, fail or untested and a short piece of evidence for each check. Enter the actual time or exact error where relevant.

| Evidence | Run 1 | Run 2 | Run 3 |
|---|---|---|---|
| Attempt time, synthetic fixture, call ID | | | |
| Fresh slots for both dates and time checked | | | |
| Useful reply start / stop / elapsed seconds / words | | | |
| Interruption start / stop / elapsed seconds / old offer resumed? | | | |
| Corrected slot and language actually heard | | | |
| Consent, slot read-back and synthetic booking reference | | | |
| Matching appointment count after first yes / after retry | | | |
| Card match evidence and takeover state | | | |
| A to B phrase heard / B to A phrase heard | | | |
| AI silence interval, any AI words or action | | | |
| Network loss / restored / rejoined / evidence after recovery | Planned for run 3 | Planned for run 3 | |
| Hang-up time / active card cleared / residual controls | | | |
| Overall result, critical failure or untested step | | | |
| Witness initials and recording filename, if verified | | | |

## Backup recording and decision

Before a scored run, make a short throwaway screen recording. Enable the recorder's microphone and device audio. Play it back with headphones and check that both A’s own words and remote audio are audible. On B check that the recorder captures the desk, including the correct card. If using separate recordings, have A speak a shared sync word once B joins and keep both originals. Pause capture or omit sensitive sign-in and verification screens. Use only fictional details. Note any time gap so it is excluded from timing measurements.

Record a complete successful run when available. Save the caller and desk clips locally with the date and run number. Play back the actual files and identify timecodes for the interruption, matching card, phrase exchange and hang-up. Note exactly which checks the clips cover. A silent or unreadable capture cannot verify those checks.

For Sunday, report three consecutive witnessed passes only if each row supports it and the planned recovery was witnessed. Preserve earlier attempts if you start a new sequence. Label a wrong or duplicate booking, wrong card, failed takeover, one-way audio, AI speaking over staff, failed recovery or uncleared active card **CRITICAL FAILURE**. Record the failed step and its impact. For a critical failure, use **RECORDING FALLBACK — verified earlier run**, name the file, and disclose the failed live check. If playback or coverage is unverified, label **NO VERIFIED FALLBACK**. Take the evidence and running version to the Sunday check and use the owner's frozen version on Monday.
