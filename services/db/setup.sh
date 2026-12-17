#!/bin/sh
# Runs once at every `docker compose up`, as the database superuser, before the API and the hospital start.
# Gives each service its own login that owns only its own database, so neither can read or change the other's
# records, and neither has superuser rights. Safe to run again: it only creates what is missing and moves
# ownership of what an older version created as the superuser.
set -eu
: "${VOCURA_DB_PASSWORD:?Run Configure.ps1}" "${HOSPITAL_DB_PASSWORD:?Run Configure.ps1}"
HOSPITAL_DB="${HOSPITAL_DB:-hospital}"

psql -X -q -v ON_ERROR_STOP=1 -d postgres -v vpw="$VOCURA_DB_PASSWORD" -v hpw="$HOSPITAL_DB_PASSWORD" \
     -v hdb="$HOSPITAL_DB" <<'SQL'
SELECT 'CREATE ROLE vocura_app' WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vocura_app') \gexec
SELECT 'CREATE ROLE hospital_app' WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hospital_app') \gexec
ALTER ROLE vocura_app WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'vpw';
ALTER ROLE hospital_app WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'hpw';
SELECT format('CREATE DATABASE %I OWNER hospital_app', :'hdb')
 WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = :'hdb') \gexec
ALTER DATABASE vocura OWNER TO vocura_app;
SELECT format('ALTER DATABASE %I OWNER TO hospital_app', :'hdb') \gexec
REVOKE ALL ON DATABASE vocura FROM PUBLIC;
SELECT format('REVOKE ALL ON DATABASE %I FROM PUBLIC', :'hdb') \gexec
SQL

psql -X -q -v ON_ERROR_STOP=1 -d vocura -v role=vocura_app -f /setup/own.sql
psql -X -q -v ON_ERROR_STOP=1 -d "$HOSPITAL_DB" -v role=hospital_app -f /setup/own.sql
echo "Database logins ready."
