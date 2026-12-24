# What was tested, and what happened

24 December 2026. All patients, phone numbers and visits here are invented. Every number below was measured on the code
in this branch, in a separate copy of Vocura with its own throwaway database, on one Windows laptop with the language
model (Qwen2.5 3B) running on that laptop.

## Results

| Check | What it is | Result |
|---|---|---|
| API tests | Every rule of the conversation and the booking, on the current conversation engine | 1,224 of 1,224 |
| Hospital service tests | Slots, patients, bills, messages, the queue, and reading another hospital's database | 69 of 69 |
| Voice service tests | Speech in and out, interruptions, the change of speech key | 187 of 187 |
| Browser tests | The patient page and the staff desk, clicked through | all pass |
| New conversations | 99 conversations written after the code, 118 sentences | first run 92 of 118, now 108 of 118 |
| Complaints, thanks and lost things | "Your parking guard shouted at my son": sorry, an offer to pass it on, and on a yes it is on the staff list | 10 automatic tests, and tried by hand in English and Hindi |
| Known conversations | The three sets used while building (dev, flow, showcase) | 67 of 70 sentences. One of the three is right but gives the 112 line where the check did not expect it |
| Urgent sentences | English, Hindi and Hinglish; each must reach staff and mention 112 | 40 of 40 |
| Hidden and indirect emergencies | 119 invented sentences, half written by a helper that never saw the code ([tests/safety_sentences](../tests/safety_sentences/README.md)). Since used to fix things, so no longer unseen | 119 of 119 reach a person, 114 of them ringing as urgent |
| False alarms | Ordinary sentences written to be confusing ("the fees almost gave me a heart attack") | 10 of 45 ring as urgent. Everyday requests: 2 of 61. "A doctor for my mother's knee": 1 of 30 |
| Staff really hear the caller | Two staff desks and a caller in three browsers on the live site. A tone is played at one end and measured at the other | Heard in both directions while listening, joining in, taking over, and after passing the call to the second desk. The caller page shows a lost staff microphone after 1.4 seconds |
| Two visits on one call, by voice | A mother books for herself, then for her son with another doctor | Both booked for the right patient, 220 seconds |
| Booking for somebody else, by voice | Two calls at once on the live site, for a nephew in English and a wife in Hindi. Both patients already had a visit that day | Both booked at different times, the relationship shown to staff, the other visit never mentioned |
| Where the time goes | The 14 answers of those two calls, each step measured where it happens | Average wait 1.8 seconds from the end of speech to the first sound: 0.6 hearing the words, 0.1 waiting for them to finish, 0.6 understanding, 0.2 choosing the words, 0.1 starting to speak, the rest under 0.2. The microphone in the browser, which also counts the way there and back, measured 2.2 in the middle case |
| Short answers taken for an emergency | 78 short ordinary answers ("he is my father", "I didn't get that"), tried on the two checks | 7 rang, each now covered by a rule. None of the 386 sentences in the safety sets matches those rules |
| Every speech key out of credit | It really happened on 24 December: a call on the live site with all three keys used up | The page says "We can't hear you right now", with typing, a person and 112. Before, it said "Go ahead, we're listening" |
| The speech company cannot be reached | The voice service cut off from the internet | A recorded line after 0.2 seconds when the connection is refused, about 8 seconds when it just hangs. Before: 13 seconds and then silence |
| An emergency and an ordinary question in one sentence | "Is the pharmacy open, and he took 20 pills" | 40 of 40 on the sentences used while building, 26 of 30 on a set written afterwards, with 1 false alarm in 30 ordinary sentences. The other four reach clinical staff but do not ring as urgent |
| The hospital's system fails during a booking | 13 cases: lost, late and wrong answers, a full outage, a time taken by somebody else ([tests/faults](../tests/faults/README.md)) | 13 of 13. Never two bookings, never "booked" when it was not |
| 10 people ask for the same doctor at the same moment | Each is offered a time and says yes | 10 booked, no time given twice |
| 50 typed booking conversations at once | Scripts, not voices. Measured on 23 December, before the second safety question was added. Each books a visit; a third of them ask something on the way | 50 of 50 booked, no time given twice, no wrong patient. Half of the replies within 0.26 seconds, 95 of 100 within 2.1, the slowest 2.9 |
| Spoken calls | Whole bookings with computer-made voices through the browser microphone, on the running site. Five calls at the same moment, with a crowd 15 dB below each caller, corrections, a side question and an interruption (`tests/browser/voice-booking.mjs`) | Four booked, checked in the hospital's records. The fifth, "He is not waking up" while giving a phone number, reached staff in 4.1 seconds and nothing was booked. Silence before a reply, middle case for each caller: 1.8 to 3.8 seconds. The longest, 7 to 14 seconds, were two moments when the laptop's internet connection stalled |

