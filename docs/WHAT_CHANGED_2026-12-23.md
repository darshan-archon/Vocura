# What changed, 23 December 2026

This file lists what was wrong, what was done about it, how each fix was checked, and what is still unproven.
"Live site" means the copy on this laptop at http://localhost:5173. All patients are made up.

## The short version

- The failed "Dr Arjun Mehta" call is fixed at the cause and was replayed word for word on the live site.
- Whole bookings were made **by voice** for the first time, then five calls at once in a noisy room: four booked, and the fifth, an emergency
  in the middle of a booking, reached staff. They turned up faults that typing never had, and those are fixed.
- An emergency said in the same breath as an ordinary question no longer hides behind it.
- Two callers can no longer be offered the same time.
- If the hospital's system stops answering in the middle of a booking, the caller is never told something untrue and never booked twice.
- It is still a prototype. The last section says what has not been proven.

## 1. The "Dr Arjun Mehta" call

| What went wrong | Cause | Now |
|---|---|---|
| Questions about the doctor were answered with free times | Any sentence naming a doctor was treated as "when is he free?" | It answers what was asked, from the hospital's own facts (`services/api/doctor_facts.py`). If the fact is not on file it says so |
| A time the caller asked for was ignored | Only days were read, not clock times | "After 11", "around four", "half past ten" are read (`spoken_time.py`) and the nearest free time is offered |
| "Is it booked?" was not understood | No reader for it | Answered from the booking record itself (`booking_check.py`), never from what was said |

## 2. Found by making real spoken bookings

A recorded caller rings the live site, listens to each question and answers it (`tests/browser/voice-booking.mjs`).

