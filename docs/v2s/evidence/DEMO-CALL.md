# The hackathon demo call on both engines

25 December 2026. Typed turns with invented details, the test stand-in hospital with the real weekly schedule, and the local model (`qwen3.5:4b`). No voice was tested here.
Tests: `services/api/test_demo_call.py`.

## Dates: what to say on Monday 28 December

No eye doctor works on a Friday evening. In the lab's hospital on 25 December, the free eye times from five o'clock were:

| Day | Doctor | Free from 5 PM |
|---|---|---|
| Mon 28 Dec (demo day) | Dr Mehta | 17:30 |
| Tue 29 Dec | Dr Shah | 17:15, 17:45 |
| **Wed 30 Dec** | Dr Mehta | 17:00, 17:15, 17:30, 17:45 |
| Fri 1 Jan | none | none. Mornings only |
| **Mon 4 Jan** | Dr Mehta | 17:00, 17:15, 17:45 |

On Monday, "Monday" alone means that same day. So the demo should name its dates:

> "I need an eye appointment for my mother after five on **Wednesday the thirtieth of December**. Is parking free?"
> (interrupting the offer) "Actually, **Monday the fourth of January**. Hindi mein bataiye."

With "Friday the first of January" the engine now says that nothing is free after five and offers the closest time that day.
Check the free times again before the demo: the lab's own bookings use them up.

## Before the fixes

| What the caller did | Legacy | Event |
|---|---|---|
| Asked about parking in the first sentence | Not answered | Not answered |
| "After five on Friday", none free | Asked which doctor, and never booked | Offered a waiting list, without a word about "after five" |
| "Friday the first of January" | Read as a weekday only | Lost the day and the time |
| "Hindi mein bataiye" after a correction | Ignored | Ignored |
| Changed the day | Kept asking which doctor | New offer, correct |
| Yes, then the same turn sent again | Nothing booked | One booking, and the same answer |
| Asked for a person | Staff called | Staff called |
| **Booked in three versions of the call** | **0 of 3** | **1 of 3** |

The guide does not say whether parking is free, so the desk says where it is and that it cannot verify the charges.

## Found while testing harder wording (event engine)

- Naming another doctor and asking something in the same sentence crashed the turn. This bug was older than this work.
- "Monday, the fourth", with a comma, was read as the coming Monday.
- "Something in the morning instead" still searched after five.
- "It's for my father, not my mother" lost the whole request.
- A yes after a turn with a side question had to be said twice.
- A yes after a cleared offer was answered with "How can I help you today?"

- "My mother needs an eye doctor" was not taken as a request.
- "A bit earlier that day" got an unrelated answer.

All eight are fixed and tested. A yes still books only the offer that was heard last.

## After the fixes

The event engine books all three versions of the call and the Wednesday version, once each, with the changed day and in Hindi. Legacy still books none of them, because it keeps asking which doctor.

## Independent review

Two rounds by a reviewer who did not write the code. Neither round found a way to book without a yes, or an emergency that was missed.

- **Round 1:** 8 faults, 5 of them made by the fixes above. All fixed.
- **Round 2:** 5 more faults, all fixed and tested with the reviewer's own sentences (`RecheckTests`, `WordTests`). The worst one: a full date with nothing free ("Sunday the third of January") was replaced by an earlier day, which could then be booked. The desk now says that nothing is free on that date and offers only that day or a later one, or asks for another day.
- These last fixes were tested by their author only. The reviewer has not seen them.
- **Changed on purpose:** when the caller has named a day that is full, the desk with natural replies no longer adds them to the waiting list by itself. It offers the closest time instead.

## Live calls (25 December, event engine, real audio from Chrome)

Five calls. The first three did not complete the demo, the last two did. Nothing was booked wrongly in any of them.

| Call | What happened |
|---|---|
| 1, English date and "Hindi mein bataiye" in one breath | Interrupted in 570 ms and switched to Hindi. The date was written in Hindi letters ("मनडे द फ़ोर्स ऑफ़ जैन्यवरी") and was not understood. Fixed |
| 2, the same after the fix | Understood, and offered Monday 4 January in Hindi. Then Chrome lost its audio connection for a moment, so the reply was not heard. The desk apologised, repeated the offer and did not accept the yes |
| 3, the correction in Hindi | "हिंदी में बताइए" was written "हिनदी में बताइय" and not understood. Fixed |
| 4, the correction in Hindi, on a cooled PC | **Passed.** One booking, Monday 4 January at 17:00, and staff asked |
| 5, both languages in one breath, on a cooled PC | **Passed.** One booking, Monday 4 January at 17:15, and staff asked. The connection dropped during the confirmation, which was then said again |

