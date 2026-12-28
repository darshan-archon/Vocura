# Vocura technical audit: architecture, search, scale and reliability

> **Historical record.** Written during development; its numbers, models and branch names belong to that time. For today's results see [EVIDENCE.md](EVIDENCE.md).

Audited at commit `699ad2e` on `charan's-branch` (17 Dec 2026). Read-only: no source was changed for this report.
Every claim below points at code. Where something can only be settled by measuring, it says so. **No benchmark has been
run; no number here is a measured capacity.**

> **Update, 17 Dec 2026 (after this audit).** The following findings are now fixed on `charan's-branch`; the README's
> "Safeguards for running with real staff" says how each works. Separate database logins (`vocura_app`,
> `hospital_app`, no superuser); nightly backups with a restore check; restart policies and database-aware health
> checks on every service; a line for browser callers when all lines are busy (phone callers still refused); an
> 8-second model budget with at most 2 model requests at once, instead of 45 seconds; a staff sign-in lockout; 30-day
> transcript retention; trigram indexes for patient search, plus indexes on `verification_failures`, `lab_orders` and
> `calls.his_patient`. The web container now serves the built site instead of the development server.
> Still open: TLS, the password bypass in the local override, connection pooling, the long turn transaction, and
> everything under "50–100 callers" and "multi-hospital". The sections below describe the code as it was audited.
>
> **Measured, 17 Dec 2026.** `services/api/check_concurrency.py` ran 1 to 20 simultaneous callers against a real API and
> database with a one-second stand-in model: 20 at once took 1.3 s each against 1.0 s alone, so the suspected
> serialisation of turns through audit lock 870042 does not show on the screening or guide paths. The real bottleneck
> is the model on a CPU-only machine: about 3 s per request, one at a time. Everyday lines (thanks, times, numbers,
> parking, pharmacy hours) now skip the safety screen. The README's "Measured on the development laptop" has the
> figures and the reason connection pooling is deferred.

> **Update, 18 Dec 2026: backend, queue and scale work.** Each earlier finding was re-checked against the code, then
> fixed or measured. Details and figures are in the README ("Safeguards for running with real staff", "Measured on the
> development laptop").
>
> | Earlier finding | Re-checked | Now |
> |---|---|---|
> | CPU-only model is the bottleneck | Confirmed by measurement: 3.8 s a request at p50, 7.6 s at p95 with two in flight | Unchanged (hardware). Turn budget of 10 s, priority for the safety screen, circuit breaker |
> | Stand-in concurrency test passed | Confirmed; it did not test a serial model or the database | `check_load.py` (stand-in or real, before/after) and `check_two_apis.py` |
> | Real model runs one request at a time | Confirmed by measurement (requests queue inside the model host) | Gate matches it; overload goes to staff in under 10 s |
> | Some model calls already removed | Confirmed (everyday lines, urgent words) | Plus per-call caps: 20 turns a minute, 40 model answers a call |
> | Pooling not needed yet | Confirmed: 2 connections served 20 callers | Still no pool; role connection caps 60 and 25 |
> | Phone callers have no hold queue | Confirmed: refused with 429, then hung up | Held with spoken place, 1 for a call back, 9 for urgent |
> | Turn transactions are long | Confirmed: row lock and transaction held through every model call | Model calls run outside the transaction; 12 → 0 held at 12 callers |
> | Security hardening incomplete | Confirmed | Password bypass refused in production or pilot; DB timeouts; still no TLS |
> | End-to-end capacity unknown | Still true beyond one laptop | Measured on this laptop only; not a capacity figure |
>
> Also fixed: background jobs ran in every API process (now one leader, with take-over); call-back requests had no
> owner, tries or states, and "Unable to reach patient" closed a follow-up; a reminder the hospital accepted was shown
> as sent with no delivery state; no per-caller, per-device or per-number limits; urgent callers waited behind routine
> ones. Still open: TLS; per-address limits behind the web proxy (it does not forward addresses); an SMS gateway and
> its delivery receipts; the hospital API's own calls inside a turn transaction (bounded at 5 s each, with idempotency
> keys); one voice worker host; one Postgres with no replica; encrypted backups.

Status words used throughout:

| Word | Meaning |
|---|---|
| **Verified** | Implemented, and an automated test in the repo exercises it |
| **Implemented** | Code exists and is wired in, but no test (or only a narrow one) covers it |
| **Partial** | Some of the behaviour exists; named parts are missing |
| **Documented only** | Described in docs, not found in code |
| **Missing** | Not present |

---

## Summary in ten lines

1. Both "separate" databases (`vocura` and `hospital`) are two databases **inside one Postgres 16 container** (`compose.yaml:3-14`), with one superuser login shared by both services. They fail together.
2. There is **no connection pool** anywhere. Every request opens a new Postgres connection (`psycopg.connect()`), in both services.
3. Each caller turn runs inside **one transaction that row-locks the call** (`main.py:838-841`, `FOR UPDATE`) and keeps that connection open while it waits on Ollama (timeout 45 s, `main.py:374`) and the hospital API (5 s per request, `hospital_link.py:85`).
4. Every audit event takes **one global advisory lock** (`audit.py:34`, lock 870042) that is held until the surrounding transaction commits. Inside a turn, that can mean until the turn ends. This is the strongest suspected serialisation point (needs `pg_locks` measurement).
5. Admission control is **two global counters**: 12 open calls and 20 calls per minute (`main.py:301-307`). Call 13 is refused with HTTP 429. **There is no incoming-call queue.**
6. One voice container runs every call. LiveKit Agents gives each call its own process (`worker.py:19`, `num_idle_processes=1`). There is no second worker host and no capacity setting.
7. The LLM is a single Ollama instance on the host machine (`qwen3.5:4b`), called synchronously with no concurrency limit. It is not in Compose.
8. Search is mostly exact-match on indexed columns, plus one real full-text search (the hospital guide: GIN `tsvector`). Staff patient search uses `ILIKE '%…%'` and `LIKE '%digits'`, which no current index can serve.
9. Failure handling for bookings is strong: idempotency keys end to end, booking-outcome recovery, and the "never book twice" rule. Infrastructure resilience is weak: no backups, no restart policy or health check on the API, no TLS, and no secrets manager.
10. Before any real patient data: add backups, TLS, a per-service database role, a pool, short transactions around external calls, and a call queue. These are listed in Part 10.

---

## PART 1 — Databases and search

### 1.1 Deployment

| | Vocura DB | Hospital DB |
|---|---|---|
| Server | Compose service `db` (`postgres:16`), container `vocura-db-1` | **same server, same container** |
| Database name | `vocura` (`POSTGRES_DB`, `compose.yaml:6`) | `hospital` (`HOSPITAL_DB`, `compose.yaml:74`), created at startup by `services/hospital/app.py:48` |
| Login | `postgres` superuser, `PGPASSWORD=${POSTGRES_PASSWORD}` (`compose.yaml:30-32`) | same `postgres` superuser (`compose.yaml:71-73`) |
| Storage | named volume `records` → `/var/lib/postgresql/data` (`compose.yaml:8-9,113-114`) | same volume |
| Port | not published to the host (only reachable inside the Compose network) | same |
| Health check | `pg_isready` every 3 s (`compose.yaml:10-14`) | same |
| Schema management | `schema.sql` + `registry.sql` run on every API start (`main.py` lifespan, ~line 84) | `services/hospital/schema.sql` run at hospital start |
| Migrations tool | none: idempotent `CREATE … IF NOT EXISTS` / `ALTER … ADD COLUMN IF NOT EXISTS` | same |
| Pooling | **none**: `psycopg.connect()` per call site | **none**: `connect()` = `psycopg.connect(dbname=…)` (`app.py:38`) |
| Backups | **Missing** (no `pg_dump`, WAL archiving or replica anywhere in repo) | **Missing** |

Consequence: "hospital database down" and "Vocura database down" are the same event today. Because both services use the
superuser, either service can read or change the other's data.

### 1.2 Hospital schema (`services/hospital/schema.sql`, 89 lines)

