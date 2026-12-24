# M9 wiring: simulated document delivery

**Section 1 is applied** (2026-12-24). The rest describes how it works and what is still open.

`services/api/documents.py` (commands and routes) and `document_store.py` (file checks, scan, storage). Nothing here
sends mail, calls a carrier or handles a real document.

**Real encryption at rest is not done.** The test files are stored unencrypted. See "Encryption" below.

## 1. What to add

`main.py`, with the other imports and after `tracing.mount(app, operator)`:
```python
import documents
documents.mount(app, operator)
```
With the flag off `mount` returns at once, so every route is 404 and the OpenAPI list does not change.
`main.py` is the only application file, besides `retention.py`, that may import it. A test checks this.

`compose.yaml` (api) and `x-v2s` in `tests/v2s/compose.v2s.yaml`, plus the environment example:
```yaml
  V2S_DOCUMENTS: ${V2S_DOCUMENTS:-off}   # off or simulated
```
Any other value stops the API from starting. So does `simulated` unless `VOCURA_ENV` is set to
`development`. `compose.yaml` fills in `development` when nothing is set, so under Compose a deployment must set its own value. Changing it needs a restart.

`retention.py`: replace `run()`. The transcript sweep commits first. Documents then get their own connection and transaction,
and give up after 5 seconds on a lock, so they can never block or undo the deletion of transcripts. If they fail, the worker
tries again in five minutes. This runs with the flag off too, so old test data still goes:
```python
def run():
    import callbacks
    import documents
    import limits
    with psycopg.connect() as db:
        cleared = sweep(db)
        callbacks.forget(db, days())  # notes on closed call-back requests (their phone numbers go when they close)
        limits.forget(db)  # request counters older than a day
    with psycopg.connect() as db:  # on its own: must never hold up the transcripts above
        documents.forget(db, days())  # simulated document files and requests; their audit rows stay for a year
    return cleared
```

`schema.sql`, at the end. The tables stay empty while the flag is off:
```sql
-- M9 document delivery, simulated only (documents.py). Unused unless V2S_DOCUMENTS=simulated. patient is the hospital's id.
CREATE TABLE IF NOT EXISTS document_roles (
  username text NOT NULL REFERENCES staff_accounts(username) ON DELETE CASCADE,
  role text NOT NULL CHECK (role IN ('upload','review','release','revoke')), PRIMARY KEY (username, role)
);
CREATE TABLE IF NOT EXISTS document_files (  -- synthetic test files only: NOT encrypted
  file_id uuid PRIMARY KEY, content bytea NOT NULL, sha256 text NOT NULL,
  synthetic boolean NOT NULL DEFAULT true CHECK (synthetic)
);
CREATE TABLE IF NOT EXISTS documents (
  id uuid NOT NULL, version integer NOT NULL, patient bigint NOT NULL, kind text NOT NULL, media_type text NOT NULL,
  file_id uuid NOT NULL UNIQUE, current boolean NOT NULL DEFAULT true, uploaded_by text NOT NULL,
  uploaded_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (id, version)
);
CREATE UNIQUE INDEX IF NOT EXISTS one_current_document ON documents(id) WHERE current;
CREATE TABLE IF NOT EXISTS document_consents (
  id uuid PRIMARY KEY, patient bigint NOT NULL, proxy_digest text NOT NULL, recorded_by text NOT NULL,
  recorded_at timestamptz NOT NULL DEFAULT now(), withdrawn_by text, withdrawn_at timestamptz
);
CREATE TABLE IF NOT EXISTS document_requests (
  id uuid PRIMARY KEY, document_id uuid NOT NULL, version integer NOT NULL,
  recipient text NOT NULL CHECK (recipient IN ('patient','proxy')), consent_id uuid REFERENCES document_consents,
  state text NOT NULL CHECK (state IN ('requested','verified','approved','issued','redeemed','expired','denied','revoked',
    'delivery_failed')),
  delivery text NOT NULL DEFAULT 'none' CHECK (delivery IN ('none','unknown','accepted','failed')),
  requested_by text NOT NULL, verified_by text, approved_by text,
  token_digest text UNIQUE, token_expires timestamptz, attempts integer NOT NULL DEFAULT 0, sends integer NOT NULL DEFAULT 0,
  created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (document_id, version) REFERENCES documents(id, version),
  CHECK ((recipient='proxy') = (consent_id IS NOT NULL)),
  CHECK (state NOT IN ('issued','redeemed') OR (approved_by IS NOT NULL AND token_digest IS NOT NULL
    AND token_expires IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS document_requests_document ON document_requests(document_id, version);
CREATE TABLE IF NOT EXISTS document_commands (  -- idempotency keys of finished commands
  actor text NOT NULL, key uuid NOT NULL, digest text NOT NULL, target uuid NOT NULL,
  at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (actor, key)
);
CREATE TABLE IF NOT EXISTS document_events (  -- the audit: ids and fixed codes only
  seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, at timestamptz NOT NULL DEFAULT clock_timestamp(),
  command text NOT NULL, actor text NOT NULL, outcome text NOT NULL, request_id uuid, document_id uuid, version integer,
  from_state text, to_state text, consent_id uuid,
  username text, role text  -- a document role given to or taken from this staff login
);
CREATE INDEX IF NOT EXISTS document_events_request ON document_events(request_id, seq);
```
**When wiring, change the tests too.** `test_documents.py` must drop its `DDL` copy and `mount_documents_and_create_tables`
and use the real `schema.sql` and `main.app`. Until then its results say nothing about the wired application. `main.py`
mounts at import, so set `V2S_DOCUMENTS=simulated` before `main` is first imported. Keep one check of `main.app` with the flag off.