- **Dropped connections.** In these calls the page often left and rejoined after 85 to 130 seconds. The cause was most likely the test's fake microphone. Between sentences it sent no packets at all (the server's count stood still for over a minute), LiveKit rated the line "lost" and rejoined. With faint room noise added, three of three calls ran without a drop on the normal TCP route. The UDP trial did not help and is switched off. Not proven with a real microphone: check this in the first rehearsal. A muted microphone was not tested.
- **After that change**, with the newest spelling fixes: **3 of 3 calls passed**. First sound after the correction 3.1 to 5.3 seconds, silence after the interruption 0.67 to 0.90 seconds.
- **Time on the cooled PC.** First sound 6.8 and 7.4 seconds after the first sentence, about 5 seconds after the correction, 1.6 to 2.4 seconds after short answers.
- **Slow first sentence, found and fixed.** Writing down the first sentence took 3.6 to 73 seconds for the same 6 seconds of sound, with the PC otherwise idle. One call failed because of it. Heat was not the main cause. After the last word the English recogniser read the leftover silence as new speech, invented "Thank you for watching" and retried up to five times. `local_speech.py` now stops when only silence is left (25 dB below the voice) and limits the length of a short sentence. 14 recordings: 2.1 to 5.8 seconds each, nothing invented, nothing lost. Both engines use this code. All 334 voice tests pass.
- **Calls with this fix: 2 of 2 passed**, offered and booked 17:00 on 4 January. In the second the phone number and birth date were spoken as well, so nothing was typed. First sentence written down in 3.4 and 5.2 seconds, first sound after the correction 4.8 and 2.0 seconds, silence after the interruption about 0.6 seconds, no dropped connection.
- **Words nobody said.** "See you next time" after a sentence came from the same fault. Not seen since the fix.

## Which correction to say

The local recogniser, 32 new recordings of each line with different speed, pauses and noise (computer voices, not a real speaker):

| Line | Date and language understood | Wrong date |
|---|---|---|
| "नहीं, सोमवार चार जनवरी को। हिंदी में बताइए।" | **30 of 32** | 0 |
| "Actually, Monday the fourth of January." and "हिंदी में बताइए।" in one breath | 25 of 32 | 0 |

Use the Hindi line in the demo.

## Full test run on this code (25 December)

Everything passed: 1,321 API tests under both limit settings (3 expected failures), 334 voice, 39 hospital. Practice conversations with the real model: legacy 23 of 30, event 25, event with natural replies 26, each with one or two model timeouts. These are known conversations, not an unseen set. The shadow comparison again reported a different offer in D27 (known limit in STATE.md).

## Rehearsal

`.runtime/v2s/Rehearse-on.cmd` starts the event engine, `Rehearse-reset.cmd` gives the booked time back, `Rehearse-off.cmd` returns to legacy. They use one invented patient: Kamala Rao, 90000 12345, born 14 April 1955. Tried once with typed text: booked 4 January 17:00, then given back. The change to Hindi works only when it is spoken, not typed.

## Still open

- **A cancelled time is never offered again by the desk, on both engines.** `waitlist.choices` skips every time that has a booking row, and `bookings` allows one row per doctor and time, cancelled rows included. So also a visit cancelled on a call hides its time. In three of the calls above the desk therefore said that nothing was free after 5 PM on 4 January, because earlier test calls had used those times. The repair needs a changed database constraint, so it waits until after the demo. The test now clears the time of its own rows. After a rehearsal by hand the times must be cleared too, or the next rehearsal is offered another time.
- **A time cancelled by the front office is not offered again.** The desk keeps its own booking active when the hospital cancels the visit, and goes on treating the time as taken. Older than this work. Not fixed before the demo, because a late update from the hospital could then cancel a valid booking. For rehearsals the test clears its own rows.


- **"Yes, 2 January"** while the phone number is read back is taken as the visit day. Found by the reviewer, left as it is.

- **Speed.** A sentence that was not heard before takes about 2.5 to 3 seconds, mostly the safety screen on the local model. Short answers take 0.1 to 0.4 seconds. The time for hearing and speaking comes on top.
- **Load.** With other tests running, the safety screen passed its 8 seconds and the call went to staff. Run nothing else on this PC during the demo.
- **Permission.** The desk checks the patient's phone number and birth date, but does not ask whether the caller may book for the mother. The plan asks for this.
- **Romanized yes.** "haan, pakka karein" in Latin letters gets the offer read again. The same words in Hindi letters book it.
- **Voice.** The interruption, the staff audio and the hang-up were not tested here.

## Rehearsal by the owner, 26 December (event engine, typed, microphone muted)

Reported by the owner. Not yet investigated: no logs read, no tests run, no code changed.

| Step | Result |
|---|---|
| Parking question in the first sentence | As expected |
| Permission question, phone number read back and confirmed | Accepted |
| Next question | **Asked for a first name instead of the date of birth** |
| "Kamala", then "Kamala Rao" | **Neither matched** |
| Call ended and restarted on purpose to try "new patient" (it did not drop), then the full name | Accepted and confirmed |
| "Fourteenth of April nineteen fifty-five" | **The assistant stopped at once and staff were queued.** No offer |
| Booking | None made |

**Not tested:** speech recognition, interrupting the offer, sound to and from staff, the staff card clearing after hang-up.

Possible cause, from reading the code earlier, not confirmed: the number may have two records with the same first name. Then the desk asks for a name and cannot choose between them. Registering the same person again goes to staff on purpose, because a record already exists.
