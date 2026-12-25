# What Vocura cannot do, and where it may fail

Measured numbers and how they were taken are in [TEST_AND_BENCHMARK_REPORT.md](TEST_AND_BENCHMARK_REPORT.md).

## Not ready for real patients

- **No clinician has reviewed the safety rules.** What counts as urgent, what goes to a person and what is answered were written by the developers. The code marks these places with "CLINICAL REVIEW NEEDED". Tests show that the code does what we meant, not that what we meant is medically right.
- **Only made-up patients and a made-up hospital** have been used.
- **The telephone line is not in use.** A gateway exists in the code (`services/voice/phone.py`), but calls come from the web page.

## Understanding

- The model is small (Qwen2.5 3B). It misreads some sentences. The gate stops a misreading from booking something, but the caller may be asked again.
- **False alarms are the largest open problem.** 23 of 217 ordinary sentences rang the desk as urgent. Of 24 unseen ordinary calls with some health talk in them, 4 were answered and the rest went to staff. Of 8 long, harmless speeches none was answered. Even "Dr Shah ka appointment chahiye parso ka" (an appointment with Dr Shah the day after tomorrow) rang as an emergency. Making the screen less strict needs clinical review, so it was left as it is.
- **The same sentence is not always sorted the same way.** One sentence in 119 came out as "clinical question" in one run and as "urgent" when it was repeated. It reached a person each time.
- Languages are English, Hindi and the mix of both. Others are not supported.
- Replies take 3 to 4 seconds in a spoken call, sometimes nearly 6.
- Speech recognition can mishear names and numbers. They are read back, and the caller has to correct them.

## Consent

- "Heard to its end" means that the voice service played the whole reply. It cannot know whether the person was listening.
- A test tool or an older voice worker that sends no receipts is taken at its word if it says the caller did not interrupt.
- If the voice service reports a reply as interrupted near its end, the caller hears the offer a second time.
- The day waiting list, visits entered by staff at the desk, reminders and follow-ups do not pass through the gate. They have their own checks.

## When parts fail

- **Model down:** danger words still ring. Many ordinary requests go to staff, because nobody can check them. That is on purpose, and it means more work for the desk.
- **Speech service down or out of credit:** the spare keys take over. When all are used up, there is no voice.
- **Hospital system down:** nothing can be booked. Vocura says so.
- **Database down:** no call can be served. There is one database and no standby.
- A fault while accepting a waiting-list offer can leave the offer marked as taken. The time itself is still given to one patient only.

## Staff

- The pager needs an address (`PAGER_URL`). Without one, only the desk screen rings.
- If nobody answers, Vocura keeps saying so and suggests 112 for an emergency. It cannot call an ambulance.

## Size

- One model on one computer answers all callers, so many callers at once wait for each other. The measured numbers are in the report. In mixed calls with 50 people at once, about one model question in fourteen goes to staff. Just after the model has been idle it was almost half. If everybody asks something for the model at the same moment, it was one in five with 20 people and two in five with 50. Danger words that the fixed rules know still ring within about a second. A faster model computer is the only real cure.
- The state of a call grows with its length. A call of 200 turns is 40 KB, and a call ends after 15 minutes unless staff are wanted.

## Privacy and access

- A phone number alone no longer tells whether it is registered: every caller is asked for the date of birth first. Somebody who knows the number **and the full name** of a patient can still find out that there is a record, because a name that fits a record with another date of birth goes to staff. They learn nothing else.
- In stand-alone mode, a person who registers with their own e-mail address can still learn that somebody with the same name and birth date is on record.
- Five wrong passwords lock a staff login for 15 minutes, for the address they came from only. Fifty from anywhere lock it for everybody, so somebody with many addresses could still keep staff out.
- The voice container still runs as root, because its existing volume belongs to root. The API, hospital and web containers do not.
- Wrong dates of birth lock a patient's record for a while, also for the patient. A person can still help them.
- All callers behind one address share 20 new calls a minute.

## Not looked at in this round

An outside security test, sending codes by SMS, attempts to talk the model into something beyond the existing tests, a full review of the libraries used, and long runs over several days.