Roles are given on the command line only, inside the API container:
`python documents.py grant <username> upload|review|release|revoke` (or `remove`).

## 2. Routes
Staff commands use the normal desk sign-in. Every POST needs an `Idempotency-Key` header (a UUID).

| Route | Role |
|---|---|
| `POST /api/staff/documents`, `.../documents/{id}/versions` | upload |
| `POST /api/staff/document-consents` | review |
| `POST /api/staff/document-consents/{id}/withdraw` | revoke |
| `POST /api/staff/document-requests`, `.../{id}/verify`, `/issue`, `/resend` | release |
| `POST .../{id}/approve`, `/deny` | review |
| `POST .../{id}/revoke` | revoke |
| `GET .../{id}` (state and delivery) | any of the four |
| `POST /api/documents/redeem` | none: link token, the patient's birth date and, for a proxy, the proxy's identity number |

## 3. States
`requested → verified → approved → issued → redeemed` or `expired`.
- `denied` from requested or verified. `revoked` from any open state.
- `issued → delivery_failed` when the mail service refuses the message. `resend` goes back to `issued`.
- The system revokes when a newer version is uploaded (at once), when a proxy's consent is withdrawn (at the next command
  on that request) or after three tries with wrong details. An overdue link becomes `expired` at the next command.
- `delivery` is separate: `none`, `unknown` (sent, or the answer was lost), `accepted` (by the fake inbox), `failed`.
  No value means "received" or "read". `redeemed` means the link was used and the file handed out.

## 4. Choices to confirm
1. **Separate role table.** `schema.sql` sets every account to `receptionist` at each start, the hospital's one-desk-role
   decision. The four roles are therefore kept apart from the desk role. No route can grant them.
2. **Four eyes.** The plan asks for separate roles and commands but does not say one person may not hold two. Here the
   approver must not have uploaded, requested or verified the same release, or recorded the proxy consent it relies on,
   whatever roles they hold. A release to the patient needs at least two people. A release to a proxy may need three:
   recording a consent and approving are both the review role, so it takes a second reviewer unless the person who
   uploads or requests also holds that role and records the consent.
3. **Own consent record.** `proxy_consents` allows seeing or moving an appointment. That is not permission to receive a
   document, so a separate consent is needed, bound to the patient. Only a keyed digest of the proxy's identity number is kept.
4. **Own audit table.** `call_events` needs a call and feeds the call screens. `document_events` holds ids, staff logins and
   fixed codes. Refusals are saved too. Not in it: requests without a valid sign-in, malformed ones (422), requests over the
   address limit (429), and a command cut off by a database failure.
5. **Identity check.** The hospital's existing birth-date check, when staff verify and again at redemption. Three wrong dates
   also lock that patient's voice identification for 15 minutes, as today. It needs a connected hospital.
6. **Limits.** Link 15 minutes, 3 sends, 3 wrong tries per link and 3 per request when staff verify. Redemption: 10 tries
   a minute per network address. Callers whose address is not known share 60 a minute, so one of them can use up the share of
   the others for a minute. Behind the web proxy that is everyone until `TRUSTED_PROXIES` is set.
   A try is given back when the hospital does not answer or has locked the patient, or when the stored file is damaged.
7. **A lost answer.** Repeating a redemption with the same key says "already collected" and does not give the file again.
   The recipient needs a new request.
8. **Status is a GET** without a key, because reading twice changes nothing. It is audited.
9. **How long.** Audit rows 365 days. Files, requests, idempotency keys and withdrawn consents `TRANSCRIPT_DAYS`. A consent
   that is never withdrawn has no end date and is kept until someone withdraws it, and so are the document roles.
10. **Timing.** The refusal text is the same, but the time is not. An unknown link is refused at once, a real one after asking
   the hospital, so whoever holds a real link can tell that it is real. Tokens have 256 random bits, so this does not help
   guessing. A wrong proxy identity is refused before the hospital is asked, so its holder, or staff who verify, can tell
   it from a wrong birth date.
11. Role changes made on the command line are audited with the actor `console`. Who typed them is not known.

## 5. Simulated or not done
- **Encryption.** The API image has no cryptography package, so none was added and no cipher was written. `SyntheticStore`
  reports `encrypted = False` and refuses files without the text `VOCURA SYNTHETIC TEST DOCUMENT`. This protects against
  mistakes, not against someone who adds the text to a real file. Options for a real store, each a class with `put`, `get`, `delete`:
  - Add the `cryptography` package and use AES-GCM with a key per file, wrapped by a key kept outside the database. Protects
    database dumps too. Needs key storage, rotation and a recovery plan. Recommended.
  - A hospital document system or object store with its own managed keys. The least key handling in VOCURA.
  - Disk or volume encryption only. Protects a stolen disk, not a database dump or a database login.
- **Backups.** The files are in PostgreSQL, so any database backup contains them, unencrypted.
- **Scanner.** Fake: it knows one test pattern. The step itself is real, runs at upload and again before each send, and
  lets nothing through unless the answer is exactly "clean".
- **Mail.** Fake: a list in the memory of one API process. No route shows it, so a browser demo cannot fetch a link yet.
- **No screens** and no list of open requests. A reviewer approves by id and cannot open the file, so a wrong file
  uploaded for the right patient would not be noticed. Decide this before any real use.
- **Real mail** needs approval, a verified address from the hospital (never one typed in a request) and a delivery policy.
- `DEV_NO_PASSWORD=1` lets anyone act as any account, so the roles prove nothing there.

The carrier note is in `docs/v2s/M9-CARRIERS.md`.
