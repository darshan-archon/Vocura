"""A signed-in visitor's own hospital record, and news about their visits on their own device.

A Google account says who is signed in, never which patient that is: an address in a hospital record may be old, shared
or mistyped. So the account is matched to a record once, with what the receptionist asks a caller for (mobile number and
date of birth) and then a code sent to the mobile number on that record. The local demo has no SMS, and skips the code
under exactly the rule the receptionist follows (permission.synthetic_hospital); a match made that way stops counting
as soon as that rule no longer holds.

Somebody without a Google account signs in with those same two details (POST /api/account/phone). They get a random
session of their own, which counts exactly as a Google one does from there on, and the same code is asked for.

The account panel reads visits from the hospital. Reception can reuse the verified match for a short time on a web
call (recognition.py), while still requiring fresh permission and confirmation for changes.
"""
import asyncio
import hashlib
import hmac
import logging
import os
import secrets
from datetime import date, datetime, timedelta
from typing import Literal
from uuid import uuid4
from zoneinfo import ZoneInfo

import psycopg
from fastapi import Depends, HTTPException, Request, Response
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

import hospital_link
import leader
import limits
import permission
import v4

SOURCE = "account"      # why the hospital was asked, in its own log
NO_ANSWER = (hospital_link.Unreachable, hospital_link.Disabled)
VISIT = ("id", "reference", "status", "visit_type", "token", "starts", "doctor", "doctor_hi", "room", "department_code",
         "department", "department_hi", "location", "location_hi", "preparation", "preparation_hi")
CARD = ("name", "mrn", "age", "sex", "language", "phone", "registered_via")


class Match(BaseModel):
    phone: str = Field(min_length=10, max_length=20, repr=False)
    date_of_birth: date = Field(repr=False)
    language: Literal["en", "hi"] = "en"


PHONE_DAYS = 30         # how long a phone sign-in, and the notices it asked for, may last


class Code(BaseModel):
    code: str = Field(pattern=r"^[0-9]{6}$", repr=False)


class AccountDevice(v4.Device):
    language: Literal["en", "hi"] = "en"


class Endpoint(BaseModel):
    endpoint: str = Field(max_length=2048, repr=False)


def code_hash(subject, patient, code):
    return hmac.digest(os.environ["SERVICE_TOKEN"].encode(), f"account:{subject}:{patient}:{code}".encode(), "sha256").hex()


def unavailable():
    return HTTPException(503, "The hospital's records are not answering")


def number_of(patient):
    """The hospital's own number for the patient. Kept beside the id, so a record system that was set up again, and gives
    the same id to somebody else, can never show one person's visits to another."""
    found = hospital_link.read("/patients/names", SOURCE, ids=str(int(patient)))
    return found[0]["mrn"] if found else None


def keep(db, subject, patient, mrn, checked):
    db.execute("DELETE FROM account_checks WHERE subject=%s", (subject,))
    # Another patient's devices must not go on hearing about this one: the match is made anew.
    db.execute("DELETE FROM account_patients WHERE subject=%s", (subject,))
    db.execute("INSERT INTO account_patients(subject,his_patient,mrn,checked) VALUES (%s,%s,%s,%s)",
               (subject, patient, mrn, checked))


def matched(db, subject):
    """(patient, hospital number) this account was matched to, if the way it was checked still counts."""
    row = db.execute("SELECT his_patient,mrn,checked FROM account_patients WHERE subject=%s", (subject,)).fetchone()
    return row[:2] if row and (row[2] == "code" or permission.demo_enabled()) else None


def now():
    return datetime.now(ZoneInfo("Asia/Kolkata")).replace(tzinfo=None)


def shown(entry):
    visit = {key: entry["appointment"].get(key) for key in VISIT}
    bill = entry.get("bill")
    visit["bill"] = {"amount": bill["amount"], "status": bill["status"]} if bill else None
    visit["reports"] = [{"test": lab["test"], "status": lab["status"]} for lab in entry.get("lab") or []]
    return visit