Tables and keys: `departments`, `doctors` (→departments), `schedules` (→doctors), `slots` (→doctors, `UNIQUE(doctor_id, starts)`),
`patients` (`mrn UNIQUE`, phone `CHECK ~ '^[0-9]{10}$'`), `appointments` (→slots, →patients, `idempotency_key UNIQUE`),
`bills` (→appointments), `lab_orders` (→appointments), `messages` (→patients), `integrations`, `changes` (→slots,
→appointments), `idempotent_writes`, `verification_failures` (→patients), `desk_activity`, `api_log`.

Indexes:

| Index | Columns | Line |
|---|---|---|
| `slots_by_time` | `slots(starts)` | 21 |
| `patients_by_phone` | `patients(phone)` | 29 |
| `one_live_appointment_per_slot` | `UNIQUE appointments(slot_id) WHERE status <> 'cancelled'` | 39 |
| `appointments_by_patient` | `appointments(patient_id)` | 40 |
| `api_log_recent` | `api_log(at DESC)` | 88 |
| implicit | PKs; `mrn`, `doctors.code`, `departments.code`, `appointments.idempotency_key`, `slots(doctor_id, starts)` | — |

Not indexed: `patients.full_name`, `verification_failures(patient_id, at)`, `lab_orders(appointment_id)`,
`messages(patient_id)`, `appointments(status)`, `changes(slot_id)`.

### 1.3 Vocura schema (`services/api/schema.sql`, 494 lines; `registry.sql`, 29 lines)

43 tables. The ones that matter for load:

- `calls` (one row per call; PK `id uuid`)
- `turns` (PK `(call_id, turn_id)`; `turns_by_call (call_id, at)`, line 467)
- `call_events` (append-only audit; `call_events_by_call (call_id, seq)`, line 330)
- `handoffs`
- `hospital_sessions` (PK `call_id`)
- `slots` (local copy of hospital slots; PK `(clinic, starts)` after line 401; `his_id UNIQUE`)
- `bookings`
- `booking_attempts` (`UNIQUE (call_id, turn)`, line 361)
- `knowledge_sections` (two generated `tsvector` columns, both GIN-indexed: lines 96, 342)
- `model_memory` (PK `(purpose, key)`)
- `outreach` (`outreach_waiting` partial index, line 437)
- `day_requests` (partial unique, line 479)

Other indexes: `recent_voice_calls ON calls(opened_at)` (127) and `calls_device` (494).
**Not indexed:** `calls(his_patient)` (used by the patient record and the Departments brief) and `calls(closed_at)`.

### 1.4 Transactions and concurrency control (actual mechanisms)

| Mechanism | Where | What it protects |
|---|---|---|
| Row lock on the call for the whole turn | `main.py:838-841` (`SELECT … FROM calls … FOR UPDATE`) | Two turns of one call never interleave. **Side effect:** the lock and the connection are held across LLM and hospital HTTP calls. |
| Global advisory lock 870041 | `main.py:302` (call admission) | Counting open calls; serialises every `POST /api/calls`. |
| Global advisory lock 870042 | `audit.py:34`, `:42` | Makes `call_events.seq` order equal commit order for the SSE feed. Held **until the outer transaction commits** (the docstring at `audit.py:26-31` says so). |
| Advisory lock 870047 | `hospital_link.py:195` | One hospital sync at a time. |
| Advisory lock 870049 | `day_wait.py:104` | One waiting-list pass at a time. |
| `FOR UPDATE SKIP LOCKED` | `main.py:67-68` (notice outbox) | Notice delivery workers don't collide. |
| Hospital slot lock | `hospital/app.py:183` (`SELECT … FROM slots WHERE id=%s FOR UPDATE`) + partial unique index (line 39 of schema) | Two bookings of one slot: the second gets `409 slot_taken`. |
| Hospital idempotency | `app.py:355-380` (`replay`/`attempt`, `pg_advisory_xact_lock(hashtext(key))`) | A retried write returns the first answer, including a refusal. |
| Isolation level | Default READ COMMITTED everywhere, except `/slots` reads at REPEATABLE READ (`app.py:403`) | — |

### 1.5 Every search, traced

| # | Search | Entry point | Handler | Query / operator | Match type | Index used | At thousands of rows | Concurrency |
|---|---|---|---|---|---|---|---|---|
| S1 | Caller found by phone (on a call) | turn → `hospital_desk.converse` `hospital_desk.py:436` → `GET /api/v1/patients/lookup` | `hospital/app.py:428 lookup` | `WHERE phone=%s` (`=`) | exact | `patients_by_phone` B-tree | O(log n) + family rows; fine | Independent reads; each opens its own connection |
| S2 | Which family member | `hospital_desk.match_name` `:273` | Python, `difflib.SequenceMatcher` on a phonetic key (`sounds`, `:254`) | in memory over 1–5 first names | fuzzy, phonetic | n/a | n/a (tiny list) | n/a |
| S3 | Date-of-birth check | `hospital_desk.py:466` → `POST /patients/{id}/verify` | `app.py:441` | PK read `FOR UPDATE` + `count(*) FROM verification_failures WHERE patient_id=… AND at>now()-15 min` | exact | PK; **no index** on `verification_failures` | Seq scan of the failures table; grows forever (nothing deletes it) | Row lock per patient serialises guesses (good) |
| S4 | Staff patient search (desk) | `GET /api/staff/desk/patients?q=` `desk.py:77` | `hospital/app.py:749 find_patients` | `mrn=%s OR (phone LIKE '%'‖digits) OR full_name ILIKE '%q%'`, `LIMIT 20` | exact MRN, phone **suffix**, name **substring** | Only `mrn` could use an index; the OR plus leading wildcards force a **sequential scan** | Linear in patients; acceptable at 10⁴, noticeable at 10⁶ (measure) | Each request a full scan; CPU-bound under load |
| S5 | Hospital's own patient screen | `GET /patients` (HTML) `views.py:146` | same idea | `phone LIKE '%d%'` (**infix**) `OR mrn=… OR full_name ILIKE '%q%'` | substring | none | Seq scan | as S4 |
| S6 | Departments and doctors | `GET /departments`, `/doctors` `app.py:383,389` | full table read | none | — | PK | Tiny tables; no issue | — |
| S7 | Doctor/department questions on a call | `hospital_desk.about` (regex + local `clinics` table) | Vocura `clinics` (synced copy) | in-memory regex over a handful of rows | keyword | — | n/a | n/a |
| S8 | Free times offered on a call | `waitlist.choices` `waitlist.py:50` | Vocura local `schedulable_slots` view (`schema.sql:223`) | range on `starts`, `NOT EXISTS` against `bookings` and `appointment_waitlist`, `ORDER BY starts LIMIT n` | exact range | `slots` PK `(clinic, starts)` | Good: a clinic + time range read | Reads only; the copy is refreshed every 2 s (`hospital_link.follow`, `:213`) |
| S9 | Hospital slot feed | `GET /api/v1/slots`, `/changes` `app.py:397,411` | range on `starts` / `seq > after` | exact range | `slots_by_time`, `changes` PK | Good | Read at REPEATABLE READ |
| S10 | Patient's appointments | `GET /patients/{id}/appointments` `app.py:515` | `WHERE patient_id=…` | exact | `appointments_by_patient` | Good | — |
| S11 | Bill / report status | `GET /appointments/{id}/status` `app.py:548`, `/patients/{id}/visits` `:559` | PK, joins `bills`, `lab_orders` | exact | PK; **no index** on `lab_orders(appointment_id)` | Seq scan of `lab_orders` per call | — |
| S12 | Hospital guide answers | turn → `knowledge.answer_question` `knowledge.py:55` → `_answer` `:66` | SQL at `knowledge.py:76-81` | `websearch_to_tsquery` (OR of terms), `@@`, ranked by `ts_rank_cd`; `english` config, `simple` for Hindi | **full-text**, keyword | GIN on `indexed` / `indexed_simple` | Good for 10⁴–10⁵ passages | Then one LLM call to pick among top 5 (`knowledge.py:119-124`) unless cached |
| S13 | Answer cache | `model_memory.ask` `model_memory.py:69` | PK lookup on `(purpose, sha key)` | exact hash | PK | O(1) | Concurrent misses can both call the model (no single-flight) |
| S14 | Calls page / history | `GET /api/staff/calls?day=` → `calls.history` `calls.py:136` | day range + **6 correlated subqueries per row** over `call_events`, `turns` | range | `recent_voice_calls`, `call_events_by_call`, `turns_by_call` | Fine at hundreds of calls a day; `LIMIT 200` caps it | Read-only |
| S15 | A patient's calls | `calls.history(patient=…)` (`desk.py:85`, Departments brief `departments.py:82`) | `WHERE his_patient=…` | exact | **none** on `calls.his_patient` | Seq scan of all calls | — |
| S16 | Dropped-call memory | `resume.earlier` `resume.py:29` | `device_digest=… ORDER BY opened_at DESC LIMIT 1` | exact | `calls_device` | Good | — |
| S17 | Local-mode registry (no hospital) | `registry.py` | `name_key`, `birth_date`, `email` B-trees (`registry.sql:6-8`) | exact | yes | Good | Only used when no hospital is connected |

