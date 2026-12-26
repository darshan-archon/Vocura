"""Provision one operator per login. Run inside the API container."""
import argparse
import getpass
import hashlib
import hmac
import os
import secrets

import psycopg


def password_hash(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1)


def create(db, username, role, password):
    if not username.strip() or len(password) < 12:
        raise ValueError("Supply a username and a password of at least 12 characters")
    salt = secrets.token_bytes(16)
    return db.execute("""INSERT INTO staff_accounts(username,role,salt,password_hash)
        VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING username""",
        (username.strip(), role, salt, password_hash(password, salt))).fetchone()


def bootstrap(db):
    # SERVICE_TOKEN lets its holder act as the voice worker and keys every code digest: no guessable one outside development.
    if os.environ.get("VOCURA_ENV", "development") != "development" and len(os.environ.get("SERVICE_TOKEN", "")) < 16:
        raise RuntimeError("SERVICE_TOKEN must be at least 16 characters")
    # Two named desk logins from the environment. There is one desk role, so both get the same rights.
    if os.environ["RECEPTION_LOGIN"].strip() == os.environ["SUPERVISOR_LOGIN"].strip():
        raise RuntimeError("Use two distinct named desk logins")
    for prefix in ("RECEPTION", "SUPERVISOR"):
        create(db, os.environ[prefix+"_LOGIN"], "receptionist", os.environ[prefix+"_PASSWORD"])


LOCK_AFTER = 5  # wrong passwords for one account name within LOCK_WINDOW, then it is locked for the rest of it
LOCK_ALL_AFTER = 50     # and this many from everywhere together, for guesses spread over many addresses
LOCK_WINDOW = "15 minutes"
LOCKED = "locked"


def authenticate(username, password, address=""):
    """The account, None for a wrong name or password, or LOCKED after too many wrong passwords.

    Counted per account name, known or not, so a locked answer says nothing about which names exist, and per address, so
    that somebody elsewhere who knows a name cannot keep its owner out. A correct password clears that address's count. While locked, even the right password is refused until the window has passed."""
    with psycopg.connect() as db:
        # Parallel guesses must queue here, or they all read the count before any of them adds to it.
        db.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (username,))
        address = address or ""
        failures, everywhere = db.execute("""SELECT count(*) FILTER (WHERE address=%s), count(*) FROM sign_in_failures
            WHERE username=%s AND at > now() - %s::interval""", (address, username, LOCK_WINDOW)).fetchone()
        if failures >= LOCK_AFTER or everywhere >= LOCK_ALL_AFTER:
            return LOCKED
        row = db.execute("SELECT role,salt,password_hash FROM staff_accounts WHERE username=%s AND active",
                         (username,)).fetchone()
        actual = password_hash(password, row[1] if row else bytes(16))
        if row and hmac.compare_digest(actual, row[2]):
            if failures:
                db.execute("DELETE FROM sign_in_failures WHERE username=%s AND address=%s", (username, address))
            return {"username": username, "role": row[0]}
        db.execute("DELETE FROM sign_in_failures WHERE at < now() - interval '1 day'")
        db.execute("INSERT INTO sign_in_failures(username,address) VALUES (%s,%s)", (username[:120], address))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("username")
    parser.add_argument("action", choices=["create", "disable"])
    parser.add_argument("--role", choices=["receptionist","supervisor"], default="receptionist",
                        help="For creation only. A supervisor can pause external public wording.")
    args = parser.parse_args()
    with psycopg.connect() as db:
        if args.action == "disable":
            result = db.execute("UPDATE staff_accounts SET active=false,on_duty=false WHERE username=%s RETURNING username",
                                (args.username,)).fetchone()
        else:
            result = create(db, args.username, args.role, getpass.getpass("New staff password: "))
        if not result:
            raise SystemExit("No account changed. Check the username.")
