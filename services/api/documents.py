"""M9, simulated only: releasing a document to a patient or an approved proxy through a one-use link.

Off unless V2S_DOCUMENTS=simulated. Off means the routes do not exist. Wiring and choices: docs/v2s/M9-WIRING.md.

  requested -> verified -> approved -> issued -> redeemed or expired
  also: denied, revoked, delivery_failed (the mail service refused the message; it can be sent again)

Every command runs through `attempt`: role, idempotency key, one lock per document, then the move and its audit row in one
transaction. A refusal is committed to the audit too. Hospital and mail calls happen between two such steps, never
while the lock is held, and the second step checks everything again.

`state` says what staff and the recipient did. `delivery` says only what the mail service told us: "accepted" is not
"received". The token exists in the message alone. The database has its hash. Nothing here may be imported by the
conversation, model or voice code.
"""
import argparse
import hashlib
import hmac
import logging
import os
import secrets
from collections import deque
from datetime import date
from typing import Literal
from uuid import UUID, uuid4

import psycopg
from fastapi import Depends, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from psycopg.rows import dict_row
from pydantic import Base64Bytes, BaseModel, Field

import document_store
import hospital_link
import limits
from document_store import Refuse

LINK_MINUTES = 15
MAX_ATTEMPTS = 3  # wrong recipient details per link, and per request when staff verify
ADDRESS_PER_MINUTE = 10  # redemption tries from one network address
SHARED_PER_MINUTE = 60  # and from all callers whose address is not known, together
MAX_SENDS = 3
AUDIT_DAYS = 365

ROLES = ("upload", "review", "release", "revoke")
ROLE_FOR = {"upload": "upload", "consent": "review", "approve": "review", "deny": "review", "request": "release",
            "verify": "release", "issue": "release", "resend": "release", "revoke": "revoke", "withdraw": "revoke"}

MOVES = {
    "requested": {"verify": "verified", "deny": "denied", "revoke": "revoked"},
    "verified": {"approve": "approved", "deny": "denied", "revoke": "revoked"},
    "approved": {"issue": "issued", "revoke": "revoked"},
    "issued": {"resend": "issued", "redeem": "redeemed", "expire": "expired", "fail": "delivery_failed", "revoke": "revoked"},
    "delivery_failed": {"resend": "issued", "revoke": "revoked"},
}

REASONS = {  # code -> (HTTP status, what staff read)
    "role": (403, "Your account does not have the document role for this."),
    "unknown": (404, "Not found."),
    "not_allowed": (409, "This is not possible in the current state."),
    "key_reused": (409, "This idempotency key was used for something else."),
    "same_person": (403, "Someone who did not upload, request or verify this, or record its consent, must approve it."),
    "wrong_patient": (403, "This document belongs to another patient."),
    "consent": (403, "An active document consent for this patient and person is required."),
    "identity": (403, "The identity details do not match."),
    "too_many_tries": (409, "The details were wrong too often. Deny this request and start a new one."),
    "too_many_sends": (409, "This link was sent too often. Start a new request."),
    "hospital_unavailable": (503, "The hospital system could not check this. Nothing was changed."),
    "size": (422, "The file is empty or too large."),
    "type": (422, "Only PDF and plain text files are accepted."),
    "not_synthetic": (422, "Only synthetic test documents are accepted."),
    "infected": (422, "The scan rejected this file."),
    "scan_unavailable": (503, "The file could not be scanned, so it was not accepted."),
    "file_damaged": (503, "The stored file could not be read safely."),
    "collected": (409, "This document was already collected. Ask the hospital for a new link."),
}
TELL_RECIPIENT = {"hospital_unavailable", "file_damaged", "collected"}  # every other refusal reads the same from outside


class Unavailable(Exception):
    """The mail service said no: this message was certainly not sent. Any other error means we do not know."""


class FakeInbox:
    """Stands in for mail, in this process's memory only. Nothing leaves the machine and no route shows it."""

    def __init__(self):
        self.messages = deque(maxlen=100)

    def send(self, recipient, token):
        self.messages.append((recipient, token))


store = document_store.SyntheticStore()
scanner = document_store.FakeScanner()
inbox = FakeInbox()