No semantic or vector search exists anywhere (no `pgvector`, no embeddings).

### 1.6 What would actually help each search

| Workload | Recommendation | Why | Not recommended |
|---|---|---|---|
| S4/S5 name search | `CREATE EXTENSION pg_trgm; CREATE INDEX patients_name_trgm ON patients USING gin (full_name gin_trgm_ops);` Then `ILIKE '%q%'` can use it, and `similarity()` / `%` gives typo-tolerant ranking for Indian names spelt several ways. | Names are not dictionary words, so stemming in `tsvector` does nothing useful. | `tsvector` full-text for names; pgvector |
| S4 phone suffix | Add a generated column `phone_last4 text GENERATED ALWAYS AS (right(phone,4)) STORED` with a B-tree, or a `reverse(phone) text_pattern_ops` index for `LIKE reverse('%digits')`. Split the OR into a `UNION` so each arm uses its index. | A B-tree cannot serve a leading `%`. | trigram on phone (works, but heavier than needed) |
| S3 | `CREATE INDEX ON verification_failures(patient_id, at)` and a cleanup of rows older than a day. | Lockout counting stays O(log n). | — |
| S11, S15 | `CREATE INDEX ON lab_orders(appointment_id)`; `CREATE INDEX ON calls(his_patient, opened_at DESC)`. | Plain FK lookups. | — |
| S12 guide | Keep FTS. Add `pgvector` **only if** call logs show many `knowledge.abstained` events for questions whose answer exists in the guide under different wording. The Calls page already lists these. | The guide is small, approved text; the LLM then picks from five candidates. Semantic recall would be a measured fix, not a default. | Elasticsearch / external search |
| Hot reads (departments, doctors, today's free times) | No Redis yet. They are already served from Vocura's local copy (`slots`, `clinics`). A per-process in-memory TTL cache is enough until there are several API instances. | Redis adds a network hop and a service to run for data that is already local. | Redis now |

---

## PART 2 — Incoming call lifecycle and load

### 2.1 Browser call, step by step

| Step | What happens | Code |
|---|---|---|
| 1 | Caller page posts `POST /api/calls` with language and a browser id | `apps/web/patient/Patient.tsx:98` |
| 2 | Admission: global lock 870041, count calls opened in the last 15 min with `closed_at IS NULL` (cap 12) and calls in the last minute (cap 20); else 429 | `main.py:301-307` |
| 3 | Insert `calls` row; create a LiveKit **access token** for room = call id, identity `demo-<call>`, TTL 10 min; return `token`, `rtc_url`, `close_secret` | `main.py:310-325` |
| 4 | Browser joins LiveKit with that token. **The room is created implicitly** by LiveKit on first join (no `CreateRoom` call). | LiveKit server, `rtc.yaml` |
| 5 | LiveKit dispatches a job to the registered agent server. Each job runs in its **own process** from the agent server's process pool. | `worker.py:19` `AgentServer(num_idle_processes=1)`, `@server.rtc_session()` `:186` |
| 6 | Worker waits for participant `demo-<room>`, reads language from token metadata, loads Silero VAD, builds Sarvam STT (`saaras:v3`) and TTS (`bulbul:v3`) with two-key failover | `worker.py:186-201`, `:41-58`, `sarvam_keys.py` |
| 7 | Greeting: worker polls `GET /internal/calls/{room}/transfer` every 2 s; the first answer decides the greeting (first-time / welcome back) | `worker.py:96-130`, `main.py transfer_state` |
| 8 | Caller speaks → VAD end-of-turn after 1.1 s silence (`min_endpointing_delay`) → Sarvam STT final text | `worker.py:193-202` |
| 9 | Worker posts `POST /internal/turn {call_id, turn_id, text}` (service token; timeout 55 s; one retry; then `recovered_reply` asks the API what happened) | `worker.py:150-183`, `outcome.py` |
| 10 | API `run_turn`: lock the call row, check idempotency by `turn_id`, then `reply_for` → rules, regex, answer cache, Ollama (`booking_intent` `main.py:373`, guide `pick` `knowledge.py:119`), hospital API calls (`hospital_link.send` `:79`), audit events; insert `turns`; commit | `main.py:823-879` |
| 11 | Reply text (Hindi localised by catalogue) → `session.say()` → Sarvam TTS → audio track | `worker.py:181-182` |
| 12 | End: browser posts `/api/calls/{id}/end` with `close_secret` (also on page unload via `keepalive`) → `closed_at`; open handoff marked failed | `Patient.tsx:~104`, `main.py end_call` |
| 13 | Hard stop: worker deletes the room after 15 min | `worker.py:218-220` |

Where the "LLM" sits: **not in the voice worker.** The worker is STT → HTTP → TTS. All language understanding is in the
API process, and most turns never reach Ollama: rules, regex grammars (`natural.py`) and the answer cache handle them
first (`turns.decided_by` records `rules`/`memory`/`model`).

### 2.2 Phone call

**Implemented, not production-proven.** `compose.phone.yaml` adds a `phone` service (`voice/phone.py`) that terminates
**Twilio Media Streams**:

- `/phone/incoming` validates `X-Twilio-Signature` (`phone.py:20-25`), issues a one-time ticket, and answers TwiML `<Connect><Stream>`.
- `/phone/media` (websocket) validates the ticket and the μ-law 8 kHz format, calls `POST /api/calls {"channel":"phone"}` (`:169`), and bridges audio into a LiveKit room (`bridge`, `:28`). There is a 900 s cap.

Tests: `api/test_phone.py`, `voice/test_phone_supervision.py`, `voice/check_phone.py`. There is no SIP trunk. The
caller's number is not passed to the API. When admission returns 429, the bridge raises and the call ends with
"The reception call has ended" (`phone.py:170`, TwiML `<Say>`). The caller is not held.

### 2.3 What happens at 1 / 10 / 50 / 100 / 500 callers (from code, not measured)

| Callers at once | What the code does |
|---|---|
| 1 | Normal path. |
| 10 | Admitted (cap 12). Ten agent processes on one host, each with VAD + two streaming Sarvam sockets. Turns hit a single uvicorn process. Whether replies stay under ~2 s depends on Ollama concurrency and on lock waits → **measure**. |
| 50 | 12 admitted at most; **38 get HTTP 429** ("Reception is at capacity", `Retry-After: 60`). Also, more than 20 joins in a minute get 429 even under 12 open. Phone callers are hung up. |
| 100 / 500 | Same: 12 served, the rest refused. Raising `MAX_ACTIVE_CALLS` alone would move the bottleneck to the limits in 2.4. |

Additional subtlety: an "open" call is one with `closed_at IS NULL` opened in the last 15 min. A browser that dies
without sending `/end` holds a capacity slot for up to 15 minutes (`main.py:303-305`).

### 2.4 Capacity limits found in code

| Limit | Value | Where | Notes |
|---|---|---|---|
| Open calls | 12 | `MAX_ACTIVE_CALLS`, `main.py:306` | global, not per worker |
| New calls per minute | 20 | `MAX_CALLS_PER_MINUTE`, `main.py:306` | global, not per IP |
| Call length | 15 min | `worker.py:219`, `run_turn` filter `main.py:840`, phone 900 s | — |
| Agent processes | one per call; 1 pre-warmed idle | `worker.py:19` | CPU/memory per process not measured; the framework's default load threshold applies (livekit-agents 1.9.1, `voice/requirements.txt`) — check its docs for the exact default |
| Voice hosts | 1 container (`network_mode: service:livekit`) | `compose.yaml:84-87` | Shares the LiveKit container's network namespace, so it must sit on the same host |
| API processes | 1 uvicorn process, no `--workers` | `compose.yaml:60` | `run_turn` is sync → runs in Starlette's thread pool (AnyIO default 40 threads: verify) |
| DB connections | Postgres default `max_connections` (check `SHOW max_connections`; the image default is 100) | — | Each in-flight turn, SSE tick, sync pass and background job holds one |
| Ollama | 1 instance on the host, `qwen3.5:4b`, `num_predict` 96 / 8, timeout 45 s / 20 s | `main.py:374-377`, `knowledge.py:122-124` | Parallelism is set by the host's `OLLAMA_NUM_PARALLEL`, not by Vocura. No semaphore in the API. |
| Sarvam | 2 keys, failover on failure | `sarvam_keys.py`, `worker.py:41-58` | Provider rate limits and concurrent-stream limits depend on the account plan: **check with Sarvam** |
| Staff live feed | each open desk polls the DB once a second with a new connection | `staff_stream.py:124,127-134` | 10 desks ≈ 10 connections/s |
| Hospital calls | new `httpx.Client` per request (no keep-alive), 5 s timeout | `hospital_link.py:84-86` | TCP setup on every call |

Each caller gets an isolated room (room name = call UUID), an isolated token (room-scoped, 10 min), an isolated agent
process, and a separate `calls`/`turns` state. **Verified** by `test_supervision.py`, `test_takeover.py` and others for
the room/token part.

---

## PART 3 — Call queueing

**There is no incoming-call queue.** Over capacity, a call is refused (`main.py:306-307`). The "waiting list" in the code
(`appointment_waitlist`, `day_requests`) is for appointment days. The hospital's `/queue` screen (`views.py:194`) is the
physical check-in queue. Neither holds callers.

### 3.1 Options for Vocura

| Option | Fit | Verdict |
|---|---|---|
| **PostgreSQL table + `FOR UPDATE SKIP LOCKED`** | Already the system of record. Transactional with `calls`. Volumes are tens to hundreds of waiting callers, not millions of messages. | **Use this.** |
| Redis (lists/streams, sorted sets) | Fast position counters, pub/sub. Adds a second state store that must agree with Postgres. | Only once several API instances need shared hot counters and Postgres is measured as the bottleneck. |
| RabbitMQ | Good work queues and DLQs. Needs a broker to run, and still needs Postgres for state. | Not justified at one hospital. |
| Celery | Task runner on top of a broker. Vocura's background jobs are already asyncio loops. | No. |
| Kafka | Event log for very high throughput, multi-consumer analytics. | No: far beyond the need. |

### 3.2 Design (Postgres)

```sql
CREATE TABLE call_queue (
  call_id      uuid PRIMARY KEY REFERENCES calls,
  channel      text NOT NULL,                 -- web | phone
  priority     smallint NOT NULL DEFAULT 0,   -- 0 normal, 1 returning caller with unfinished request, 9 urgent
  enqueued_at  timestamptz NOT NULL DEFAULT now(),
  state        text NOT NULL DEFAULT 'waiting' CHECK (state IN
               ('waiting','assigned','abandoned','expired','overflowed','callback','failed')),
  heartbeat_at timestamptz NOT NULL DEFAULT now(),   -- the caller is still on the line
  assigned_at  timestamptz, worker text, attempts smallint NOT NULL DEFAULT 0,
  max_wait     interval NOT NULL DEFAULT '3 minutes'
);
CREATE INDEX call_queue_next ON call_queue (priority DESC, enqueued_at) WHERE state = 'waiting';
```

**Assignment without double delivery** (one statement, any number of API instances):

```sql
UPDATE call_queue q SET state='assigned', assigned_at=now(), worker=$1, attempts=attempts+1
WHERE q.call_id = (SELECT call_id FROM call_queue
                   WHERE state='waiting' AND heartbeat_at > now() - interval '20 seconds'
                   ORDER BY priority DESC, enqueued_at
                   FOR UPDATE SKIP LOCKED LIMIT 1)
RETURNING call_id;
```

`SKIP LOCKED` lets two assigners run at once without taking the same row. The `UPDATE … RETURNING` is the commit
point, so if the assigner dies first, nothing is assigned.

How it fits LiveKit: LiveKit already dispatches *jobs* to agent processes. The queue governs **admission**, not
dispatch:

- `POST /api/calls` always creates the call and the room.
- If capacity is free, it marks the call admitted. Otherwise it inserts a `waiting` row and the caller hears a hold
  loop. For web, the agent plays it in a "lobby" mode. For phone, Twilio `<Enqueue>`/`<Play>` is a better fit: no
  agent process is used while waiting.
- When a call ends, the end handler runs the assignment statement and admits the next caller. The agent then starts
  the full session.
- Capacity is "admitted calls < N". N should come from measured worker capacity, not a constant.

Other rules:

| Rule | Mechanism |
|---|---|
| Position and ETA | Position = `count(*) WHERE state='waiting' AND (priority, enqueued_at) ahead`. ETA = position × rolling median handle time (from `calls.closed_at - opened_at` over the last hour). Say it as a range, never as a promise. |
| Hang-up | The web page sends a heartbeat every 5 s; Twilio sends a status callback. A sweeper marks `abandoned` when the heartbeat is older than 20 s. |
| Retry after failed assignment | If the agent doesn't join within 10 s, set the row back to `waiting` with `attempts+1`; after 3 attempts, `failed`, and staff are alerted. |
| Maximum wait | Past `max_wait`, offer a callback (3.3) or overflow to staff. |
| Human overflow | Reuse the existing handoff pipeline (`request_handoff`, triage alerts, pager) with a new reason "Queue overflow". |
| Monitoring | Waiting count, oldest wait and abandon rate on Live; per-hour charts from the table. |

**Urgent callers.** Urgency is only known once the caller speaks, and a queue must not suggest emergency care is
guaranteed. While a caller waits:

1. The first hold message, before any music, says: "If this is a medical emergency, hang up and call 112."
2. Optional: "Press 9 or say *emergency* to be put through to hospital staff now." This raises `priority` to 9 *and*
   rings staff through the existing urgent ladder (`triage.py`, `pager.py`).
3. It never makes the caller "first in line for the AI", because that path still can't treat anyone.

---

## PART 4 — Load balancing and distribution

### 4.1 Current single points of failure

| Component | Instances | If it fails |
|---|---|---|
| Postgres (`db`) | 1, no replica, no backups | Everything stops, both "systems" |
| API (`api`) | 1 process, **no `restart:` policy, no health check** (`compose.yaml:26-65`) | No new calls, no turns; existing calls go silent |
| LiveKit (`livekit`) | 1 node | All calls drop |
| Voice worker (`voice`) | 1 container on the LiveKit host | No agent for new calls; `restart: on-failure` |
| Ollama (host) | 1, outside Compose | Safety screening fails → calls go to staff (`main.py:589`) |
| Hospital API | 1, `restart: on-failure` | Booking/lookup go to staff; sync marks a problem |
| Web (`web`) | 1 | Desk and caller page unavailable |

### 4.2 How each tier should scale

| Tier | Mechanism | Blocking issue today |
|---|---|---|
| Voice workers | Run more agent-server containers on more hosts. They register with LiveKit, and LiveKit dispatches to the least-loaded one. Set the load function / threshold to measured CPU. | `network_mode: service:livekit` ties the worker to the LiveKit host. Change to `LIVEKIT_URL=ws://livekit:7880` on the Compose network. |
| FastAPI | N uvicorn workers or containers behind Nginx/Traefik. **No sticky sessions needed**: call state is all in Postgres. | Each instance multiplies DB connections → needs a pool (psycopg_pool or PgBouncer). The SSE feed works per instance already (cursor-based). |
| Hospital API | Same as FastAPI; stateless | Same pooling issue |
| Postgres connections | PgBouncer in transaction mode in front of Postgres, or `psycopg_pool` per process with a hard max | Turns hold connections during HTTP/LLM calls → must shorten transactions first (Part 7) |
| LLM | Ollama with `OLLAMA_NUM_PARALLEL` set, or vLLM on a GPU host. Put an **API-side semaphore** in front so overload makes callers wait or go to staff instead of timing out. | The model is on a laptop host today. |
| STT/TTS | Sarvam is external; concurrency is the account's. Track it per key. | Concurrent-stream limits unknown → ask Sarvam |
| Kubernetes | Not needed for one hospital. Compose on 2–3 VMs, or a managed Postgres + 2 app VMs, is enough. Consider it for multi-hospital tenancy. | — |

### 4.3 Stopping one overloaded API instance from affecting others

Run Nginx with health checks and `max_fails`. Give each API process a bounded pool and a request timeout shorter than
the worker's 55 s. Put a concurrency cap on Ollama calls. Separate background loops (hospital sync, outreach,
waiting-list worker, triage monitor) from request-serving processes: today they all run in the API lifespan, so they
compete with caller turns.

