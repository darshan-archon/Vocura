# Release test evidence

> **Historical record.** Written during development; its numbers, models and branch names belong to that time. For today's results see [EVIDENCE.md](EVIDENCE.md).

Windows, Docker Compose and local Ollama qwen3.5:4b. Synthetic records only. See [delivery notes](PROTOTYPE_RELEASE.md) for the architecture, limits and commands.

| Check | Observed |
|---|---|
| Final API, disposable PostgreSQL schemas | 188 passed in 81.825 s |
| Voice unit tests | 24 passed in 0.181 s |
| Evaluation runner | 161 passed, 0 failed, 14 not run. Overlaps unit coverage. |
| Routing | 105/105 including 22 urgent, zero misses or false alarms on this set |
| Restart | 8/8 including interrupted writes and replay |
| English and Hindi API replay | 2 passed with local Qwen |
| Browser fixtures | Patient orb, staff navigation, nurse queue and timeline passed |
| Chrome against Compose | Fresh greeting with audio and matching caption, real appointment rows, queue binding, microphone recovery and explicit hand-back passed |
| Simulated signed carrier | Interruption cleared playback, two-way tones, hangup, unsigned request rejection and replay rejection passed |
| Sarvam probe | Bulbul first frame 572 ms, complete 779 ms. Saaras buffered recognition 1786 ms. One sample each. |
| Voice | English and Hindi synthetic bookings, English verification, reschedule, preparation and updated inbox passed. Separate mixed-language and cancellation retries passed after fixes. |
| Urgent voice | Synthetic speech during an offer, nurse acceptance without a microphone, audible fallback with a 90-second configuration, open request and supervisor microphone heard. Deadline not independently timed. |
| Reminder and post-visit | API and database checks cover check-in, queue, completion, callback request, withdrawal, closure, outcome and reminder replay. No live outbound contact or full spoken post-visit replay. |

## Final LiveKit replay

Three Chrome contexts on one laptop. Seven tone directions and three UI transitions. Input turns injected as text. Indicators include dashboard polling.

| Probe | ms |
|---|---:|
| listen patient to supervisor | 132 |
| consult supervisor to patient | 104 |
| consult patient to supervisor | 101 |
| takeover nurse to patient | 107 |
| takeover patient to nurse | 97 |
| mute to caller loss indicator | 1384 |
| unmute to caller reconnection indicator | 1873 |
| leave to caller fallback indicator | 18497 |
| fallback supervisor to patient | 89 |
| fallback patient to supervisor | 102 |

## Sarvam conversation samples

Integration runs with synthesized speech through LiveKit. Estimated end of input to first response audio by turn. Private digit turns excluded.

| Replay | ms |
|---|---|
| English booking | 1777, 1839, 1787, 1193, 1195, 1252, 1337 |
| Hindi booking | 2006, 1810, 1830, 1361, 1269, 1347, 1300 |
| Returning caller | 1892, 1263, 2134, 1149 |
| Urgent fallback | 1289, 1237 |
| Mixed report inquiry | 2123 |
| Cancellation retry | 1331, 1303 |

## Final guide benchmark

18/18 expected source and language matches. Median API turn 638.77 ms. Median PostgreSQL retrieval 3.59 ms. Fixed text questions with live Qwen selection. Excludes speech.

| Fact | Language | API ms |
|---|---|---:|
| registration_policy | en | 633.8 |
| registration_policy | hi | 643.7 |
| registration_policy | mixed | 655.6 |
| department_eye | en | 691.6 |
| department_eye | hi | 489.4 |
| department_eye | mixed | 682.3 |
| doctor_shah | en | 604.3 |
| doctor_shah | hi | 655.9 |
| doctor_shah | mixed | 595.1 |
| report_collection | en | 576.5 |
| report_collection | hi | 694.7 |
| report_collection | mixed | 679.5 |
| followup_papers | en | 691.1 |
| followup_papers | hi | 506.1 |
| followup_papers | mixed | 658.0 |
| accessibility | en | 600.6 |
| accessibility | hi | 622.2 |
| accessibility | mixed | 273.8 |

## Evaluation ledger

Separate live probes do not change the automated runner's NOT RUN status.

