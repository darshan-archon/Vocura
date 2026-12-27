# The owner's 20 calls in the night of 27 December 2026, and what was changed

New engine with natural replies, local model, real voice. Names and numbers from the calls are not repeated here.

## Faults and fixes

| Fault | Fix | Test |
|---|---|---|
| "अप्पॉइंटमेंट बदलना है" started a new booking | Misheard desk words are put right after the emergency rules (`heard.py`). The transcript keeps what was heard | `test_real_calls.NightCallTests` |
| Wrong page or "no confirmed information" for questions the guide answers | More words per page, no second model call when the page is known, pages of the model only if they share a word with the question. Other wordings: `reception/wordings.py` | the same, `test_wordings` |
| A question without a subject ("और उसे लेने के लिए क्या लाना होगा") lost its page | It is about the page just read, if no other question is open | `test_wordings.OnACallTests` |
| A sentence cut in two | Joined for hospital questions | `NightCallTests` |
| The phone number was asked again and again | After two hospital questions the booking is put aside | `NightCallTests` |
| "अड्डी रोग हु बाग" was taken for an emergency | Read as a department, only right after the department question | `NightCallTests` |
| "Are the outpatient clinics, pharmacy and emergency services open on national holidays?" called staff | Exception 1 below | `test_fewer_alarms` |
| "हा कुछ ठीक करे" at an offer called staff | Exception 2 below | `test_fewer_alarms` |
| "No" after a booking repeated the reference | "Thank you for calling. Take care." | `NightCallTests`, `test_wordings` |

Found by replaying the calls: a server error when a caller who waits for staff asks something the screen calls a booking. It came with the first version of these fixes, was never pushed, and has a test now.

## The two exceptions to the urgent alert (owner's approval, 27 December 2026)

`fewer_alarms.py`. **Clinical review needed before any real use.**
1. A complete, plain question about the hours or the place of the emergency department is answered. Every word must fit a closed grammar in English, Hindi or Hinglish. A symptom, a person, a request, "now", "tonight", "जल्दी", a second sentence, or anything urgent, clinical or for staff earlier in the call leaves the old rules in charge.
2. "(हा) कुछ ठीक करे" while a time is on offer: the offer is read again, once, with "If someone needs urgent help, say emergency." **It is never a yes.** The second time the usual screen decides. That these words were a misheard "पुष्टि करें" is a guess from the call (the caller said that two seconds later): 42 readings of seven confirmations by computer voices never gave them.

**Going back to the old rule:** letter O in `Test-Engines.cmd`, or `FEWER=0 bash tests/v2s/engines.sh natural`. The setting is `V2S_FEWER_FALSE_ALARMS`, off in the code and in legacy.

## Other wordings

`reception/wordings.py` maps words of three spellings (English, Hindi, romanized) to ideas and ideas to guide pages. It runs only after the emergency rules and the safety screen, can only choose an approved page, and names no page where something is happening to somebody (fire, a fall, stuck in a lift).

| Invented questions in other words | Old patterns | With the table |
|---|---|---|
| Set 1, used to build it | 101 of 195 | 192 of 195 |
| Set 2, first try, not used before | 37 of 100 | 73 of 100 |
| Set 2 after corrections | | 87 of 100, 2 wrong pages |

182 other sentences (bookings, answers, illnesses, accidents) must find no page in the table: all of them do.

The same author wrote both sets, so this is no independent test. What it does not know goes to the local model, as before.

## Speed

13 questions of these calls, real local model, nobody else on the PC, two rounds each. Commit `9354eac` against the new code (before the wordings table).

| | Before | After |
|---|---|---|
| Median | 6.2 s and 6.4 s | 3.3 s and 3.3 s |
| Longest | 9.4 s and 12.4 s | 5.5 s and 4.8 s |
| Model requests | 20 and 19 | 11 and 11 |

The emergency question took 0.1 s before (it called staff) and 0.2 s after (it is answered). The gain comes from the other fixes, not from the exception. The safety check itself still takes about 3 seconds of model time. If it needs more than 8 seconds, staff are called.

**Why it got slower during the night.** Four minutes of steady model work on this laptop: the processor ran at 78 to 86% of its base speed in the first 50 seconds, then at 44 to 73%. The graphics card kept its speed (75 °C). 42% of the model runs on the processor, so it slows down with it. That fits heat or the power limit; which of the two was not measured. The battery stood at 52% and was not charging, although the laptop was plugged in.

## The night calls again on the new code
Every faulty sentence was replayed with the real local model. Still not answered: words too damaged to read ("सा देने का काउन्टर", "क्या डॉक्टर्र की"), and "एमरजेन्सी खुले रहते हैं" as the second half of a cut sentence, which still calls staff.

## Not changed on purpose
- 51 unclear or negative answers booked nothing. "हा कुछ ठीक करे" is still not a yes. The seven of 36 ways of saying yes that were refused at first ("हा पक्का करे", "जी हाँ बुक कर दो") count since 27 December, by decision of the owner: only as the whole reply to a time that was read out in full.
- A badly misheard sentence with "emergency services" in it still calls staff.
- "हदी रोग विभाग" is not guessed: it can be bones or the heart.