---

## PART 5 — Rate, concurrency and token limits

| Limit | Exists? | Where / value |
|---|---|---|
| New calls per minute (global) | **Implemented, verified** | 20/min, `main.py:306`; `check_booking.py:39` |
| Open calls (global) | **Implemented, verified** | 12, same line |
| Per IP | **Missing** | — |
| Per phone number | **Missing** (the number isn't passed) | — |
| Per browser | **Missing** (the device id now exists, `resume.py`, but isn't used for limits) | — |
| Staff login attempts | **Missing** (Basic auth with scrypt, `accounts.py:13`, no lockout or delay) | — |
| Patient DOB attempts (hospital) | **Verified** | 3 per 15 min per patient, `hospital/app.py:447-450`; test in `test_api.py` |
| Code attempts / demo verification | **Implemented** | `hospital_sessions.failures`; `demo_verification_limits` 10 min (`returning.py:77-95`) |
| LLM per request | **Implemented** | `num_predict` 96 (intent) / 8 (passage pick); temperature 0 |
| LLM concurrency | **Missing** | — |
| Turn text length | **Implemented** | 3000 chars (`Turn`, `main.py:~357`) |
| Call length | **Implemented** | 15 min (Part 2) |
| Turns per call | **Missing** | — |
| Sarvam usage budget | **Missing** (failover only) | — |
| Hospital API rate limit | **Missing** | — |

Definitions as they apply here:

- **Rate limiting** caps events per unit of time: calls per minute per IP or number.
- **Concurrency limiting** caps work in flight: open calls, Ollama requests at once.
- **Token budgeting** caps model output and input size per request (`num_predict`) and per call or day.
- **Throttling** slows or queues excess work instead of refusing it, e.g. "please hold" rather than 429.

Proposed limits (starting points to tune by measurement):

| Abuse | Limit |
|---|---|
| Spam from one source | ≤ 3 calls / 10 min per IP (web) and per caller number (phone, once the bridge passes `From`). Keep a hash, not the raw number. |
| Automated callers | The above, plus a turns-per-call cap (e.g. 60) and a "no speech for 45 s" hang-up |
| Staff login brute force | 5 failures / 15 min per username + per IP, then 15 min lock (mirror the hospital's DOB rule) |
| LLM exhaustion | Semaphore = `OLLAMA_NUM_PARALLEL`; wait ≤ 3 s, then the existing "Safety screening unavailable" → staff path |
| Speech exhaustion | Count streaming minutes per key per day; warn staff at 80% of budget; never start a call if both keys are marked failed in the last 5 min |
| Loops | Same reply three turns running → offer staff (`request_handoff`) |

Where: per-IP counting fits in `join()` with a small `call_admissions(ip_hash, at)` table (or Redis once there are
several API instances). The Ollama semaphore goes in a shared helper used by `booking_intent` and `pick`.

---

## PART 6 — Waiting, callbacks, recovery

| Feature | Status | Evidence |
|---|---|---|
| Call waiting / hold for an AI agent | **Missing** | 429 on capacity, `main.py:306` |
| Hold while staff are paged | **Verified** | Caller hears "Your request is still open with our staff" (`worker.py:104`), fallback after 90 s (`HANDOFF_TIMEOUT`, `main.py:122`), ladder in `triage.py`, pager `pager.py:47 escalate`; tests `test_escalation.py`, `test_triage.py` |
| Transfer to a person (listen / join / take over / hand back) | **Verified** | `triage.py`, `takeover_grants`, `supervision_sessions`; `test_takeover.py`, `test_supervision.py`, `tests/browser/desk.mjs` |
| Missed-call recovery (hung up before staff answered) | **Verified** | `calls.py:168` "call back" flag; desk "Hung up before staff answered" + Write up (`views.tsx WriteUp`); `handoffs.ended_at` |
| Staff callback **assignment** and tracking | **Partial** | Free-text write-up closes it (`resolve`). No assignee, due time, attempts or outcome states. |
| Patient-requested callback | **Partial** (local mode) | `visits.request_callback` `visits.py:19`, `finish_callback` `main.py:1010`; not offered on connected-mode calls |
| Dropped-call recovery | **Verified (web only)** | `resume.py`; 6 tests in `test_call_resume.py`. Phone not covered. |
| Turn retry after network error | **Verified** | Worker retries once, then `recovered_reply` (`outcome.py`); API idempotent on `turn_id` (`main.py:847-858`) |
| Appointment reminders, after-visit, missed-visit SMS | **Implemented** | `outreach.py` worker; the hospital `messages` table. **No real SMS gateway**: messages stop at the hospital's table. |
| Follow-up *calls* (outbound voice) | **Missing** | — |
| Automatic redial | **Missing** | — |

### Callback workflow (design)

Table `callbacks(id, call_id, patient_id NULL, phone_hash, phone_enc, reason, consent_at, state, assignee, due_at,
attempts, last_attempt_at, outcome, created_at)` with states `requested → assigned → attempted(n) → completed |
unreachable | escalated | cancelled`.

1. **Caller can't wait.** On a queue timeout, a handoff timeout, or the caller asking: "Shall a member of staff call
   you back on the number registered with the hospital?" Consent is recorded with time and wording (`consent_at`). The
   number comes from the hospital record or the phone bridge, never typed into an LLM prompt.
2. **De-duplication.** `UNIQUE (patient_id) WHERE state IN ('requested','assigned','attempted')` (or on `phone_hash`
   when the patient is unknown). A second request updates the reason and does not add a row.
3. **On the desk.** It appears in "Needs you" with the due time; the SSE feed already carries call events, so emit
   `callback.requested`.
4. **Accepting it** sets `assignee` with `UPDATE … WHERE state='requested'` (same atomic pattern as the queue).
5. **Attempts.** Each one is logged (`callback.attempted`, outcome: reached / no answer / wrong number). After 3
   unanswered attempts, the state becomes `unreachable`, and an SMS says "We tried to call you back; please call us."
6. **Escalation.** Past `due_at` with no assignee: the pager, as for urgent handoffs today (`pager.escalate`).
7. **Audit.** Every transition goes through `audit.record`, so the Calls timeline shows it.

---

## PART 7 — Reliability and failure handling

| Failure | What happens today | Evidence | Gap |
|---|---|---|---|
| Postgres down | `/api/calls` → 500; turns → 500; worker retries once then reads outcome (also fails) → caller hears the recovery line | `worker.py:162-179` | No DB HA; API has no restart policy |
| Hospital API down | Lookups/bookings raise `Unreachable` → "I can't reach the patient records right now" + handoff to staff; sync records `hospital_link.problem`; desk shows a red band | `hospital_desk.py:393-398`, `hospital_link.py:207-208`, `Console.tsx linkWords` | Fixed 2 s retry, no backoff or circuit breaker |
| Hospital switched Vocura off | `Disabled` → bookings go to staff | `hospital_link.py:96`, `main.py BOOKING_SWITCHED_OFF` | — (verified in `test_hospital_link.py`) |
| Booking write, response lost | Idempotency key = turn id → hospital `attempt()` replays the same answer; Vocura `booking_attempts` unique per (call, turn); `BookingUnknown` → 503 + `booking.unknown` audit; worker asks `/internal/calls/{call}/outcome` | `hospital/app.py:370`, `hospital_link.book :233`, `main.py:828-835`, `:886` | **Verified** (`test_booking_outcomes.py`, `check_restart.py`) |
| Two callers, same slot | Hospital row lock + partial unique index → second gets `409 slot_taken`; Vocura marks the slot booked locally and offers another | `hospital/app.py:183-187`, `hospital_link.refused :248` | **Verified** sequentially (`hospital/test_api.py:141`, `api/test_hospital_link.py:140`); not tested under true concurrency (L5) |
| Duplicate turn | Same `turn_id` → same reply; different text, same id → 409 | `main.py:847-851` | **Verified** |
| Ollama unavailable | `booking_intent` raises → "Safety screening unavailable" → handoff; guide `pick` fails → abstain | `main.py:589`, `knowledge.py:~108` | **Verified** in tests with patched model |
| Slow Ollama | Up to 45 s wait **while holding the call row and a DB connection**; the worker's 55 s timeout fires later | `main.py:374`, `worker.py:161` | Needs a much shorter budget (≈ 4–6 s) and a semaphore |
| STT/TTS key out of credit | `FallbackAdapter` switches keys mid-call; the failed key goes to the back for later calls | `worker.py:41-58`, `sarvam_keys.py` | **Verified** (`test_sarvam_keys.py`, `test_providers.py`). No second provider: if Sarvam itself is down, calls are silent. |
| Voice worker crash mid-call | `restart: on-failure`; a replacement worker joining checks transfer state before greeting (`worker.py:120`). Whether LiveKit re-dispatches the job to a new process: framework behaviour, **test it**. | — | Untested here |
| LiveKit disconnect | Browser gets `Disconnected` → resets; `/end` sent on unload; the dropped-call memory offers to carry on next time | `Patient.tsx:96`, `resume.py` | — |
| Network blip on a turn | One retry + outcome recovery | `worker.py:162-179` | — |
| Restart during work | Outbox (`notice_outbox`), `day_requests`, `outreach` and sync are table-driven and resume on start | `main.py` lifespan, `day_wait.py`, `outreach.py` | **Verified** partly (`check_restart.py`) |
| Dead-letter | `booking.unknown` events and `notice_outbox.status` act as durable failure records | — | No generic DLQ (not needed yet) |
| Health checks | `db`, `voice` only | `compose.yaml:10,102` | `api`, `hospital`, `livekit`, `web`: none |
| Event persistence | `call_events` append-only, commit-ordered; SSE resumes by cursor | `audit.py`, `staff_stream.py` | — |

The structural fix: **don't hold a transaction across network calls.** Split `run_turn` into:

- (a) a short transaction that locks the call, checks idempotency, and claims the turn (e.g. inserts the `turns` row
  with `reply=NULL`);
- (b) the LLM and hospital calls, with no locks held;
- (c) a short transaction that writes the outcome and audit events.

The booking path already has the pieces (an idempotent hospital write, `booking_attempts`, outcome recovery) to make
(b) safe.

---

## PART 8 — Security and data handling

| Area | Current state | Evidence | Risk for real data |
|---|---|---|---|
| Staff auth | HTTP Basic, scrypt hashes, two roles; **`DEV_NO_PASSWORD=1` bypasses passwords** (set in the local, uncommitted `compose.override.yaml`) | `main.py:123-143`, `accounts.py:12-33` | High if the override is ever deployed. No sessions, MFA or lockout. Basic credentials are sent on every request, so TLS is mandatory. |
| Authorization | Desk endpoints `Depends(operator)`; one desk role now | `main.py:128` | No per-department or least-privilege scopes |
| Internal endpoints | `X-Service-Token` compared with `compare_digest` | `main.py:825` | Shared static secret; rotate per environment |
| Hospital API | Bearer key, stored hashed; can be switched off | `hospital/app.py:254-267` | OK; add key rotation |
| Database credentials | One superuser for both services | `compose.yaml:30-32,71-73` | High: separate roles, least privilege, separate servers |
| Secrets | `.env` file (gitignored); keys never logged; Sarvam failure notes store hashes only | `sarvam_keys.py:27` | No secrets manager |
| Transport | API, web, LiveKit signalling on `127.0.0.1`, plain HTTP/WS; media on UDP 7882 (DTLS-SRTP by WebRTC); optional LAN TLS override | `compose.yaml:23-25,69,109`, `compose.lan.yaml` | Needs TLS everywhere for any network deployment |
| At rest | Plain Postgres volume | `compose.yaml:9` | Needs disk encryption and encrypted backups |
| Transcripts | Phone numbers, DOB and codes redacted before storing (`redact`); masked read-back | `redact.py:62,80`, `main.py:869` | Free speech can still contain health details; no retention limit |
| PII on screens | Staff screens show name/MRN/age; phone masked except last 4 (`card`, `hospital/app.py:600-603`); pager carries no patient data | — | Good practice; not a compliance claim |
| Audit trail | `call_events` per call; hospital `desk_activity`, `api_log` (14-day retention, `hospital/app.py:73`) | — | No staff-read audit (who viewed which record) |
| SQL injection | Parameterised queries throughout. f-strings are used only for constants/column names (`knowledge.py:76` `config`/`search` chosen in code; `hospital_desk.save` column names from code) | — | Low; keep those f-strings fed only by code |
| Retention / deletion | None for calls, turns, events, transcripts | — | Needs a policy |
| Backups | None | — | Blocking |

Things that would prevent a real-patient pilot: no backups, plain HTTP, a shared superuser, the password bypass
switch existing in code, no retention policy, no access logging of record views, no signed data-processing terms
with the speech provider (audio leaves the hospital to Sarvam), and an LLM on a developer machine. This report makes no
legal or regulatory compliance claim (for example DPDP Act 2023 or hospital accreditation). That needs a separate
review.

---

## PART 9 — Load testing plan (executable, no results claimed)

### 9.1 Tools

| Layer | Tool | What to run |
|---|---|---|
| HTTP API | **k6** | Scripts below against a copy of the stack with `MAX_ACTIVE_CALLS`/`MAX_CALLS_PER_MINUTE` raised |
| Turn logic without voice | k6 hitting `POST /internal/turn` with `X-Service-Token` and scripted caller lines (reuse `turn-examples.json`, `check_eval.py` fixtures) | isolates API + DB + Ollama |
| Voice end to end | `lk load-test` (LiveKit CLI) for media load. Synthetic callers: a small Python script using `livekit` rtc that joins with a token from `/api/calls` and plays recorded WAV prompts (`voice/check_journey.py` is a starting point). | real STT/TTS cost: use a Sarvam test budget |
| Database | `pg_stat_statements`, `pg_stat_activity`, `pg_locks`, `EXPLAIN (ANALYZE, BUFFERS)` | see 9.3 |
| LLM | A script sending N concurrent `/api/chat` requests with the real prompt, N = 1, 2, 4, 8 | records latency per concurrency level |
| Metrics | Prometheus + Grafana; `prometheus-fastapi-instrumentator` on the API; postgres_exporter; LiveKit's Prometheus endpoint (`prometheus_port` in `rtc.yaml`); cAdvisor for container CPU/RAM | — |

### 9.2 Scenarios

| # | Scenario | How | Pass criteria (to be agreed) |
|---|---|---|---|
| L1 | 10 / 50 / 100 / 500 simultaneous callers, admission only | k6 `POST /api/calls` ramp, caps raised | Admission p95 < 300 ms, no 5xx; then with caps on, exactly N admitted |
| L2 | Turn throughput | k6: V virtual callers each doing a 6-turn booking script (`/api/calls` then `/internal/turn` ×6) for V = 10, 25, 50, 100 | Turn p95 < 2.5 s, p99 < 4 s, 0 lost turns |
| L3 | Real voice, 10 and 25 calls | synthetic voice callers | End-to-end reply (end of speech → first audio) p95; CPU per agent process |
| L4 | Patient search | k6 on `/api/staff/desk/patients?q=` with names, MRNs, last-4 digits, against 10⁴/10⁵/10⁶ synthetic patients | p95 per data size; compare before/after trigram index |
| L5 | Same-slot race | 50 callers confirm the same slot at once | exactly 1 appointment; 49 told it is taken; no `booking.unknown` |
| L6 | Worker crash | kill the voice container mid-call at 10 calls | what callers hear; whether jobs resume; time to recover |
| L7 | Hospital down | stop `hospital` during L2 | every booking turn goes to staff within one turn; no stuck locks; recovers within 2 s of restart |
| L8 | Ollama slow | throttle Ollama (or 2 parallel max) during L2 | turns degrade to staff instead of 45 s silence (after the fix) |
| L9 | Queue overflow (after the queue exists) | 3× capacity arrivals | positions correct, no double assignment, abandon sweep works |

### 9.3 Commands

```sql
-- once per database
CREATE EXTENSION IF NOT EXISTS pg_stat_statements;   -- needs shared_preload_libraries in the container command
SELECT query, calls, mean_exec_time, max_exec_time FROM pg_stat_statements ORDER BY total_exec_time DESC LIMIT 20;
SELECT state, wait_event_type, wait_event, count(*) FROM pg_stat_activity GROUP BY 1,2,3;
SELECT locktype, objid, mode, granted, count(*) FROM pg_locks WHERE locktype='advisory' GROUP BY 1,2,3,4;  -- watch 870042
EXPLAIN (ANALYZE, BUFFERS) SELECT id FROM patients WHERE mrn='x' OR phone LIKE '%1234' OR full_name ILIKE '%sharma%' LIMIT 20;
```

Synthetic patients for S4 (in a scratch copy of `hospital`, never the demo data):

```sql
INSERT INTO patients(mrn, full_name, date_of_birth, phone)
SELECT 'T' || g, 'Test Person ' || g, date '1960-01-01' + (g % 20000), lpad((9000000000 + g)::text, 10, '0')
FROM generate_series(1, 1000000) g;
```

### 9.4 Metrics to record

API p50/p95/p99 per route · turn time split into DB wait / lock wait / Ollama / hospital (add timing spans in
`run_turn`; `turns.ms` already stores the total) · STT finalisation delay · TTS time to first byte · end-to-end reply
time · calls admitted/refused per minute · queue wait (later) · dropped calls · `booking.failed`/`booking.unknown`
count · DB connections in use and waiting · CPU/RAM per container and per agent process · 4xx/5xx rate.

How to read them: if turn p95 grows while Ollama time is flat, look at `pg_locks` (870042, call row locks). If DB
connections hit the ceiling before CPU does, pooling and shorter transactions come first. If agent CPU saturates first,
add worker hosts. If Ollama latency grows linearly with concurrency, the model host is the limit: add parallelism or a
GPU server.

---

## PART 10 — Recommendations

### A. Current architecture

```
 Browser caller ──HTTPS?(no: http, localhost)──► web (Vite build, :5173)
      │  POST /api/calls (token)                       │ proxy /api
      ▼                                                ▼
 LiveKit server (:7880 ws, :7882 udp) ◄─────────── api (FastAPI, 1 uvicorn proc, :8000)
      ▲   dispatch job                                 │  ├─ Ollama on host (qwen3.5:4b)  /api/chat
      │                                                │  ├─ hospital API  /api/v1  (Bearer key, 5 s)
 voice worker (livekit-agents 1.9.1,                   │  ├─ Postgres db: database "vocura"
   1 process per call, Silero VAD,                     │  └─ background: hospital sync 2 s, outreach,
   Sarvam STT saaras:v3 / TTS bulbul:v3)               │        waiting list, triage monitor, notices
      │  POST /internal/turn (service token)  ─────────┘
      │
 Twilio (optional) ─► phone bridge (aiohttp, Media Streams) ─► LiveKit room + POST /api/calls

 hospital (FastAPI + Jinja front office, :8100) ──► Postgres db: database "hospital"   (same container as "vocura")
 Staff desk (browser) ── SSE /api/staff/events (DB poll every 1 s per desk) ──► api
 Pager (ntfy, optional) ◄── api
```

### B. Feature audit

| Feature | Current implementation | Location | Status | Missing |
|---|---|---|---|---|
| Browser voice call | LiveKit room per call, agent per process | `main.py:295`, `worker.py:186` | Verified | Capacity from measurement |
| Phone calls | Twilio Media Streams bridge | `voice/phone.py` | Implemented | Caller number, hold/queue, SIP option |
| Admission limits | 12 open / 20 per min | `main.py:301-307` | Verified | Queue, per-IP/number |
| Call queue | — | — | Missing | Part 3 |
| Patient lookup by phone | exact, indexed | `hospital/app.py:428` | Verified | — |
| DOB verification + lockout | 3 per 15 min | `hospital/app.py:441` | Verified | index on failures |
| One-time code for sensitive actions | SMS code via hospital | `hospital_desk.py:557` | Verified | real SMS gateway |
| Staff patient search | ILIKE / LIKE, seq scan | `hospital/app.py:749` | Implemented | trigram + suffix index |
| Free-time search | local slot copy | `waitlist.py:50` | Verified | — |
| Guide answers | FTS + LLM pick + cache | `knowledge.py:66-124` | Verified | measure abstains before adding vectors |
| Answer cache | exact hash | `model_memory.py:69` | Verified | single-flight on misses |
| Booking idempotency | turn-id keys end to end | `hospital_link.py:233`, `hospital/app.py:370` | Verified | — |
| Handoff to staff + takeover | ladder, pager, takeover | `triage.py`, `pager.py` | Verified | — |
| Callbacks | write-up on missed handoffs | `views.tsx`, `visits.py` | Partial | assignee, attempts, consent |
| Dropped-call memory | browser id, 30 min | `resume.py` | Verified (web) | phone |
| Reminders / outreach | worker + hospital messages | `outreach.py` | Implemented | SMS gateway |
| Waiting list for full days | backup booking + auto move | `day_wait.py` | Verified | — |
| Live staff feed | SSE, 1 s DB poll | `staff_stream.py` | Verified | LISTEN/NOTIFY to cut polling |
| Speech key failover | 2 Sarvam keys | `sarvam_keys.py` | Verified | second provider |
| Backups | — | — | Missing | pg_dump/WAL |
| TLS | LAN override only | `compose.lan.yaml` | Partial | everywhere |
| Rate limit on staff login | — | — | Missing | lockout |
| Metrics | `turns.ms` only | `main.py:868` | Partial | Prometheus |

### C. Ten most important limits (by evidence)

1. **Turn transaction spans LLM and hospital calls** (`main.py:838` + `:374` + `hospital_link.py:85`): holds a row lock and a DB connection for up to ~45 s.
2. **Global audit advisory lock held to commit** (`audit.py:34`): every turn that records an event can wait on every other. Measure with `pg_locks`.
3. **No connection pool** in either service; connections scale 1:1 with in-flight work, against a fixed `max_connections`.
4. **No call queue**; call 13 and above are refused (`main.py:306`), and phone callers are dropped.
5. **Single Ollama on a host machine**, no concurrency control, 45 s timeout.
6. **One database server for both systems**, superuser shared, **no backups**.
7. **One voice host** tied to the LiveKit container's network (`compose.yaml:86`); no capacity configuration.
8. **One API process**, also running all background loops; no health check or restart policy.
9. **Staff patient search scans the table** (`ILIKE '%…%'`, `LIKE '%digits'`).
10. **No TLS, no login lockout, and a password-bypass switch** in code.

### D. Technology comparison (only where it solves a real problem)

| Tool | Need | Problem solved | Replaces / complements | Integration | Ops cost | When |
|---|---|---|---|---|---|---|
| `psycopg_pool` | Yes | Bounded connections per process | complements `psycopg.connect()` | Low (wrap `connect`) | none | Now |
| PgBouncer | Yes, with >1 API instance | Caps total server connections | complements pool | Low–medium (transaction mode; advisory xact locks are fine, session locks are not) | small | 50–100 callers |
| `pg_trgm` | Yes | Name search without scans; typo tolerance | replaces bare ILIKE scan | Low (extension + index) | none | Before pilot |
| Postgres full-text | Already used | Guide retrieval | — | — | — | — |
| pgvector | Not yet | Paraphrase recall in the guide | complements FTS | Medium (embeddings model, re-index) | small | Only if abstain data shows misses |
| Postgres queue (`SKIP LOCKED`) | Yes | Hold callers, atomic assignment | replaces 429 | Medium | none | Before pilot |
| Redis | Later | Shared counters / rate limits across instances, pub/sub instead of 1 s polls | complements Postgres | Medium | one more service | Multi-instance |
| RabbitMQ / Celery / Kafka | No | — | — | High | high | Not justified |
| Nginx or Traefik | Yes | TLS, health-checked load balancing, request timeouts | replaces direct port exposure | Low | small | Before pilot |
| Kubernetes | Not yet | Multi-hospital scheduling, autoscaling | replaces Compose | High | high | Multi-hospital |
| Prometheus + Grafana | Yes | Seeing the limits above | — | Low–medium | small | Before load tests |
| vLLM / GPU host | Likely | LLM concurrency | replaces laptop Ollama | Medium | GPU cost | 50–100 callers |

### E. Recommended architecture (pilot → 100 callers)

```
            Internet / hospital LAN
                    │ TLS
             ┌──────▼──────┐
             │ Nginx/Traefik│  TLS, health checks, timeouts, per-IP limits
             └──┬───────┬───┘
       /api ×2–3│       │ web (static)
     ┌──────────▼─┐   ┌─▼────────┐
     │ api (N)     │   │ web      │
     │ pool≤20 each│   └──────────┘
     └─┬──┬──┬──┬──┘
       │  │  │  └─► LLM service (Ollama w/ NUM_PARALLEL or vLLM on GPU) behind an API-side semaphore
       │  │  └────► hospital API (N, pooled)
       │  └───────► PgBouncer ─► Postgres "vocura" (primary + streaming replica, WAL archive)
       │
     jobs (1 process): hospital sync, outreach, waiting list, triage monitor, queue sweeper
       │
 LiveKit (1 node; 2+ at scale) ◄── voice workers on 2+ hosts (Compose network, not service network)
 Twilio ─► phone bridge (N) ─► LiveKit; holds callers via the Postgres call queue
 Hospital DB on its own server and role (as a real HIS would be)
 Prometheus/Grafana scraping api, Postgres, LiveKit, containers
```

### F. Roadmap

**1. Essential before a real hospital pilot**

- Backups: nightly `pg_dump` + WAL archiving, with a tested restore.
- TLS everywhere through a reverse proxy.
- Separate DB roles per service; move the hospital DB off the shared server (or at minimum its own role and grants).
- Remove `DEV_NO_PASSWORD` from deployable code paths. Add a staff login lockout.
- `restart:` and health checks for `api`, `hospital`, `livekit`, `web`.
- Short transactions in `run_turn` (Part 7); Ollama timeout ≈ 5 s plus a semaphore.
- Connection pool in both services.
- Postgres call queue with hold message, 112 notice and overflow to staff.
- Indexes: `pg_trgm` on names, phone suffix, `verification_failures`, `lab_orders`, `calls.his_patient`.
- Retention policy for transcripts and events.
- Prometheus metrics. Run the L1–L7 tests.

**2. For 50–100 concurrent callers**

- Voice workers on 2+ hosts.
- 2–3 API instances behind the proxy, with PgBouncer.
- Background jobs split into their own process.
- LLM on a GPU host (vLLM or tuned Ollama).
- Per-IP / per-number rate limits.
- Callback workflow.
- Phone caller number passed through (for limits, dropped-call memory and callbacks).
- LISTEN/NOTIFY instead of 1 s polling for the staff feed.
- Sarvam capacity agreed in writing.

**3. Multi-hospital**

- Tenant id on every table, or one database per hospital.
- Kubernetes or a managed container platform.
- Redis for cross-instance rate limits and presence.
- Multiple LiveKit nodes / LiveKit Cloud.
- Second speech provider.
- Per-tenant secrets in a manager (Vault / cloud KMS).
- Audit of record views.

### G. Exact changes required (not implemented)

| Area | File / object | Change |
|---|---|---|
| Pooling | new `services/api/db.py`; every `psycopg.connect()` call site in `services/api/*.py`; `services/hospital/app.py:38 connect` | `psycopg_pool.ConnectionPool` with `max_size` from env; replace direct connects |
| Turn transaction | `services/api/main.py run_turn` (~838-879), `reply_for` (~541), `hospital_desk.py` callers of `hospital_link.request`, `knowledge.py:119`, `main.py:373` | Claim the turn → release locks → external calls → write the result. Ollama timeout from env, default ~5 s; shared semaphore helper |
| Audit lock | `services/api/audit.py:26-42` | Record events after the external calls; or assign SSE order from a sequence plus a commit-time cursor (`pg_current_xact_id`/`xmin` horizon) instead of a global lock |
| Call queue | new `services/api/call_queue.py`; `schema.sql` (`call_queue` table + index); `main.py join` and `end_call`; `worker.py` (hold mode); `voice/phone.py` (Twilio `<Enqueue>`/hold); `apps/web/patient/Patient.tsx` (position/heartbeat); `apps/web/staff/Live.tsx` (waiting count) | Part 3 design |
| Rate limits | `main.py join` (per-IP/number table), `main.py operator` + `accounts.py authenticate` (login lockout table) | Part 5 |
| Search indexes | `services/hospital/schema.sql` | `CREATE EXTENSION pg_trgm`; trigram index on `patients.full_name`; `phone_last4` or `reverse(phone)` index; `verification_failures(patient_id, at)`; `lab_orders(appointment_id)` |
| Search queries | `services/hospital/app.py:749-757`, `views.py:146-148` | Split the OR into a `UNION`; order by `similarity()` |
| Vocura indexes | `services/api/schema.sql` | `calls(his_patient, opened_at DESC)`; `calls(closed_at) WHERE closed_at IS NULL` |
| Callbacks | `schema.sql` (`callbacks`), new `callbacks.py`, `audit.py KINDS`, `staff_stream.py SHOWN`, `calls.py step`, `apps/web/staff/views.tsx` | Part 6 |
| Phone number | `voice/phone.py:169` (pass `From`, hashed), `main.py Intake` | Enables per-number limits, phone dropped-call memory, callbacks |
| Compose | `compose.yaml` | `restart: unless-stopped` + health checks for api/hospital/livekit/web; voice off `network_mode: service:livekit`; separate DB roles; proxy service; `pg_stat_statements` preload; Prometheus/Grafana (separate file) |
| Uvicorn | `compose.yaml:60` | `--workers N` only after pooling; move background loops to a `jobs` service (`main.py` lifespan, `hospital/app.py` lifespan) |
| Staff feed | `services/api/staff_stream.py:124-134` | `LISTEN call_events` with `NOTIFY` from `audit.record`, fall back to a slower poll |
| Retention | new scheduled job | Delete or anonymise `turns.said`, `call_events` details and transcripts after the agreed period |
| Metrics | `main.py` (instrumentator), `worker.py` (STT/TTS timings), `hospital/app.py` | Prometheus endpoints |

---

### What this audit could not verify

- The real capacity of a deployment. Load was measured on one development laptop only (README); re-run
  `check_load.py` on the target machine.
- Postgres memory settings of the running container (`max_connections` is 100; the app roles are capped at 60 and 25).
- Ollama's host configuration (`OLLAMA_NUM_PARALLEL`, GPU/CPU, memory).
- Sarvam's concurrency and rate limits for these keys.
- LiveKit Agents' default load threshold and crash re-dispatch behaviour in version 1.9.1 (check the framework docs or test L6).
- Sarvam's and Twilio's behaviour under many simultaneous calls; no real phone number or speech session was used in
  the load tests. (Lock 870042 is no longer held across a model call: model calls now run outside the transaction.)
