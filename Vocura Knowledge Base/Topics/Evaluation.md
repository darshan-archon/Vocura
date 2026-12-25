---
title: Evaluation
tags:
  - vocura/evidence
---

# Evaluation

Different checks observe different parts of a call. Use the one closest to the behavior in question.

- **Did a booking happen exactly once?** The doctor-choice scenario compares connected hospital and reception records after repeated confirmation. See [[Doctor choice and booking]].
- **Did a desk really connect?** API takeover tests exercise handoff state. Worker media tests exercise assistant behavior. The browser paired-media harness adds synthetic participants. See [[Staff handoff]].
- **Did the change improve conversation routing?** The benchmark harness runs API turns against a stand-in hospital and supports recorded model replies. The calm-calls report traces false urgent alerts and replies given while a verification detail was expected.
- **Did the caller hear a reply?** Room and speech evaluations exercise recognition and playback. Their conclusions depend on language, decoder, audio and concurrency. See [[Speech providers]].

These are pointers to checked-in evidence. Recorded runs have their own configuration and date.

## Sources

- [docs/EVALUATION.md](file:///D:/Vocura%202.0/docs/EVALUATION.md)
- [tests/check_doctor_choice.py](file:///D:/Vocura%202.0/tests/check_doctor_choice.py)
- [tests/browser/paired-media.mjs](file:///D:/Vocura%202.0/tests/browser/paired-media.mjs)
- [tests/benchmarks/README.md](file:///D:/Vocura%202.0/tests/benchmarks/README.md)
- [docs/v2s/evidence/CALM-CALLS.md](file:///D:/Vocura%202.0/docs/v2s/evidence/CALM-CALLS.md)
- [docs/SPEECH_EVALUATION.md](file:///D:/Vocura%202.0/docs/SPEECH_EVALUATION.md)