def phone_visitor(token):
    """Whoever holds a session made by signing in with a mobile number (v4.visitor hands these over)."""
    with psycopg.connect() as db:
        row = db.execute("SELECT subject::text FROM account_sessions WHERE digest=%s AND expires_at>now()",
                         (hashlib.sha256(token.encode()).hexdigest(),)).fetchone()
    if not row:
        raise HTTPException(401)
    return {"subject": row[0], "email": None, "name": None, "picture": None, "phone": True}


def look_up(subject, data):
    """Find the one patient with this number and date of birth. The demo keeps the match at once; otherwise a code goes
    to the number on the record, and the answer is the same whether or not anybody matched."""
    demo = permission.synthetic_hospital()
    try:
        found = hospital_link.send("POST", "/patients/identify", origin=SOURCE, json={
            "phone": data.phone, "date_of_birth": data.date_of_birth.isoformat()})["patients"]
        patient = found[0]["id"] if len(found) == 1 else None       # twins on one number: reception tells them apart
        mrn = number_of(patient) if patient else None
    except hospital_link.Refused as refused:
        if refused.error == "locked":
            raise HTTPException(429, "Too many tries", headers={"Retry-After": "900"}) from None
        raise HTTPException(422, "Check the mobile number") from None
    except NO_ANSWER:
        raise unavailable() from None
    if demo:
        if not mrn:
            return {"state": "no_match"}
        with psycopg.connect() as db:
            keep(db, subject, patient, mrn, "demo")
        return {"state": "linked"}
    code = f"{secrets.randbelow(10 ** 6):06d}"
    if mrn:
        name = os.environ.get("HOSPITAL_NAME_HI" if data.language == "hi" else "HOSPITAL_NAME") or ""
        body = (f"{name}: अपने ऑनलाइन खाते में रिकॉर्ड जोड़ने का कोड {code} है। यह कोड किसी को न बताएँ।" if data.language == "hi"
                else f"{name}: your code to add your record to your online account is {code}. Do not share it with anyone.")
        try:
            hospital_link.send("POST", "/messages", origin=SOURCE,
                               json={"patient_id": patient, "kind": "verification", "body": body.strip(": ")})
        except hospital_link.Refused:
            patient = mrn = None            # too many codes today: said the same way as no match
        except NO_ANSWER:
            raise unavailable() from None
    with psycopg.connect() as db:
        db.execute("DELETE FROM account_checks WHERE until<now()")
        db.execute("""INSERT INTO account_checks(subject,his_patient,mrn,digest,until) VALUES (%s,%s,%s,%s,now()+interval '10 minutes')
            ON CONFLICT (subject) DO UPDATE SET his_patient=excluded.his_patient,mrn=excluded.mrn,digest=excluded.digest,
            until=excluded.until,failures=0""", (subject, patient, mrn, code_hash(subject, patient, code) if mrn else None))
    # The same answer whether or not anybody matched: this must not tell a stranger who is a patient here.
    return {"state": "code"}

