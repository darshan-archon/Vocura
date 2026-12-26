# Simple logins for testing on this PC only. Run inside the API container of a lab (engines.sh does it).
# The app's own rule of 12 characters stays; these rows are written directly, and only in a development lab.
import os, secrets
import psycopg
from accounts import password_hash

NAMES, PASSWORD = ("admin1", "admin2", "staff1", "staff2", "staff3"), "vocura123"
if os.environ.get("VOCURA_ENV") != "development":
    raise SystemExit("Not a development lab: no simple logins.")
with psycopg.connect() as db:
    for name in NAMES:
        salt = secrets.token_bytes(16)
        db.execute("""INSERT INTO staff_accounts(username,role,salt,password_hash) VALUES (%s,'receptionist',%s,%s)
            ON CONFLICT (username) DO UPDATE SET salt=excluded.salt, password_hash=excluded.password_hash, active=true""",
                   (name, salt, password_hash(PASSWORD, salt)))
        db.execute("DELETE FROM sign_in_failures WHERE username=%s", (name,))
print(f"  Staff logins: {', '.join(NAMES)}   password for all: {PASSWORD}")
