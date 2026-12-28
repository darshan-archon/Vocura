-- The hospital's own records. Times are India wall-clock times (timestamp without zone), as in Vocura.
CREATE TABLE IF NOT EXISTS departments (
    id serial PRIMARY KEY, code text UNIQUE NOT NULL, name text NOT NULL, name_hi text NOT NULL,
    location text NOT NULL, location_hi text NOT NULL, preparation text NOT NULL, preparation_hi text NOT NULL
);
CREATE TABLE IF NOT EXISTS doctors (
    id serial PRIMARY KEY, code text UNIQUE NOT NULL, name text NOT NULL, name_hi text NOT NULL,
    department_id int NOT NULL REFERENCES departments, qualification text NOT NULL, room text NOT NULL,
    languages text[] NOT NULL DEFAULT '{English,Hindi}'
);
-- Published so a caller can ask for a lady doctor (a common request). Synthetic data.
ALTER TABLE doctors ADD COLUMN IF NOT EXISTS gender text CHECK (gender IN ('female', 'male'));
CREATE TABLE IF NOT EXISTS schedules (
    doctor_id int NOT NULL REFERENCES doctors, weekday int NOT NULL CHECK (weekday BETWEEN 1 AND 7),
    starts time NOT NULL, ends time NOT NULL, slot_minutes int NOT NULL DEFAULT 15,
    PRIMARY KEY (doctor_id, weekday, starts)
);
CREATE TABLE IF NOT EXISTS slots (
    id bigserial PRIMARY KEY, doctor_id int NOT NULL REFERENCES doctors, starts timestamp NOT NULL,
    status text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'booked', 'blocked')),
    UNIQUE (doctor_id, starts)
);
CREATE INDEX IF NOT EXISTS slots_by_time ON slots (starts);
CREATE TABLE IF NOT EXISTS patients (
    id bigserial PRIMARY KEY, mrn text UNIQUE NOT NULL, full_name text NOT NULL, date_of_birth date NOT NULL,
    sex text CHECK (sex IN ('F', 'M', 'O')), phone text NOT NULL CHECK (phone ~ '^[0-9]{10}$'),
    language text NOT NULL DEFAULT 'en' CHECK (language IN ('en', 'hi')), email text,
    registered_via text NOT NULL DEFAULT 'front desk' CHECK (registered_via IN ('front desk', 'voice reception')),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS patients_by_phone ON patients (phone);
CREATE SEQUENCE IF NOT EXISTS mrn_numbers START 2410001;
CREATE TABLE IF NOT EXISTS appointments (
    id bigserial PRIMARY KEY, slot_id bigint NOT NULL REFERENCES slots, patient_id bigint NOT NULL REFERENCES patients,
    visit_type text NOT NULL CHECK (visit_type IN ('new', 'follow-up', 'referral')),
    status text NOT NULL DEFAULT 'booked' CHECK (status IN ('booked', 'arrived', 'completed', 'cancelled', 'no-show')),
    source text NOT NULL CHECK (source IN ('front desk', 'voice reception')),
    token int, idempotency_key text UNIQUE,
    created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS one_live_appointment_per_slot ON appointments (slot_id) WHERE status <> 'cancelled';
CREATE INDEX IF NOT EXISTS appointments_by_patient ON appointments (patient_id);
CREATE TABLE IF NOT EXISTS bills (
    appointment_id bigint PRIMARY KEY REFERENCES appointments, amount int NOT NULL,
    status text NOT NULL CHECK (status IN ('processing', 'payment due', 'settled')),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS lab_orders (
    id bigserial PRIMARY KEY, appointment_id bigint NOT NULL REFERENCES appointments, test text NOT NULL,
    status text NOT NULL CHECK (status IN ('processing', 'ready for collection')),
    updated_at timestamptz NOT NULL DEFAULT now()
);
-- When a patient should be seen again, as the doctor asked: to come back once, a regular check-up of a long-term condition
-- (every so many months), or a vaccination. The date is always the doctor's, never worked out here. Nothing else refers to
-- this table: dropping it takes the feature out.
CREATE TABLE IF NOT EXISTS recalls (
    id bigserial PRIMARY KEY, appointment_id bigint NOT NULL REFERENCES appointments,
    kind text NOT NULL CHECK (kind IN ('return', 'long-term', 'vaccine')), topic text NOT NULL,
    due date NOT NULL, every_months int CHECK (every_months BETWEEN 1 AND 24), cancelled_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS one_recall_per_topic ON recalls (appointment_id, kind, topic) WHERE cancelled_at IS NULL;
-- Outgoing SMS. Shown on the Messages screen; nothing reaches a phone network without an SMS gateway.
CREATE TABLE IF NOT EXISTS messages (
    id bigserial PRIMARY KEY, patient_id bigint REFERENCES patients, phone text NOT NULL,
    kind text NOT NULL,
    body text NOT NULL, source text NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
-- Outreach kinds (reminder, follow-up, no-show) came later; the list is kept as a named constraint so it can grow.
ALTER TABLE messages DROP CONSTRAINT IF EXISTS messages_kind_check;
ALTER TABLE messages ADD CONSTRAINT messages_kind_check CHECK (kind IN ('confirmation', 'rescheduled', 'cancelled',
    'verification', 'registration', 'reminder', 'follow-up', 'no-show', 'waitlist'));
CREATE TABLE IF NOT EXISTS integrations (
    name text PRIMARY KEY, enabled boolean NOT NULL DEFAULT true, key_hash text NOT NULL,
    last_used_at timestamptz, changed_by text, changed_at timestamptz
);
-- Every change to a slot's availability, for a connected system to follow.
CREATE TABLE IF NOT EXISTS changes (
    seq bigserial PRIMARY KEY, slot_id bigint NOT NULL REFERENCES slots, slot_status text NOT NULL,
    appointment_id bigint REFERENCES appointments, at timestamptz NOT NULL DEFAULT now()
);
-- Replies already given for a client's write, so a retried request is answered the same way and done once.
CREATE TABLE IF NOT EXISTS idempotent_writes (
    key text PRIMARY KEY, action text NOT NULL, status int NOT NULL, body jsonb NOT NULL,
    at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS verification_failures (
    patient_id bigint NOT NULL REFERENCES patients, at timestamptz NOT NULL DEFAULT now()
);
-- Dates of birth that matched nobody, by mobile number (its SHA-256), whether or not anybody has that number.
CREATE TABLE IF NOT EXISTS phone_failures (phone text NOT NULL, at timestamptz NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS phone_failures_recent ON phone_failures(phone, at);
-- Front-office sign-in (views.py): wrong passwords of the last 15 minutes, and the one random key that signs cookies.
CREATE TABLE IF NOT EXISTS sign_in_failures (name text NOT NULL, at timestamptz NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS desk_key (one boolean PRIMARY KEY DEFAULT true CHECK (one), key text NOT NULL);
CREATE TABLE IF NOT EXISTS desk_activity (
    id bigserial PRIMARY KEY, actor text NOT NULL, action text NOT NULL, detail text NOT NULL,
    at timestamptz NOT NULL DEFAULT now()
);
-- What connected systems asked, for the Integrations screen (app.log_api). Kept 14 days.
CREATE TABLE IF NOT EXISTS api_log (
    id bigserial PRIMARY KEY, at timestamptz NOT NULL DEFAULT now(), source text NOT NULL, method text NOT NULL,
    path text NOT NULL, action text NOT NULL, status int NOT NULL, ms int NOT NULL,
    patient_id bigint, appointment_id bigint, error text
);
CREATE INDEX IF NOT EXISTS api_log_recent ON api_log (at DESC);
ALTER TABLE api_log ADD COLUMN IF NOT EXISTS trace text;  -- which caller turn asked, as an opaque id
ALTER TABLE integrations ADD COLUMN IF NOT EXISTS changes_read_at timestamptz;

-- Patient search (GET /patients, the front-office patient screen) matches inside names and phone numbers
-- (ILIKE '%…%', LIKE '%digits'). A B-tree cannot serve a leading wildcard; trigram indexes can.
-- pg_trgm is a trusted extension: the database owner may create it.
CREATE EXTENSION IF NOT EXISTS pg_trgm WITH SCHEMA public;
CREATE INDEX IF NOT EXISTS patients_name_trgm ON patients USING gin (full_name public.gin_trgm_ops);
CREATE INDEX IF NOT EXISTS patients_phone_trgm ON patients USING gin (phone public.gin_trgm_ops);
-- The date-of-birth lockout counts recent failures per patient; bill and report status read orders per visit.
CREATE INDEX IF NOT EXISTS verification_failures_recent ON verification_failures(patient_id, at);
CREATE INDEX IF NOT EXISTS messages_by_patient ON messages(patient_id, created_at);
CREATE INDEX IF NOT EXISTS lab_orders_by_appointment ON lab_orders(appointment_id);

-- Dec 2026: an SMS is "queued" when written here; only the SMS gateway can say "delivered" or "failed"
-- (POST /api/v1/messages/{id}/delivery). This mock has no gateway, so its messages stay queued.
ALTER TABLE messages ADD COLUMN IF NOT EXISTS status text NOT NULL DEFAULT 'queued';
ALTER TABLE messages ADD COLUMN IF NOT EXISTS status_at timestamptz;
-- Handing texts to an SMS company (sms.py). A text more than a day old is never sent.
ALTER TABLE messages ADD COLUMN IF NOT EXISTS tries integer NOT NULL DEFAULT 0;
ALTER TABLE messages ADD COLUMN IF NOT EXISTS next_try timestamptz NOT NULL DEFAULT now();
ALTER TABLE messages ADD COLUMN IF NOT EXISTS handed_over_at timestamptz;
CREATE INDEX IF NOT EXISTS messages_to_send ON messages(id) WHERE status='queued' AND handed_over_at IS NULL;
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'messages'::regclass AND conname = 'messages_status_check') THEN
    ALTER TABLE messages ADD CONSTRAINT messages_status_check CHECK (status IN ('queued', 'delivered', 'failed'));
  END IF;
END $$;

ALTER TABLE idempotent_writes ADD COLUMN IF NOT EXISTS fingerprint text;

-- A connected hospital (source.py): the ids of its own records, and what its timetable says about a time before our
-- visits are counted. All of these stay empty for the demo hospital.
ALTER TABLE departments ADD COLUMN IF NOT EXISTS source_id text UNIQUE;
-- What the department looks after, in the hospital's own everyday words, for "what does Dr Rao treat?". May be empty.
ALTER TABLE departments ADD COLUMN IF NOT EXISTS treats text, ADD COLUMN IF NOT EXISTS treats_hi text;
ALTER TABLE doctors ADD COLUMN IF NOT EXISTS source_id text UNIQUE;
ALTER TABLE doctors ADD COLUMN IF NOT EXISTS active boolean NOT NULL DEFAULT true;
ALTER TABLE patients ADD COLUMN IF NOT EXISTS source_id text UNIQUE;
ALTER TABLE appointments ADD COLUMN IF NOT EXISTS source_id text UNIQUE;
ALTER TABLE appointments ADD COLUMN IF NOT EXISTS written_at timestamptz;
ALTER TABLE lab_orders ADD COLUMN IF NOT EXISTS source_id text UNIQUE;
ALTER TABLE slots ADD COLUMN IF NOT EXISTS source_id text;
ALTER TABLE slots ADD COLUMN IF NOT EXISTS places int NOT NULL DEFAULT 1;
ALTER TABLE slots ADD COLUMN IF NOT EXISTS timetable text NOT NULL DEFAULT 'open' CHECK (timetable IN ('open', 'booked', 'blocked'));
ALTER TABLE slots ADD COLUMN IF NOT EXISTS written_at timestamptz;
CREATE TABLE IF NOT EXISTS source_state (
    one boolean PRIMARY KEY DEFAULT true CHECK (one), refreshed_at timestamptz, problem text
);
-- Noted before a booking is sent to the hospital's database, so one whose answer was lost can be found again. Written in
-- a transaction of its own while the booking holds the slot and the patient, so it must not refer to those rows.
CREATE TABLE IF NOT EXISTS source_writes (
    key text PRIMARY KEY, slot_id bigint NOT NULL, patient_id bigint NOT NULL,
    visit_type text NOT NULL, at timestamptz NOT NULL DEFAULT now()
);