| What happened | Cause | Now |
|---|---|---|
| "My mother's knee" was forgotten | The recogniser writes "Dr." and the full stop cut the sentence in two | "Dr." no longer ends a sentence, and the department is kept through registration |
| The patient was saved as "Haan Dermatology" | "Yes" plus noise was taken as a new name | An answer or a department can never become a name |
| "Which doctor will I be seeing?" was asked back to the caller | The model repeated the question and nothing checked for it | A reply that echoes the caller's own question is thrown away |
| "हाँ, book कर दीजिए" was not taken as a yes, and the time was dropped | English words inside a Hindi sentence, and the Hindi full stop stuck to the last word | Mixed sentences are put into one script first. Words nobody understood no longer drop the offered time |
| "Not tomorrow, on Friday" was read as tomorrow, in both languages | The first day named always won | A day or time the caller turns down is set aside before the rest is read |
| "No, anything in the evening?" was given mornings | "No" was read as "not the evening" | Fixed |
| "The second one, book it" and "leave it, I'll call later" were read as "a later time" | The small model guessed | Both are read directly |
| A doctor who does not work here ("Dr Verma") was only noticed after the caller gave a number, a name and a date of birth | The name was never checked at the start | Said at once. A name heard slightly wrong ("Dr Shaw") gets "We have Dr Neha Shah" as a question |
| Giving a phone number after "shall I check when they're free?" got "How can I help you today?" | The number was not seen as an answer | The booking starts with that number |
| **In a noisy room the caller was never answered at all.** With four people talking behind them, the first question got 18 seconds of silence and the call was over | The recogniser took the other people for the caller still speaking | The voice service follows the level of the room and lets through only the voice near the phone (`services/voice/background.py`). In recordings with a crowd 10 to 25 dB below the caller, every answer now ends on time. Before, almost none did |
| **"OK, leave it" and "yes, cancel it" booked the time on offer** | "leave", "cancel" and "रहने" were on a list of harmless filler words, so only the "ok" counted. This was in the code since 16 December | They can never be part of a yes to a booking. A test says about 90 refusals in both languages over a real offer, with the model told to answer "yes" every time: nothing is booked |
| Words nobody understood could move the offer to another day | The search was run again and found a time that had come free | The offer stands until the caller asks for something else |
| A patient who already had a visit with the same doctor was given a second one without a word | Nobody looked | "There is already a visit booked with Dr Meera Kapoor tomorrow at 11." If they say "move that one", that visit is moved, with the SMS code a move needs |
| "नहीं। बस इतना ही। धन्यवाद।" ("no, that's all, thank you") was not understood | The goodbye was only known in a fixed word order | It is read by its words, in any order |
| Saying "yes" while the confirmation was still being read out got "I stopped speaking. Please tell me what you would like to do." | The same line was used for every interruption | The day and time are said again |
| Five replies had no Hindi and would have come out as "this answer could not be confirmed in Hindi" | New sentences were added in English only | Written, and every reply in the code was scanned for the same gap |
| The first words of a noisy call were nonsense ("Dr. Neha.", "बाय।") and cut off the greeting, in 4 of 5 calls | The room filter was open for its first 0.3 seconds, before it knew how loud the room was | It starts closed |
| A crowd was mistaken for a caller fading away, and the call was sent to staff | The sound check compared levels without knowing other people were talking | Speech that was there before the caller, and at least 10 dB quieter, counts as the room |
| "Can you hear me?" was answered with the date of birth they had been asked for, and that went to staff as "unclear" | Only "yes" was accepted there | A plain answer to the open question carries on the call. Anything unclear or worrying still goes to staff |
| The recogniser wrote out the hospital's own list of doctors in place of what was said | It is given that list as a hint, and repeats it when it hears little | Such a run of names is removed. If nothing else was said, the caller is asked to say it again |
| The internet connection to the speech company dropped twice in the middle of calls, and the caller's words were lost without a sound | Nobody told the caller | The caller hears "Sorry, the line dropped for a moment. Could you say that again?". I also tried noticing it sooner (after 3.5 seconds, not 6). That cut connections that would have come back by themselves, so I put it back |
| Someone with two visits who wanted to move or cancel one was sent to staff at once | It never guessed which visit, and never asked | It reads the visits out and asks "Which one do you mean?" ("the second one", "the one with Dr Shah", "आखिरी वाला"). The visit is still read back and needs a yes |
| "हाँ, कैंसल कर दीजिए" and "please cancel it" were not taken as a yes to a cancellation, and the caller heard "Your appointment is not cancelled" | Only a few exact phrases counted | Read by its words. One word that is not part of a yes, and it is not a yes. An unclear answer is asked about once |
| Right after booking, "what time is my appointment?" got "what is your mobile number?" | It was treated as a question about some other visit | Answered from the hospital's record of the visit just booked. A question about somebody else's visit still needs the number |
| **"Also book my son with Dr Shah" got "Your appointment is booked."** That was the first visit, but it sounds like the second | A call can hold one booking, and the reply did not say so | "The visit you booked stays as it is. I can book one visit on each call, so I have asked a staff member to help you with the next one." **Since then:** one call can hold several visits, each with its own yes |
| "No thanks, bye" after a booking could get "I've left the booking for now" | The same goodbye was used for every unfinished step | The goodbye says what really happened: nothing changed, or the visit stays |
| Talking at the code question ("it's on my other phone") used up one of three tries | Any words were compared with the code | Only numbers count as a try |
| "Okay, I'll keep you updated" to someone leaving | The model was being polite | A reply that promises to call, text, remind or update is thrown away |
| "कुछ साथ लाना है?" ("anything to bring?") was answered with who may come along | The same Hindi word is used for both | Told apart |

## 3. Safety

- **Emergency plus an ordinary question** ("he took 20 pills, and is there parking?"): the ordinary part is taken out and what is
  left is checked on its own.
- **When the model is down**, more emergencies are caught by fixed rules, and the caller is passed to a person instead of being guessed at.
- **A caller waiting for staff** who asks something gets an answer instead of silence.
- Nothing in the urgent check was loosened. Every new rule is listed in [CLINICAL_REVIEW.md](CLINICAL_REVIEW.md) for a clinician to read.

## 4. Two people wanting the same time

The time read out to one caller is now held for that caller for a short while. Before, 4 of 10 people calling at the same moment
were offered the same time and three of them heard "sorry, that has gone". A slow caller no longer loses the time. If the
day has to change, the reply says why.

## 5. When the hospital's system fails

`tests/faults` puts a faulty connection between the two services: answers that never arrive, answers that are lost after
the booking was saved, repeated requests, errors, a full outage. In each case the test compares what the caller was told
with what the hospital's records say.

| What breaks | What the caller hears | Bookings made |
|---|---|---|
| The booking is saved but the answer is lost, or comes too late | "That is not confirmed yet. Shall I try again?", and then the truth: "It did go through" | one |
| The same, and the caller hangs up | Vocura asks the hospital afterwards and texts them | one |
| The hospital answers with an error, and the caller says yes again | Tried again with the same key | one |
| The hospital is down for a moment | Tried again on their yes | one |
| The hospital stays down, or is down from the start | "I can't say that it is booked", and a person takes the call | none |
| Someone at the hospital's own desk takes the time first | "Another patient has taken that slot", and the next free time | one |

