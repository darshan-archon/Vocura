# Vocura product brief

Vocura is a bilingual (English and Hindi) voice receptionist for a hospital outpatient desk. It works inside the hospital's own system: patients, doctors, slots and appointments live there, and Vocura finds callers, registers them, books and changes appointments through the hospital's API, exactly where the front desk would (see [Architecture](ARCHITECTURE.md) and [the hospital system](HOSPITAL_SYSTEM.md)). A patient calls from a browser or a phone line. Vocura registers new patients, books, reschedules and cancels appointments, answers questions from reviewed hospital guides, reports queue, bill and report status after verification, logs follow-up callbacks, and hands the call to a nurse or the front desk when the caller is in distress or asks for a person. Staff share one console that shows live calls, the booking feed, handoffs and a per-call event timeline. All data in this repository is synthetic and nothing here has been clinically validated.

## Status for the demo, 28 December 2026

| Part | Status |
|---|---|
| Browser call, English, Hindi and Hinglish | Works, on one PC, with local speech recognition, voices and language model. Checked with computer voices on complete calls. Real voices: a few calls so far, more on 27 December. |
| Three journeys: a new patient registers and books, a returning patient moves a visit, an urgent symptom goes to staff | Each passed as a spoken call. |
| Hosted language model (Groq, free plan) | Optional and off by default, for invented callers only. It can help to understand unclear speech and choose an approved answer. It never writes a reply or books. |
| Phone line (Exotel) | Built and tested with a simulated line. **No real phone call has been made.** It is the next step. |
| Patients, doctors and guide texts | All invented. No clinical reviewer has approved them, and the newest Hindi texts still need a Hindi speaker. |

## Target user and the problem

| Who | What they need |
|---|---|
| Outpatient caller, English or Hindi speaking, often calling about a booked visit | A short call that completes an administrative task without waiting on hold; honest answers when the assistant does not know; a person immediately when something is wrong. |
| Hospital staff at the desk | Fewer repeated calls. Every live call in view, with what the caller wants. An urgent call rings every desk, and whoever accepts first takes it with the reason and what was already done. A short summary of every finished call. |
| Whoever runs the desk | An audit history per call, control of the approved guide content, and how each department is doing over time. |

## One-department pilot

Start with a single department, General medicine outpatient, with one desk. Scope for the pilot:

- Calls: booking, rescheduling, cancellation, visit-day check-in and queue status, bill and report status, callbacks, preparation guidance from reviewed guide content.
- Out of scope: clinical advice of any kind (the assistant deflects and requests staff), emergency dispatch, payments, prescription or lab ordering, other departments.
- Mode: run in shadow beside the human desk first (calls are mirrored, staff compare), then staff-assisted (the desk listens and takes over), then self-service for the administrative intents only.
- Content: guide text approved by a named clinical reviewer, including the Hindi, before any caller hears it. The seeded guide is synthetic and demonstrates structure only.

## Deployment model

```mermaid
flowchart LR
    subgraph Caller
        B[Browser patient page]
        T[Phone via ExoPhone]
    end
    subgraph Hospital host
        W[Web console and patient page]
        L[LiveKit server]
        V[Voice worker: speech recognition and synthesis]
        P[Phone gateway: 8 kHz PCM bridge]
        A[Vocura API: safety, conversation, booking rules]
        D[(PostgreSQL: bookings, intake, handoffs, call_events, guides)]
        O[Ollama qwen2.5:3b: understands the caller and words the replies, never sees the database]
        S[Lab and billing status sources]
        H[Hospital system: patients, doctors, slots, appointments, bills, lab, messages]
        F[Hospital front-office screens]
    end
    SP[Sarvam speech, cloud]
    ST[Staff desk browsers]
    B -- WebRTC --> L
    T <-- Exotel Voicebot --> P <--> L
    L <--> V
    V <-- STT and TTS --> SP
    V -- POST /internal/turn --> A
    A --> D
    A -- JSON chat --> O
    A -- GET status --> S
    A -- REST, API key, idempotency key --> H
    F --> H
    W -- /api --> A
    ST -- Basic auth, SSE stream, accept grant --> A
    ST -- WebRTC join with 60 s token --> L
```

