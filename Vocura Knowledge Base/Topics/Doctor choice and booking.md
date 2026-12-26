---
title: Doctor choice and booking
tags:
  - vocura/workflow
---

# Doctor choice and booking

In the connected demo, a caller can ask which department offers a service and hear doctors from the current roster. Choosing a doctor or the earliest opening triggers an availability check. A roster entry alone gives no appointment time.

The [[Reception API]] collects or verifies identity through [[Caller verification]], reads back an offer and waits for explicit confirmation. Changing the doctor or date replaces the pending offer. On confirmation, the connector writes to the [[Hospital system]] under an idempotency key so a retry can recover the same booking.

The focused scenario checks the hospital and reception databases after a retry. See [[Evaluation]].

## Sources

- [docs/DOCTOR_CHOICE.md](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/docs/DOCTOR_CHOICE.md)
- [services/api/doctor_choice.py](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/services/api/doctor_choice.py)
- [services/api/hospital_link.py](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/services/api/hospital_link.py)
- [tests/check_doctor_choice.py](https://github.com/darshan-archon/Vocura/blob/5b6c27b6d2acd0c5362fe35a5649f3427ef84184/tests/check_doctor_choice.py)
