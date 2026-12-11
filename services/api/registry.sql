CREATE TABLE IF NOT EXISTS registry_profiles (
    patient_no bigint PRIMARY KEY REFERENCES demo_patients,
    full_name text NOT NULL, name_key text NOT NULL, birth_date date NOT NULL, email text NOT NULL,
    source text NOT NULL, recorded_by text NOT NULL, recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS registry_names ON registry_profiles(name_key);
CREATE INDEX IF NOT EXISTS registry_birth_dates ON registry_profiles(birth_date);
CREATE INDEX IF NOT EXISTS registry_emails ON registry_profiles(email);
CREATE TABLE IF NOT EXISTS registry_requests (
    id uuid PRIMARY KEY, secret_hash text NOT NULL,
    mode text NOT NULL CHECK(mode IN ('lookup','register')), full_name text NOT NULL, name_key text NOT NULL,
    birth_date date NOT NULL, email text NOT NULL, supplied_number bigint,
    state text NOT NULL CHECK(state IN ('code','review','unknown','verified','closed')),
    patient_no bigint REFERENCES demo_patients, approved_distinct bigint[] NOT NULL DEFAULT '{}',
    code_hash text, code_until timestamptz, failures integer NOT NULL DEFAULT 0,
    created_at timestamptz NOT NULL DEFAULT now(), expires_at timestamptz NOT NULL DEFAULT now()+interval '1 day',
    reviewed_by text, review_note text, reviewed_at timestamptz,
    call_id uuid UNIQUE REFERENCES calls
);
CREATE INDEX IF NOT EXISTS registry_request_time ON registry_requests(created_at);
CREATE TABLE IF NOT EXISTS registry_demo_mail (
    request_id uuid PRIMARY KEY REFERENCES registry_requests, recipient text NOT NULL,
    code text NOT NULL, sent_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE calls ADD COLUMN IF NOT EXISTS registry_mode text CHECK(registry_mode IN ('lookup','register'));
ALTER TABLE calls ADD COLUMN IF NOT EXISTS registry_patient bigint REFERENCES demo_patients;

ALTER TABLE registry_demo_mail ADD COLUMN IF NOT EXISTS channel text NOT NULL DEFAULT 'demo' CHECK(channel IN ('demo','email'));
ALTER TABLE registry_demo_mail ADD COLUMN IF NOT EXISTS retry_after timestamptz NOT NULL DEFAULT now();