def enabled():
    setting = os.environ.get("V2S_DOCUMENTS") or "off"
    if setting not in ("off", "simulated"):
        raise RuntimeError("V2S_DOCUMENTS must be off or simulated. Real document delivery does not exist.")
    if setting == "simulated" and os.environ.get("VOCURA_ENV") != "development":
        raise RuntimeError("V2S_DOCUMENTS=simulated needs VOCURA_ENV=development, set explicitly.")
    return setting == "simulated"


def keyed(*parts):
    """A digest for values that could be guessed (a birth date, an identity number)."""
    return hmac.digest(os.environ["SERVICE_TOKEN"].encode(), "\x1f".join(("document", *parts)).encode(), "sha256").hex()


def token_digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


# ------------------------------------------------------------------ one command

def lock(db, name):
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (name,))


def log(db, command, actor, outcome, request=None, document=None, version=None, before=None, after=None, consent=None):
    """The audit row: ids and fixed codes only. `actor` is a staff login, "recipient", "system" or "console"."""
    db.execute("""INSERT INTO document_events(command,actor,outcome,request_id,document_id,version,from_state,to_state,
        consent_id) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
               (command, actor, outcome, request, document, version, before, after, consent))


def move(db, row, command, actor, outcome="ok", **columns):
    """The only place a request changes state."""
    after = MOVES.get(row["state"], {}).get(command)
    if not after:
        raise Refuse("not_allowed")
    columns = {"state": after, **columns}
    db.execute(f"UPDATE document_requests SET {','.join(name + '=%s' for name in columns)}, updated_at=now() WHERE id=%s",
               (*columns.values(), row["id"]))
    log(db, command, actor, outcome, row["id"], row["document_id"], row["version"], row["state"], after)
    return row["id"]


def load(db, request):
    return db.execute("""SELECT r.*, d.patient, d.kind, d.media_type, d.file_id, d.current, d.uploaded_by,
            r.token_expires<=clock_timestamp() AS overdue, c.proxy_digest, c.recorded_by AS consent_by
        FROM document_requests r JOIN documents d ON d.id=r.document_id AND d.version=r.version
        LEFT JOIN document_consents c ON c.id=r.consent_id WHERE r.id=%s""",
                      (request,)).fetchone()


def settle(db, request):
    """End a request whose time or permission has run out, then return it. Runs before every command, under the lock."""
    row = load(db, request)
    if row["state"] not in MOVES:
        return row
    # FOR SHARE: a withdrawal waits for this command, or this command sees it.
    consent = row["consent_id"] and db.execute("""SELECT withdrawn_at FROM document_consents WHERE id=%s FOR SHARE""",
                                              (row["consent_id"],)).fetchone()
    if not row["current"]:
        move(db, row, "revoke", "system", "replaced")
    elif consent and consent["withdrawn_at"]:
        move(db, row, "revoke", "system", "consent")
    elif row["state"] == "issued" and row["overdue"]:
        move(db, row, "expire", "system")
    else:
        return row
    return load(db, request)


def has_role(db, actor, role):
    """`role` None: any document role."""
    return db.execute("SELECT 1 FROM document_roles WHERE username=%s AND role=coalesce(%s,role) LIMIT 1",
                      (actor, role)).fetchone()


def attempt(command, actor, work, key=None, said="", request=None, document=None, consent=None):
    """Run work(db, request row) as one command. Returns (what it returned, whether this is a repeat).

    A repeat of a finished command does nothing again and returns the same target."""
    refused = None
    with psycopg.connect(row_factory=dict_row) as db:
        try:
            if actor != "recipient" and not has_role(db, actor, ROLE_FOR.get(command)):
                raise Refuse("role")
            if key:
                lock(db, f"document-key:{actor}:{key}")
            if request:
                found = db.execute("SELECT document_id FROM document_requests WHERE id=%s", (request,)).fetchone()
                if not found:
                    raise Refuse("unknown")
                document = found["document_id"]
            if document:
                lock(db, f"document:{document}")
            digest = keyed(command, str(request or document), said)
            if key:
                done = db.execute("SELECT digest,target FROM document_commands WHERE actor=%s AND key=%s",
                                  (actor, key)).fetchone()
                if done and done["digest"] != digest:
                    raise Refuse("key_reused")
                if done:
                    log(db, command, actor, "repeat", request, document, consent=consent)
                    return done["target"], True
            row = settle(db, request) if request else None
            with db.transaction():
                target = work(db, row)
            if key and target:
                db.execute("INSERT INTO document_commands(actor,key,digest,target) VALUES (%s,%s,%s,%s)",
                           (actor, key, digest, target))
        except Refuse as exc:
            refused = exc.reason
            log(db, command, actor, refused, request, document, consent=consent)
    if refused:
        raise Refuse(refused)
    return target, False


def reserve(db, row, reason):
    """Count a try before the details are checked, so parallel guesses cannot exceed the limit."""
    if row["attempts"] >= MAX_ATTEMPTS:
        raise Refuse(reason)
    db.execute("UPDATE document_requests SET attempts=attempts+1 WHERE id=%s", (row["id"],))


def give_back(request, digest=None):
    """The try failed on our side. Nothing to give back once another link (or the first one) has replaced this count."""
    with psycopg.connect() as db:
        db.execute("""UPDATE document_requests SET attempts=greatest(attempts-1,0)
            WHERE id=%s AND token_digest IS NOT DISTINCT FROM %s""", (request, digest))


def view(request):
    with psycopg.connect(row_factory=dict_row) as db:
        row = load(db, request)
    return {name: row[name] for name in ("id", "document_id", "version", "patient", "kind", "recipient", "state",
                                         "delivery", "sends", "token_expires")}


# ------------------------------------------------------------------ outside systems, called without a lock

def is_patient(patient, born):
    """The hospital checks the birth date, and locks the patient after three wrong ones."""
    if not hospital_link.connected():
        raise Refuse("hospital_unavailable")
    try:
        answer = hospital_link.send("POST", f"/patients/{patient}/verify", origin="desk",
                                    json={"date_of_birth": born.isoformat()})
    except hospital_link.Refused as exc:
        if exc.error == "locked":  # earlier wrong dates, perhaps someone else's: this one was not checked
            raise Refuse("hospital_unavailable") from None
        return False
    except (hospital_link.Disabled, hospital_link.Unreachable):
        raise Refuse("hospital_unavailable") from None
    return answer.get("verified") is True


def is_recipient(row, proof):
    """The approved proxy must also be named. The patient must not be claimed to be a proxy, or the other way round."""
    proxy = keyed("proxy", proof.proxy_identity.strip().casefold()) if proof.proxy_identity.strip() else ""
    return hmac.compare_digest(proxy, row["proxy_digest"] or "") and is_patient(row["patient"], proof.date_of_birth)


def deliver(command, request, key, actor):
    token = secrets.token_urlsafe(32)
    digest = token_digest(token)

    def work(db, row):
        if row["sends"] >= MAX_SENDS:
            raise Refuse("too_many_sends")
        if command in MOVES.get(row["state"], {}):
            document_store.scan(scanner, store.get(db, row["file_id"]))
        expires = db.execute("SELECT clock_timestamp()+make_interval(mins=>%s) AS at", (LINK_MINUTES,)).fetchone()["at"]
        return move(db, row, command, actor, token_digest=digest, token_expires=expires, attempts=0,
                    sends=row["sends"] + 1, delivery="unknown")

    _, repeat = attempt(command, actor, work, key, request=request)
    if repeat:
        return view(request)
    with psycopg.connect(row_factory=dict_row) as db:
        row = load(db, request)
    try:
        inbox.send(f"proxy:{row['consent_id']}" if row["consent_id"] else f"patient:{row['patient']}", token)
        result = "accepted"
    except Unavailable:
        result = "failed"
    except Exception as exc:
        logging.warning("Document message outcome unknown (%s)", type(exc).__name__)
        result = "unknown"
    with psycopg.connect(row_factory=dict_row) as db:
        lock(db, f"document:{row['document_id']}")
        row = load(db, request)
        if row["token_digest"] == digest:  # else a later resend owns the delivery state
            log(db, "deliver", "system", result, request, row["document_id"], row["version"])
            db.execute("UPDATE document_requests SET delivery=%s WHERE id=%s", (result, request))
            if result == "failed" and row["state"] == "issued":
                move(db, row, "fail", "system")
    return view(request)


# ------------------------------------------------------------------ requests

class Upload(BaseModel):
    patient: int = Field(gt=0, lt=2**63)
    kind: Literal["report", "bill", "summary"]
    media_type: str = Field(max_length=60)
    content: Base64Bytes = Field(max_length=2 * document_store.MAX_BYTES, repr=False)


class NewConsent(BaseModel):
    patient: int = Field(gt=0, lt=2**63)
    proxy_identity: str = Field(min_length=4, max_length=80, pattern=r"\S", repr=False)


class NewRequest(BaseModel):
    document: UUID
    patient: int = Field(gt=0, lt=2**63)
    recipient: Literal["patient", "proxy"]
    consent: UUID | None = None


class Proof(BaseModel):
    date_of_birth: date = Field(repr=False)  # the patient's
    proxy_identity: str = Field(default="", max_length=80, repr=False)


class Redemption(Proof):
    token: str = Field(min_length=20, max_length=100, repr=False)


def upload(body, key, actor, document=None):
    new = document or uuid4()

    def work(db, _):
        document_store.check(body.content, body.media_type)
        document_store.scan(scanner, body.content)
        last = db.execute("SELECT version,patient,kind FROM documents WHERE id=%s AND current", (new,)).fetchone()
        if document and not last:
            raise Refuse("unknown")
        if last and (last["patient"], last["kind"]) != (body.patient, body.kind):
            raise Refuse("wrong_patient")
        version = last["version"] + 1 if last else 1
        file_id = store.put(db, body.content)
        db.execute("UPDATE documents SET current=false WHERE id=%s AND current", (new,))
        db.execute("""INSERT INTO documents(id,version,patient,kind,media_type,file_id,uploaded_by)
            VALUES (%s,%s,%s,%s,%s,%s,%s)""", (new, version, body.patient, body.kind, body.media_type, file_id, actor))
        log(db, "upload", actor, "ok", None, new, version)
        for row in db.execute("SELECT id FROM document_requests WHERE document_id=%s", (new,)).fetchall():
            settle(db, row["id"])  # links to the old version end now
        return new

    target, _ = attempt("upload", actor, work, key, body.model_dump_json(), document=document)
    with psycopg.connect(row_factory=dict_row) as db:
        return db.execute("SELECT id,version,patient,kind FROM documents WHERE id=%s AND current", (target,)).fetchone()


def redeem(body, key):
    """The recipient has the link and proves who they are. Returns the bytes and their type, once."""
    digest = token_digest(body.token)
    with psycopg.connect(row_factory=dict_row) as db:
        found = db.execute("SELECT id FROM document_requests WHERE token_digest=%s", (digest,)).fetchone()
        if not found:
            log(db, "redeem", "recipient", "unknown")
    if not found:
        raise Refuse("unknown")

    def usable(row):
        if row["state"] != "issued" or row["token_digest"] != digest:
            raise Refuse("not_allowed")

    def begin(db, row):
        usable(row)
        reserve(db, row, "identity")
        claim.update(row)

    def release(db, row):
        usable(row)  # revoked, replaced, expired, sent again or used while the hospital was answering
        content.append(store.get(db, row["file_id"]))
        return move(db, row, "redeem", "recipient")

    claim, content, said = {}, [], body.model_dump_json()
    _, repeat = attempt("redeem", "recipient", begin, key, said, found["id"])
    if repeat:
        raise Refuse("collected")
    try:
        proven = is_recipient(claim, body)
    except Refuse as exc:  # the hospital did not answer: not the recipient's mistake
        give_back(found["id"], digest)
        with psycopg.connect(row_factory=dict_row) as db:
            log(db, "redeem", "recipient", exc.reason, found["id"], claim["document_id"], claim["version"])
        raise
    if not proven:
        with psycopg.connect(row_factory=dict_row) as db:
            lock(db, f"document:{claim['document_id']}")
            log(db, "redeem", "recipient", "identity", found["id"], claim["document_id"], claim["version"])
            row = settle(db, found["id"])
            if row["state"] == "issued" and row["token_digest"] == digest and row["attempts"] >= MAX_ATTEMPTS:
                move(db, row, "revoke", "system", "attempts")
        raise Refuse("identity")
    try:
        _, repeat = attempt("redeem", "recipient", release, key, said, found["id"])
    except Refuse as exc:
        if exc.reason == "file_damaged":
            give_back(found["id"], digest)
        raise
    if repeat:  # the same request twice at once
        raise Refuse("collected")
    return content[0], claim["media_type"]


def mount(app, operator):
    if not enabled():
        return

    @app.exception_handler(Refuse)
    def refused(http, exc):
        status, text = REASONS[exc.reason]
        return JSONResponse({"detail": text, "reason": exc.reason}, status, headers={"Cache-Control": "no-store"})

    def no_store(response: Response):
        response.headers["Cache-Control"] = "no-store"

    quiet = [Depends(no_store)]
    desk = "/api/staff/document-requests"

    @app.post("/api/staff/documents", dependencies=quiet)
    def upload_document(body: Upload, idempotency_key: UUID = Header(), user=Depends(operator)):
        return upload(body, idempotency_key, user["username"])

    @app.post("/api/staff/documents/{document}/versions", dependencies=quiet)
    def replace_document(document: UUID, body: Upload, idempotency_key: UUID = Header(), user=Depends(operator)):
        return upload(body, idempotency_key, user["username"], document)

    @app.post("/api/staff/document-consents", dependencies=quiet)
    def record_document_consent(body: NewConsent, idempotency_key: UUID = Header(), user=Depends(operator)):
        def work(db, _):
            made = db.execute("""INSERT INTO document_consents(id,patient,proxy_digest,recorded_by) VALUES (%s,%s,%s,%s)
                RETURNING id""", (uuid4(), body.patient, keyed("proxy", body.proxy_identity.strip().casefold()),
                                  user["username"])).fetchone()["id"]
            log(db, "consent", user["username"], "ok", consent=made)
            return made
        return {"consent": attempt("consent", user["username"], work, idempotency_key, body.model_dump_json())[0]}

    @app.post("/api/staff/document-consents/{consent}/withdraw", dependencies=quiet)
    def withdraw_document_consent(consent: UUID, idempotency_key: UUID = Header(), user=Depends(operator)):
        def work(db, _):
            if not db.execute("""UPDATE document_consents SET withdrawn_at=now(), withdrawn_by=%s
                    WHERE id=%s AND withdrawn_at IS NULL RETURNING id""", (user["username"], consent)).fetchone():
                raise Refuse("unknown")
            log(db, "withdraw", user["username"], "ok", consent=consent)
            return consent
        attempt("withdraw", user["username"], work, idempotency_key, str(consent), consent=consent)
        return {"withdrawn": True}

    @app.post(desk, dependencies=quiet)
    def request_document(body: NewRequest, idempotency_key: UUID = Header(), user=Depends(operator)):
        def work(db, _):
            document = db.execute("SELECT version,patient FROM documents WHERE id=%s AND current",
                                  (body.document,)).fetchone()
            if not document:
                raise Refuse("unknown")
            if document["patient"] != body.patient:
                raise Refuse("wrong_patient")
            if (body.recipient == "proxy") != (body.consent is not None) or (body.consent and not db.execute(
                    "SELECT 1 FROM document_consents WHERE id=%s AND patient=%s AND withdrawn_at IS NULL",
                    (body.consent, body.patient)).fetchone()):
                raise Refuse("consent")
            made = uuid4()
            db.execute("""INSERT INTO document_requests(id,document_id,version,recipient,consent_id,state,requested_by)
                VALUES (%s,%s,%s,%s,%s,'requested',%s)""",
                       (made, body.document, document["version"], body.recipient, body.consent, user["username"]))
            log(db, "request", user["username"], "ok", made, body.document, document["version"], None, "requested")
            return made
        return view(attempt("request", user["username"], work, idempotency_key, body.model_dump_json(),
                            document=body.document)[0])

    @app.get(desk + "/{request}", dependencies=quiet)
    def delivery_status(request: UUID, user=Depends(operator)):
        def work(db, row):
            log(db, "status", user["username"], "ok", request, row["document_id"], row["version"])
        attempt("status", user["username"], work, request=request)
        return view(request)

    @app.post(desk + "/{request}/verify", dependencies=quiet)
    def verify_recipient(request: UUID, body: Proof, idempotency_key: UUID = Header(), user=Depends(operator)):
        actor, said, claim = user["username"], body.model_dump_json(), {}

        def before(db, row):  # role and state first: only then may anyone make the hospital check a birth date
            if "verify" not in MOVES.get(row["state"], {}):
                raise Refuse("not_allowed")
            reserve(db, row, "too_many_tries")
            claim.update(row)

        if not attempt("verify", actor, before, idempotency_key, said, request)[1]:
            problem = None
            try:
                if not is_recipient(claim, body):
                    problem = "identity"
            except Refuse as exc:
                problem = exc.reason
                give_back(request)

            def after(db, row):
                if problem:
                    raise Refuse(problem)
                return move(db, row, "verify", actor, verified_by=actor)
            attempt("verify", actor, after, idempotency_key, said, request)
        return view(request)

    @app.post(desk + "/{request}/approve", dependencies=quiet)
    def approve_release(request: UUID, idempotency_key: UUID = Header(), user=Depends(operator)):
        def work(db, row):
            if user["username"] in (row["uploaded_by"], row["requested_by"], row["verified_by"], row["consent_by"]):
                raise Refuse("same_person")
            return move(db, row, "approve", user["username"], approved_by=user["username"])
        attempt("approve", user["username"], work, idempotency_key, request=request)
        return view(request)

    def simple(command):
        def route(request: UUID, idempotency_key: UUID = Header(), user=Depends(operator)):
            attempt(command, user["username"], lambda db, row: move(db, row, command, user["username"]),
                    idempotency_key, request=request)
            return view(request)
        return route

    def sending(command):
        def route(request: UUID, idempotency_key: UUID = Header(), user=Depends(operator)):
            return deliver(command, request, idempotency_key, user["username"])
        return route

    for command, make in (("deny", simple), ("revoke", simple), ("issue", sending), ("resend", sending)):
        app.post(desk + "/{request}/" + command, dependencies=quiet, name=command + "_document")(make(command))

    @app.post("/api/documents/redeem")
    def redeem_document(body: Redemption, http: Request, idempotency_key: UUID = Header()):
        address = limits.client_address(http)
        with psycopg.connect() as db:
            allowed = limits.hit(db, limits.digest("document", address or "unknown"),
                                 ADDRESS_PER_MINUTE if address else SHARED_PER_MINUTE)
        if not allowed:
            raise HTTPException(429, "Too many attempts. Try again in a minute.", headers={"Retry-After": "60"})
        try:
            content, media_type = redeem(body, idempotency_key)
        except Refuse as exc:
            if exc.reason in TELL_RECIPIENT:
                raise
            raise HTTPException(403, "This link cannot be used. Ask the hospital for a new one.") from None
        return Response(content, media_type=media_type, headers={
            "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Content-Disposition": "attachment"})


# ------------------------------------------------------------------ housekeeping

def forget(db, keep_days):
    """Called by retention.py. Contents and requests go after keep_days, the audit rows (codes only) after AUDIT_DAYS."""
    db.execute("SET LOCAL lock_timeout='5s'")  # give up and let the next sweep try, rather than wait
    old = "now()-make_interval(days=>%s)"
    db.execute(f"DELETE FROM document_commands WHERE at<{old}", (keep_days,))
    db.execute(f"DELETE FROM document_requests WHERE updated_at<{old}", (keep_days,))
    gone = db.execute(f"""DELETE FROM documents d WHERE uploaded_at<{old} AND NOT EXISTS
        (SELECT 1 FROM document_requests r WHERE r.document_id=d.id AND r.version=d.version) RETURNING file_id""",
                      (keep_days,)).fetchall()
    store.delete(db, [row[0] for row in gone])
    db.execute(f"""DELETE FROM document_consents c WHERE withdrawn_at<{old} AND NOT EXISTS
        (SELECT 1 FROM document_requests r WHERE r.consent_id=c.id)""", (keep_days,))
    db.execute(f"DELETE FROM document_events WHERE at<{old}", (AUDIT_DAYS,))
    return len(gone)


def change_role(db, action, username, role):
    """Give or take a document role. Audited in the same transaction."""
    with db.transaction():
        sql = ("INSERT INTO document_roles(username,role) VALUES (%s,%s) ON CONFLICT DO NOTHING" if action == "grant"
               else "DELETE FROM document_roles WHERE username=%s AND role=%s")
        outcome = "ok" if db.execute(sql, (username, role)).rowcount else "unchanged"
        db.execute("INSERT INTO document_events(command,actor,outcome,username,role) VALUES (%s,'console',%s,%s,%s)",
                   (action, outcome, username, role))
    return outcome


if __name__ == "__main__":  # no route can hand out these roles
    parser = argparse.ArgumentParser(description="Give or take a document role. Run inside the API container.")
    parser.add_argument("action", choices=["grant", "remove"])
    parser.add_argument("username")
    parser.add_argument("role", choices=ROLES)
    args = parser.parse_args()
    with psycopg.connect() as connection:
        print(change_role(connection, args.action, args.username, args.role))