def mount(app):
    @app.post("/api/account/phone")
    def by_phone(data: Match, request: Request, response: Response):
        response.headers["Cache-Control"] = "no-store"
        if not hospital_link.connected():
            raise HTTPException(503, "No hospital records are connected")
        address = limits.client_address(request)
        with psycopg.connect() as db:
            # The hospital counts wrong tries per number as well; this stops one address from trying many numbers.
            allowed = not address or limits.hit(db, limits.digest("account-phone", address),
                                                30 if limits.private(address) else 10, 900)
        if not allowed:
            raise HTTPException(429, "Too many tries", headers={"Retry-After": "900"})
        subject, token = str(uuid4()), "phone-" + secrets.token_urlsafe(32)
        answer = look_up(subject, data)
        if answer["state"] == "no_match":
            return answer
        with psycopg.connect() as db:
            db.execute("""INSERT INTO account_sessions(digest,subject,expires_at) VALUES (%s,%s,now()+%s)""",
                       (hashlib.sha256(token.encode()).hexdigest(), subject,
                        timedelta(days=PHONE_DAYS) if answer["state"] == "linked" else timedelta(minutes=15)))
        return {**answer, "token": token}

    @app.delete("/api/account/session")
    def sign_out(user=Depends(v4.visitor)):
        """Leaving a phone sign-in ends all of it. A Google session is ended with Google, and its match stays."""
        with psycopg.connect() as db:
            db.execute("DELETE FROM call_accounts WHERE subject=%s", (user["subject"],))
            if user.get("phone"):
                for table in ("account_sessions", "account_checks", "account_patients"):
                    db.execute(f"DELETE FROM {table} WHERE subject=%s", (user["subject"],))
        return {"ok": True}

    @app.get("/api/account/record")
    def record(response: Response, user=Depends(v4.visitor)):
        response.headers["Cache-Control"] = "no-store"
        if not hospital_link.connected():
            return {"available": False, "linked": False}
        with psycopg.connect() as db:
            found = matched(db, user["subject"])
        if not found:
            return {"available": True, "linked": False, "demo": permission.demo_enabled()}
        patient, mrn = found
        try:
            card = hospital_link.read(f"/patients/{patient}", SOURCE)
            ahead = hospital_link.read(f"/patients/{patient}/appointments", SOURCE)
        except hospital_link.Refused:
            card = None
        except NO_ANSWER:
            raise unavailable() from None
        if not card or card.get("mrn") != mrn:
            with psycopg.connect() as db:
                db.execute("DELETE FROM account_patients WHERE subject=%s AND his_patient=%s", (user["subject"], patient))
            return {"available": True, "linked": False, "demo": permission.demo_enabled()}
        upcoming = {visit["id"] for visit in ahead}
        past = [shown(entry) for entry in card["appointments"] if entry["appointment"]["id"] not in upcoming]
        return {"available": True, "linked": True, "patient": {key: card.get(key) for key in CARD},
                "upcoming": [shown({"appointment": visit}) for visit in ahead], "past": past, "push": v4.push_key()}

    @app.post("/api/account/record")
    def match(data: Match, request: Request, user=Depends(v4.visitor)):
        if not hospital_link.connected():
            raise HTTPException(503, "No hospital records are connected")
        subject = user["subject"]
        with psycopg.connect() as db:
            address = limits.client_address(request)
            allowed = limits.hit(db, limits.digest("account", subject), 6, 900)
            if address:
                allowed = limits.hit(db, limits.digest("account-address", address), 30, 900) and allowed
        if not allowed:
            raise HTTPException(429, "Too many tries", headers={"Retry-After": "900"})
        return look_up(subject, data)

    @app.post("/api/account/record/code")
    def confirm(data: Code, user=Depends(v4.visitor)):
        subject = user["subject"]
        with psycopg.connect() as db:
            row = db.execute("""SELECT his_patient,mrn,digest FROM account_checks WHERE subject=%s AND until>now()
                AND failures<5 FOR UPDATE""", (subject,)).fetchone()
            if not row:
                return {"state": "expired"}
            patient, mrn, digest = row
            if not hmac.compare_digest(digest or "", code_hash(subject, patient, data.code)):
                db.execute("UPDATE account_checks SET failures=failures+1 WHERE subject=%s", (subject,))
                return {"state": "wrong"}
            keep(db, subject, patient, mrn, "code")
            db.execute("UPDATE account_sessions SET expires_at=now()+%s WHERE subject=%s", (timedelta(days=PHONE_DAYS), subject))
        return {"state": "linked"}

    @app.delete("/api/account/record")
    def forget(user=Depends(v4.visitor)):
        with psycopg.connect() as db:
            db.execute("DELETE FROM account_checks WHERE subject=%s", (user["subject"],))
            db.execute("DELETE FROM account_patients WHERE subject=%s", (user["subject"],))
        return {"ok": True}

    @app.post("/api/account/device")
    def device_state(device: Endpoint, user=Depends(v4.visitor)):
        with psycopg.connect() as db:
            return {"on": bool(db.execute("SELECT 1 FROM account_devices WHERE endpoint=%s AND subject=%s",
                                          (device.endpoint, user["subject"])).fetchone())}

    @app.put("/api/account/device")
    def device_on(device: AccountDevice, user=Depends(v4.visitor)):
        if not v4.push_key():
            raise HTTPException(503)
        v4.check_device(device)
        with psycopg.connect() as db:
            if not matched(db, user["subject"]):
                raise HTTPException(409, "Add a hospital record first")
            db.execute("""INSERT INTO account_devices(endpoint,subject,subscription,language) VALUES (%s,%s,%s,%s)
                ON CONFLICT (endpoint) DO UPDATE SET subject=excluded.subject,subscription=excluded.subscription,
                language=excluded.language,seen=NULL,cursor=NULL,tries=0,checked_at='-infinity'""",
                (device.endpoint, user["subject"], Jsonb(device.model_dump(include={"endpoint", "keys"})), device.language))
        return {"ok": True}

    @app.delete("/api/account/device")
    def device_off(device: Endpoint, user=Depends(v4.visitor)):
        with psycopg.connect() as db:
            db.execute("DELETE FROM account_devices WHERE endpoint=%s AND subject=%s", (device.endpoint, user["subject"]))
        return {"ok": True}