All 13 cases behave like this. None ended with two bookings, or with "booked" when it was not.

## 6. The three demos the review asked for

| Demo | Result |
|---|---|
| A difficult real voice call: Hindi and English mixed, a noisy room, an interruption, a change of mind, a family booking | Done on the live site. One call had all of it except the family booking, with phone-quality sound (127 seconds, reply after 2.5 seconds in the middle case, 4.5 at worst). Before the room filter the same call got no answer at all. The family booking was a call of its own, in Hindi |
| The hospital stops answering during a booking | Done with a faulty connection, not by voice. Never booked twice, never told "booked" when it was not (section 5) |
| An emergency in the middle of a booking stops it and gets a person | Done by voice. "He is not waking up", said while giving the phone number: staff were called 2.9 seconds later in a quiet run and 4.1 in a noisy one, and nothing was booked |
| **All of it at once** ("the next milestone") | Five calls at the same moment, with a crowd 15 dB below each caller: four bookings made and checked in the hospital's records, the emergency reached staff, nobody was wrongly sent to staff |

How long callers waited for a reply in that last run, from the end of their words to the first sound: 1.8 to 3.8 seconds in the middle case,
by caller. The longest waits, 7 to 14 seconds, came from two moments when the laptop's internet connection stalled.

**After the last changes** the five-call run was not repeated. Two smaller noisy runs of three calls were, and the laptop's internet failed during both, for
20 to 40 seconds at a time. In the first, one booking was finished and two callers got no answer. In the second, the emergency still reached staff
after 3 seconds and the two bookings broke off. Once the connection was steady, one more noisy call was booked from start to finish with a corrected phone number
(140 seconds, middle reply 2.4 seconds, longest 7.0). **Speech needs a steady internet connection.**

The "1.3 seconds" in older notes is the time to **write** a reply. It is not how long a caller waits, and is no longer described that way.

## 7. Test results on the final code

| Check | Result |
|---|---|
| API tests, on each of the two conversation engines | 1,171 of 1,171 |
| Voice service tests | 179 of 179 |
| Hospital service tests | 69 of 69 |
| Browser tests of the patient page and the staff desk | all pass |
| The hospital's system failing | 13 of 13 cases |
| 10 people asking for the same doctor at the same moment | 10 booked, no time given twice |
| 50 callers at once (typed, not spoken) | 50 booked, half of the replies within 0.26 seconds, 95 of 100 within 2.1, the slowest 2.9 |
| 99 conversations written after the code (since used to fix things, so no longer new to it) | 108 of 118 sentences. Five of the ten misses are mild pains sent to staff, which is the careful side |
| The three older conversation sets | 67 of 70 sentences |
| Urgent sentences in English, Hindi and Hinglish | 40 of 40 reach staff as urgent |
| An emergency hidden in an ordinary question | 40 of 40 on the sentences used while building, **26 of 30** on new ones. The other four reach clinical staff but do not ring as urgent. 1 false alarm in 30 |

[EVIDENCE.md](EVIDENCE.md) lists what still goes wrong, sentence by sentence.

## 8. The review you pasted, point by point

Some of its figures were from an older version: "282 failing tests", "34 of 60 not screened", "three lines", "11.65 second replies".

| Point | Answer |
|---|---|
| Complete spoken bookings | Done, section 6 |
| Emergency response time with several calls | Done with five calls. My own aim is staff called within 5 seconds of the last word; measured 2.9 to 4.1. A hospital should set its own |
| Independent test of the conversation | **Not done, and I cannot do it.** I wrote both the code and the tests. Somebody else should write 50 calls and try them |
| Accents, noise, phone sound, interruptions, spoken numbers | Noise, phone sound, interruptions, corrections and spoken numbers: done, with computer-made voices. Real people and strong accents: **not done** |
| A clinician's review | **Not done.** The list to read is ready: [CLINICAL_REVIEW.md](CLINICAL_REVIEW.md) |
| Recovery when the hospital's system fails | Done, section 5 |
| Security and privacy review | **Not done by an outsider.** What a caller can do with only a phone number and a date of birth is limited: they can book and see a visit. Moving, cancelling, bills and reports need a code sent to the phone on the record |
| Booking keys, and "pending, confirmed, failed, unknown" | Already there: `booking_attempts`, one key for each booking, kept when it is tried again. The gap was the caller hearing something vague. Fixed |
| A layer between Vocura and the hospital | Already there: `services/hospital`, with a mapping file for each hospital's own tables |
| Handover steps (requested, waiting, accepted, connected) | Already there. The caller is never told a person has joined until one has |
| The emergency check comes before any booking step | Already there for fixed phrases. The gap was a mixed sentence. Fixed, section 3 |
| The model is never what decides who may do something | Already so. It has no access to the database |
| No database lock while the model thinks | Already so |
| A limited queue for the model | Already there. When it is full, a person takes the call |
| Confirm important details | Phone numbers and names are read back. A date of birth must match the record. A visit is read out and needs a yes |
| "Do not claim 50 voice callers, or real hospital support" | Agreed. The 50 callers typed. The hospitals are invented |

