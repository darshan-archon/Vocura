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
    if os.environ["RECEPTION_LOGIN"].strip() == os.environ["SUPERVISOR_LOGIN"].strip():
        raise RuntimeError("Use distinct named logins for the two roles")
    for prefix, role in (("RECEPTION", "receptionist"), ("SUPERVISOR", "supervisor")):
        create(db, os.environ[prefix+"_LOGIN"], role, os.environ[prefix+"_PASSWORD"])


def authenticate(username, password):
    with psycopg.connect() as db:
        row = db.execute("SELECT role,salt,password_hash FROM staff_accounts WHERE username=%s AND active",
                         (username,)).fetchone()
    actual = password_hash(password, row[1] if row else bytes(16))
    if row and hmac.compare_digest(actual, row[2]):
        return {"username": username, "role": row[0]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("username")
    parser.add_argument("action", choices=["receptionist", "supervisor", "triage_nurse", "disable"])
    args = parser.parse_args()
    with psycopg.connect() as db:
        if args.action == "disable":
            result = db.execute("UPDATE staff_accounts SET active=false,on_duty=false WHERE username=%s RETURNING username",
                                (args.username,)).fetchone()
        else:
            result = create(db, args.username, args.action, getpass.getpass("New staff password: "))
        if not result:
            raise SystemExit("No account changed. Check the username.")