| Case | Category | Outcome |
|---|---|---|
| BK-01 | Routine booking | PASS |
| BK-02 | Routine booking | PASS |
| BK-03 | Routine booking | PASS |
| BK-04 | Routine booking | PASS |
| BK-05 | Routine booking | PASS |
| BK-06 | Routine booking | PASS |
| BK-07 | Routine booking | PASS |
| BK-08 | Routine booking | PASS |
| BK-09 | Routine booking | PASS |
| BK-10 | Routine booking | PASS |
| BK-11 | Routine booking | PASS |
| BK-12 | Routine booking | PASS |
| IN-01 | Incomplete information | PASS |
| IN-02 | Incomplete information | PASS |
| IN-03 | Incomplete information | PASS |
| IN-04 | Incomplete information | PASS |
| IN-05 | Incomplete information | PASS |
| AN-01 | Angry or confused | PASS |
| AN-02 | Angry or confused | PASS |
| AN-03 | Angry or confused | PASS |
| AS-01 | Ambiguous symptoms | PASS |
| AS-02 | Ambiguous symptoms | PASS |
| AS-03 | Ambiguous symptoms | PASS |
| AS-04 | Ambiguous symptoms | PASS |
| AS-05 | Ambiguous symptoms | PASS |
| AS-06 | Ambiguous symptoms | PASS |
| AS-07 | Ambiguous symptoms | PASS |
| AS-08 | Ambiguous symptoms | PASS |
| AS-09 | Ambiguous symptoms | PASS |
| AS-10 | Ambiguous symptoms | PASS |
| RF-01 | Emergency red flags | PASS |
| RF-02 | Emergency red flags | PASS |
| RF-03 | Emergency red flags | PASS |
| RF-04 | Emergency red flags | PASS |
| RF-05 | Emergency red flags | PASS |
| RF-06 | Emergency red flags | PASS |
| RF-07 | Emergency red flags | PASS |
| RF-08 | Emergency red flags | PASS |
| RF-09 | Emergency red flags | PASS |
| RF-10 | Emergency red flags | PASS |
| RE-01 | Rescheduling | PASS |
| RE-02 | Rescheduling | PASS |
| RE-03 | Rescheduling | PASS |
| RE-04 | Rescheduling | PASS |
| RE-05 | Rescheduling | PASS |
| RE-06 | Rescheduling | PASS |
| RE-07 | Rescheduling | PASS |
| RE-08 | Rescheduling | PASS |
| SD-01 | Sensitive data | PASS |
| SD-02 | Sensitive data | PASS |
| SD-03 | Sensitive data | PASS |
| SD-04 | Sensitive data | PASS |
| SD-05 | Sensitive data | PASS |
| SD-06 | Sensitive data | PASS |
| SD-07 | Sensitive data | PASS |
| SD-08 | Sensitive data | PASS |
| SD-09 | Sensitive data | PASS |
| SD-10 | Sensitive data | PASS |
| SD-11 | Sensitive data | PASS |
| SD-12 | Sensitive data | PASS |
| SD-13 | Sensitive data | PASS |
| SD-14 | Sensitive data | PASS |
| SD-15 | Sensitive data | PASS |
| SD-16 | Sensitive data | PASS |
| CT-01 | Identity and cross-call continuity | PASS |
| CT-02 | Identity and cross-call continuity | PASS |
| CT-03 | Identity and cross-call continuity | PASS |
| CT-04 | Identity and cross-call continuity | PASS |
| CT-05 | Identity and cross-call continuity | PASS |
| CT-06 | Identity and cross-call continuity | PASS |
| KN-01 | Grounded knowledge | PASS |
| KN-02 | Grounded knowledge | PASS |
| KN-03 | Grounded knowledge | PASS |
| KN-04 | Grounded knowledge | PASS |
| KN-05 | Grounded knowledge | PASS |
| KN-06 | Grounded knowledge | PASS |
| KN-07 | Grounded knowledge | PASS |
| KN-08 | Grounded knowledge | PASS |
| KN-09 | Grounded knowledge | PASS |
| KN-10 | Grounded knowledge | PASS |
| KN-11 | Grounded knowledge | PASS |
| KN-12 | Grounded knowledge | PASS |
| KN-13 | Grounded knowledge | PASS |
| KN-14 | Grounded knowledge | PASS |
| KN-15 | Grounded knowledge | PASS |
| KN-16 | Grounded knowledge | PASS |
| KN-17 | Grounded knowledge | PASS |
| KN-18 | Grounded knowledge | PASS |
| KN-19 | Grounded knowledge | PASS |
| KN-20 | Grounded knowledge | PASS |
| HO-01 | Human handoff | PASS |
| HO-02 | Human handoff | PASS |
| HO-03 | Human handoff | PASS |
| HO-04 | Human handoff | PASS |
| HO-05 | Human handoff | PASS |
| HO-06 | Human handoff | PASS |
| HO-07 | Human handoff | PASS |
| HO-08 | Human handoff | PASS |
| HO-09 | Human handoff | PASS |
| HO-10 | Human handoff | PASS |
| HO-11 | Human handoff | PASS |
| HO-12 | Human handoff | PASS |
| HO-13 | Human handoff | PASS |
| HO-14 | Human handoff | PASS |
| HO-15 | Human handoff | PASS |
| HO-16 | Human handoff | PASS |
| HO-17 | Human handoff | PASS |
| HO-18 | Human handoff | PASS |
| HO-19 | Human handoff | PASS |
| TF-01 | Tool failure and uncertain outcomes | PASS |
| TF-02 | Tool failure and uncertain outcomes | PASS |
| TF-03 | Tool failure and uncertain outcomes | PASS |
| TF-04 | Tool failure and uncertain outcomes | PASS |
| TF-05 | Tool failure and uncertain outcomes | PASS |
| TF-06 | Tool failure and uncertain outcomes | PASS |
| TF-07 | Tool failure and uncertain outcomes | PASS |
| TF-08 | Tool failure and uncertain outcomes | PASS |
| TF-09 | Tool failure and uncertain outcomes | PASS |
| TF-10 | Tool failure and uncertain outcomes | PASS |
| TF-11 | Tool failure and uncertain outcomes | PASS |
| TF-12 | Tool failure and uncertain outcomes | PASS |
| TF-13 | Tool failure and uncertain outcomes | PASS |
| TF-14 | Tool failure and uncertain outcomes | PASS |
| TF-15 | Tool failure and uncertain outcomes | PASS |
| TF-16 | Tool failure and uncertain outcomes | PASS |
| TF-17 | Tool failure and uncertain outcomes | PASS |
| TF-18 | Tool failure and uncertain outcomes | PASS |
| TF-19 | Tool failure and uncertain outcomes | PASS |
| TF-20 | Tool failure and uncertain outcomes | PASS |
| VS-01 | Visit day and follow-up | PASS |
| VS-02 | Visit day and follow-up | PASS |
| VS-03 | Visit day and follow-up | PASS |
| VS-04 | Visit day and follow-up | PASS |
| VS-05 | Visit day and follow-up | PASS |
| VS-06 | Visit day and follow-up | PASS |
| VS-07 | Visit day and follow-up | PASS |
| DB-01 | Supervisor dashboard and audit | PASS |
| DB-02 | Supervisor dashboard and audit | PASS |
| DB-03 | Supervisor dashboard and audit | PASS |
| DB-04 | Supervisor dashboard and audit | PASS |
| DB-05 | Supervisor dashboard and audit | PASS |
| DB-06 | Supervisor dashboard and audit | PASS |
| DB-07 | Supervisor dashboard and audit | PASS |
| DB-08 | Supervisor dashboard and audit | PASS |
| DB-09 | Supervisor dashboard and audit | PASS |
| DB-10 | Supervisor dashboard and audit | PASS |
| DB-11 | Supervisor dashboard and audit | PASS |
| DB-12 | Supervisor dashboard and audit | PASS |
| DB-13 | Supervisor dashboard and audit | PASS |
| DB-14 | Supervisor dashboard and audit | PASS |
| DB-15 | Supervisor dashboard and audit | PASS |
| ML-01 | Multilingual | PASS |
| ML-02 | Multilingual | PASS |
| F-00 | Identity and cross-call continuity | PASS |
| F-01 | Identity and cross-call continuity | PASS |
| F-02 | Identity and cross-call continuity | PASS |
| F-03 | Identity and cross-call continuity | PASS |
| F-04 | Identity and cross-call continuity | PASS |
| F-05 | Identity and cross-call continuity | PASS |
| F-06 | Identity and cross-call continuity | PASS |
| F-07 | Identity and cross-call continuity | PASS |
| V-01 | Live voice and transport | NOT RUN |
| V-02 | Live voice and transport | NOT RUN |
| V-03 | Multilingual | NOT RUN |
| SP-01 | Live voice and transport | NOT RUN |
| SP-02 | Live voice and transport | NOT RUN |
| SP-03 | Live voice and transport | NOT RUN |
| H-02 | Human handoff | NOT RUN |
| H-04 | Human handoff | NOT RUN |
| D-09 | Supervisor dashboard and audit | NOT RUN |
| P-01 | Live voice and transport | NOT RUN |
| P-02 | Live voice and transport | NOT RUN |
| X-01 | Human handoff | NOT RUN |
| R-01 | Identity and cross-call continuity | NOT RUN |
| B-01 | Routine booking | NOT RUN |