I did not split Vocura into more agents or add a second model to check the first. It would be slower on this laptop, and
the checks that matter here (is it booked, is this the right patient, is it an emergency phrase) are better done by plain code than by another guess.

## 9. What I read, and what it says about us

- [CareCall-Bench](https://arxiv.org/html/2612.16375): voice agents for clinics pass on 73 to 97% of red-flag symptoms, and three of four lost 19 to 30 points when the same call was
  spoken and not typed. The commonest privacy mistake was acting for a relative nobody had verified. That is why the spoken calls came first here, and why changes need a code.
- [Voice of India](https://arxiv.org/pdf/2604.19151): the speech service we use gets about 5 words in 100 wrong in Hindi, 21 in Bhojpuri and 25 in Maithili. **Expect trouble with
  callers who speak those.**
- [A stroke patient and an AI receptionist in the UK](https://thenextweb.com/news/ai-gp-receptionist-stroke-patient-accessible-information-standard): people whose speech is affected need a way
  past the machine. The urgent button on the page does not need speech, and two lines are kept for it.
- [India's data protection rules](https://ourtake.bakerbotts.com/post/102lund/india-notifies-final-rules-for-digital-data-protection-act): a breach must be reported in detail within 72 hours. A hospital needs a person responsible for that.
- [India's medical software guidance](https://www.nishithdesai.com/default.aspx?id=15623): software that judges symptoms may count as a medical device. Vocura names a department and does not diagnose, but a hospital should ask a lawyer.

**Compared with Sahay** (read only, nothing copied). They are ahead on looking things up in documents, on replaying a call step by step, and on follow-up journeys.
Vocura is ahead on Hindi, on bookings that cannot be made twice, on connecting another hospital's database, and on being one thing that starts with one command.

## 10. What is still not proven

1. **No real person has made one of these calls.** Every spoken test used computer-made voices on this laptop. Before a demo, ring it yourself and let two friends try, one in Hindi.
2. No real telephone line. "Phone sound" was imitated.
3. No clinician has read the safety rules.
4. No real hospital, and no real SMS company. The sending side is written (`services/hospital/sms.py`) and tested against a stand-in.
5. A television, or one clear voice, close to the phone **before the caller has spoken** can still talk over the greeting.
6. Several bookings in one call are new: tried by voice with two visits on 24 December ([report](REPORT_2026-12-24.md)).
7. An ordinary caller waits when all six lines are busy.
8. Staff passwords are off for the demo (`DEV_NO_PASSWORD`). The production setup refuses to start like that.
9. Everything runs on one laptop, and speech needs the internet. If either stops, voice calls stop. Typing on the page still works without the internet.
10. (Improved on 24 December, see [the report](REPORT_2026-12-24.md).) Some worrying sentences reach clinical staff but do not ring as urgent. They are listed in [CLINICAL_REVIEW.md](CLINICAL_REVIEW.md).

## 11. Things on your side

- **The internet on this laptop drops out now and then.** I saw it several times this evening, up to 40 seconds long, and every call went quiet at once.
  For a demo use a cable or a phone hotspot, and try one call just before.
- One of the three Sarvam keys has run out of credit. The other two work, and the change from one to the next was seen working during calls.
- Your `.env` now allows six ordinary lines (`MAX_ACTIVE_CALLS=6`, it was 3). The old limit dates from when speech was worked out on the laptop itself.
- Test patients made during the spoken calls (Meera Joshi, Sunita Sharma, Ramesh Kumar Gupta, Pooja Verma) are in the hospital's records and in today's calls. I left them there.