The API is the only component that decides anything. The language model proposes an intent or an urgency flag; verification, booking authorisation, the safety precedence (urgent text beats every workflow, with deterministic phrase rules before the model), tool execution and the audit log are server-side and in PostgreSQL. Everything runs on one Docker host for the pilot (the repository ships compose files). Speech is either cloud (Sarvam, the default) or fully offline (`STT_PROVIDER=local`, optional); with local speech and Ollama the audio and the text never leave the hospital network, at a cost in recognition quality that has not been measured, particularly for Hindi.

## Operating costs to measure

None of these has been measured on this branch; the pilot should record each before any price is quoted.

| Item | What to measure |
|---|---|
| Language model host | Hardware for qwen2.5:3b at the pilot's number of calls at once; seconds per reply; what happens when it is down (bookings carry on by fixed rules, unclear requests go to staff). |
| Speech | Provider minutes per call and per booking (Sarvam is metered); Hindi word-error rate on real callers. |
| Telephony | Exotel minutes and ExoPhone rental, public WebSocket hosting, call length distribution against the 15-minute call limit. |
| Real-time media | LiveKit bandwidth and CPU per concurrent call, TURN needs for hospital networks. |
| Latency | End-of-speech to first audible reply per turn, with n, P50 and P95, in English and Hindi. Only in-process API latency has been measured (see [evaluation](EVALUATION.md#latency)). |
| Staff effort | Minutes of desk time saved per call type; time to review and approve guide content and Hindi text; handoffs per day and how fast they are accepted; false-alarm rate on live calls. |
| Platform | PostgreSQL storage per call (events, turns, attempts) against the retention policy; email relay volume; backup and monitoring. |

Buyer demand and pricing are unknown.

## Path to production

1. **Governance first.** Decide identity and delegation policy (who may hear what, proxy consent), retention and deletion of call events, role access, and consent notice; have counsel review against applicable data-protection law. Appoint the clinical reviewer for guide content and the deflection and screening wording; native Hindi speakers must review all Hindi text.
2. **Replace the synthetic layer.** Point the hospital connector at the hospital's real scheduling and patient-index API, or put a thin adapter in front of it that offers the calls in [HOSPITAL_SYSTEM.md](HOSPITAL_SYSTEM.md#api-used-by-vocura) (departments, doctors, slots with a change feed, phone lookup, date-of-birth check, registration, idempotent appointment writes, messages); the stand-in hospital system in this repository shows the whole contract working; real identity proofing in place of the staff-reviewed identity record; staff sign-in through the hospital's directory instead of HTTP Basic accounts.
3. **Evidence on a real stack.** Run the live checks that this branch could not: browser microphone journeys, two-way takeover audio, phone carrier path, local speech on the demo machine; record latency with sample counts; run shadow mode and compare with the human desk.
4. **Harden.** Load and soak tests (dashboard stream drops, concurrent urgent calls), failure drills (LLM down, source down, API restart during a booking), monitoring and paging for the handoff fallback, a security review, accessibility review of both pages.
5. **Staged rollout.** Shadow mode, staff-assisted, then self-service for administrative intents on one department; widen only with measured escalation misses, false alarms and journey completion on real calls.

## Known limits

Synthetic data only; not clinically validated; Hindi guide and deflection text awaits native-speaker review; spoken browser journeys and staff takeover were tested mostly with computer voices on one PC, and no real phone call has been made. Replies to free speech take several seconds on this PC. The full list is in [Limitations](EVALUATION.md#limitations). See [demo runbook](DEMO_RUNBOOK.md), [integration contract](INTEGRATION.md) and [consolidation record](CONSOLIDATION.md).
