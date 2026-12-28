# Booking texts through Fast2SMS

When a visit is booked, moved, cancelled or brought forward, the patient gets one short text:

> Nivara Hospital: Visit confirmed. Dr Anil Rao, Wed 30 Dec, 10:30 AM. Room A-12. Ref APT-1069.

Hindi patients get the same in Hindi written with English letters, because Hindi script needs more parts and costs more.
The department is left out: a phone may be shared.

**What keeps the cost down.** Only the numbers in `FAST2SMS_NUMBERS` are ever texted, at most `FAST2SMS_DAILY` (5) in 24
hours, one part each, and never twice: if Fast2SMS does not answer, the text counts as sent. Everything else stays on
the desk's Messages screen as before. The made-up patients have made-up numbers, which may belong to real people, so do
not add those. One-time codes, reminders and registration texts do not go this way.

**Set up**

1. Fast2SMS sends without DLT registration only by its "Quick SMS" route, and unlocks that after one recharge of ₹100.
2. Run `.\Save-MessageKeys.ps1 -For Sms`, paste the key from Fast2SMS's Dev API page, and give the numbers.
3. Book a visit for a patient registered with one of those numbers. The text goes within a few seconds.

If it does not arrive, `docker compose logs hospital` shows Fast2SMS's code: 412 wrong key, 416 no credit, 999 recharge
needed. To stop, empty `FAST2SMS_KEY` in `.env` and restart the hospital service.

A hospital's own SMS company is `SMS_GATEWAY_URL` (docs/OPERATIONS.md); when that is set, Fast2SMS is not used.
Tested against a stand-in for Fast2SMS. No real text has been sent.
