# What was tested, and what happened

23 December 2026. All patients, phone numbers and visits here are invented. Every number below was measured on the code
in this branch, in a separate copy of Vocura with its own throwaway database, on one Windows laptop with the language
model (Qwen2.5 3B) running on that laptop.

## Results

| Check | What it is | Result |
|---|---|---|
| API tests | Every rule of the conversation and the booking, on both conversation engines | 1,067 of 1,067 on each engine |
| Hospital service tests | Slots, patients, bills, messages, the queue, and reading another hospital's database | 65 of 65 |
| Voice service tests | Speech in and out, interruptions, the change of speech key | 167 of 167 |
| Browser tests | The patient page and the staff desk, clicked through | all pass |
| New conversations | 99 conversations written after the code, 118 sentences | first run 92 of 118, now 109 of 118 |
| Complaints, thanks and lost things | "Your parking guard shouted at my son": sorry, an offer to pass it on, and on a yes it is on the staff list | 10 automatic tests, and tried by hand in English and Hindi |
| Known conversations | The four sets used while building | 104 of 106 sentences; the other two replies are right but not in the expected words |
| Urgent sentences | English, Hindi and Hinglish; each must reach staff and mention 112 | 40 of 40 |
| 50 callers at once | Each books a visit; a third of them ask something on the way | 50 of 50 booked, no time given twice, no wrong patient. Half of the replies within 0.15 seconds, 95 of 100 within 1.5, the slowest 2.1 |
| Spoken calls | Three short calls (two English, one Hindi) with computer-made voices through the browser microphone, on the running site | All 11 sentences understood, "Charan" and "Tarun" included. Silence before a reply: half within 2.1 seconds, the longest 3.6. None of the three went on to a finished booking |

How long a caller waits for the reply to be ready, on the 99 conversations, one caller at a time: half within 1.3 seconds, 95 of 100 within
2.9 seconds, the slowest 3.7 seconds. Turning
speech into text and text into speech comes on top of that.

## The 99 new conversations

They were written and sealed (`tests/v25/FRESH_SHA256.txt`) before the code first saw them. The first run got 92 of 118
sentences right and is kept as it was (`tests/v25/results/fresh_first_run.jsonl`). The causes were then fixed, not the
sentences, and the set was run again. **It is no longer an unseen set**, and the person who wrote it also wrote the code.
A set written by somebody else would be a fairer test.

What still goes wrong or is marked wrong:

- **Four callers with a pain get staff instead of a department** ("My lower back has been aching", an earache, a knee
  that hurts when walking, "I want my eyes looked at" in Hindi). The safety check hears a medical question and does not
  answer it. This is the careful side of a rule only a clinician should relax, so it was left alone.
- **Two follow-ups are unclear.** "Could I see that doctor on Monday?" after two doctors were named gets "Do you mean
  Dr Singh or Dr Nair?". "Take the earliest one" gets the time and "shall I book it?" before the caller's number is
  asked for.
- **Three are fine to hear but not in the words the check expected**: "No trouble at all. Have a great day!" to a wrong
  number, a Hindi answer to "Can you speak Hindi?", and one that opens with "I've also noted that your mother can't
  manage stairs" and then gives the right directions.

## What these numbers do not show

- **Real callers.** The spoken calls use computer-made voices with no background noise. Nobody has tried it on a phone line, in a busy
  waiting hall, or with a strong regional accent.
- **Fifty people speaking.** The 50 callers typed. The voice service on this laptop takes a few calls at a time; see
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
(`fresh_final_code.jsonl`, `listen_final12_*.jsonl`) and `tests/load/results`
(`fifty_callers_2026-12-23_final.json`).