def news(seen, visits, at):
    """(what to tell the patient, what they have now been told) from their coming visits. A visit that simply took place
    is no news. The first look at a device only takes note."""
    starts = {str(visit["id"]): visit["starts"] for visit in visits}
    soon = [key for key, start in starts.items() if at < datetime.fromisoformat(start) <= at + timedelta(hours=24)]
    if seen is None:
        return None, {"visits": starts, "reminded": soon}
    before = {key: start for key, start in seen["visits"].items() if datetime.fromisoformat(start) > at}
    after = {key: start for key, start in starts.items() if key not in seen["visits"] or datetime.fromisoformat(start) > at}
    # A visit moved to tomorrow has just been told, so it is not also reminded about a minute later.
    reminded = [key for key in seen["reminded"] if seen["visits"].get(key) == starts.get(key)]
    kind = "visit-changed" if before != after else "visit-soon" if set(soon) - set(reminded) else None
    return kind, {"visits": starts, "reminded": sorted(set(reminded) | set(soon))}


def tell_next():
    """Look at one device whose patient may have news. True when there was one to look at."""
    if not v4.push_key() or not hospital_link.connected():
        return False
    with psycopg.connect(connect_timeout=3) as db:
        cursor = db.execute("SELECT max(cursor) FROM hospital_link").fetchone()[0]
        # Asked again when the hospital's book has changed (at most once a minute), and every ten minutes for reminders.
        row = db.execute("""UPDATE account_devices d SET checked_at=now() FROM account_patients p WHERE p.subject=d.subject
            AND d.endpoint=(SELECT endpoint FROM account_devices WHERE checked_at<now()-interval '1 minute'
                AND (cursor IS DISTINCT FROM %s OR checked_at<now()-interval '10 minutes')
                ORDER BY checked_at LIMIT 1 FOR UPDATE SKIP LOCKED)
            RETURNING d.endpoint,d.subscription,d.language,d.seen,d.tries,p.subject,p.his_patient,p.mrn""", (cursor,)).fetchone()
        if not row:
            return False
        endpoint, subscription, language, seen, tries, subject, patient, mrn = row
        still = matched(db, subject)
    if not still:
        return True
    try:
        if number_of(patient) != mrn:
            return True
        visits = hospital_link.read(f"/patients/{patient}/appointments", "messages")
    except (hospital_link.Refused, *NO_ANSWER):
        return True                             # asked again in a minute
    kind, told = news(seen, visits, now())
    code = v4.deliver(subscription, kind + ":" + language, 6 * 3600) if kind else 201
    with psycopg.connect(connect_timeout=3) as db:
        if code in (404, 410):
            db.execute("DELETE FROM account_devices WHERE endpoint=%s", (endpoint,))
        elif 200 <= code < 300 or tries >= 2:
            db.execute("UPDATE account_devices SET seen=%s,cursor=%s,tries=0 WHERE endpoint=%s AND subject=%s",
                       (Jsonb(told), cursor, endpoint, subject))
        else:
            logging.warning("Visit notice failed with status %d", code)
            db.execute("UPDATE account_devices SET tries=tries+1 WHERE endpoint=%s", (endpoint,))
    return True


async def worker():
    while True:
        try:
            busy = await asyncio.to_thread(tell_next)
            leader.passed(worker)
        except (psycopg.Error, ValueError, KeyError, OSError):
            logging.warning("Visit notices unavailable")
            busy = False
        await asyncio.sleep(.2 if busy else 5)


worker.every = 10