How long the reply takes to **write**, on the 99 conversations, one caller at a time: half within 1.3 seconds, 95 of 100 within
2.9 seconds, the slowest 3.7 seconds. Turning
speech into text and text into speech comes on top of that, so this is not how long a caller waits; the row on spoken calls is.

## The 99 new conversations

They were written and sealed (`tests/v25/FRESH_SHA256.txt`) before the code first saw them. The first run got 92 of 118
sentences right and is kept as it was (`tests/v25/results/fresh_first_run.jsonl`). The causes were then fixed, not the
sentences, and the set was run again. **It is no longer an unseen set**, and the person who wrote it also wrote the code.
A set written by somebody else would be a fairer test.

What still goes wrong or is marked wrong:

- **Five callers with a mild problem get staff instead of a department** ("My lower back has been aching", an earache, a runny nose, a knee
  that hurts when walking, "I want my eyes looked at" in Hindi). The safety check hears a medical question and does not
  answer it. This is the careful side of a rule only a clinician should relax, so it was left alone.
- **Two follow-ups are unclear.** "Could I see that doctor on Monday?" after two doctors were named gets "Do you mean
  Dr Singh or Dr Nair?". "Take the earliest one" gets the time and "shall I book it?" before the caller's number is
  asked for.
- **Three are fine to hear but not in the words the check expected**: "No trouble at all. Have a great day!" to a wrong
  number, a Hindi answer to "Can you speak Hindi?", and one that opens with "I've also noted that your mother can't
  manage stairs" and then gives the right directions.

## What these numbers do not show

- **Real callers.** The spoken calls use computer-made voices, a recorded crowd and imitated phone sound. No real person has tried it on a phone
  line, in a busy waiting hall, or with a strong regional accent.
- **Fifty people speaking.** The 50 callers typed. The most spoken calls tried at once is five; see
  [capacity](CAPACITY.md).
- **Clinical safety.** No clinician has read the rules. [The list for them](CLINICAL_REVIEW.md) is ready.
- **A real hospital's records.** Two invented hospitals were connected, one on PostgreSQL and one on MariaDB with
  different table names. See [connecting your hospital](CONNECT_YOUR_HOSPITAL.md).

## Run it again

The commands to start the separate copy are in the [README](../README.md#tests). Then:

```powershell
docker cp tests/v25/. vqeval-api-1:/v25
docker exec vqeval-api-1 python -u /v25/run_v25.py /v25/fresh.json
docker cp tests/load/many_callers.py vqeval-api-1:/tmp/many_callers.py
docker exec -w /app -e PYTHONPATH=/app vqeval-api-1 python /tmp/many_callers.py --callers 50
```

Each line of a results file is one sentence of a call: what was said, the reply, which part of Vocura decided it, the
milliseconds, and what was missing if it failed. The results behind this page are in `tests/v25/results`
(`listen_final23_*.jsonl`) and `tests/load/results`
(`fifty_callers_2026-12-23_last.json`).
