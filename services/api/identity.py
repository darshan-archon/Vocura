import hmac
import os
import secrets
from typing import Literal
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, Field


class IdentityReview(BaseModel):
    reference: str = Field(min_length=1, max_length=80)
    actor: Literal["patient", "proxy"]
    identity_record: str = Field(min_length=1, max_length=80)
    consent_record: str = Field(default="", max_length=80)
    scope: Literal["view", "reschedule", "intake", "visit", "status"]


def digest(patient, code):
    return hmac.digest(os.environ["SERVICE_TOKEN"].encode(),
                       f"caller-access:{patient}:{code}".encode(), "sha256").hex()


def issue(db, review, username):
    if not review.identity_record.strip() or (review.actor == "proxy" and not review.consent_record.strip()):
        raise HTTPException(422, "Identity review and applicable consent record required.")
    reference = review.reference.strip().upper()
    if review.scope in {"visit", "status"} and review.actor != "patient":
        raise HTTPException(422, "This scope requires patient verification.")
    if review.scope == "intake":
        if review.actor != "patient":
            raise HTTPException(422, "Only the reviewed patient can resume intake.")
        draft = db.execute("""SELECT call_id FROM intake WHERE 'D-' || draft_no=%s
            AND stage <> 'complete' FOR UPDATE""", (reference,)).fetchone()
        if not draft:
            raise HTTPException(404, "Unknown or closed intake draft")
        row = db.execute("""INSERT INTO demo_patients(origin_call) VALUES (%s)
            ON CONFLICT(origin_call) DO UPDATE SET origin_call=excluded.origin_call RETURNING patient_no""", draft).fetchone()
    else:
        row = db.execute("""SELECT p.patient_no FROM bookings b JOIN demo_patients p ON p.origin_call=b.call_id
            WHERE b.ref=%s FOR UPDATE OF p""", (reference,)).fetchone()
    if not row:
        raise HTTPException(404, "Unknown appointment")
    patient = row[0]
    if review.actor == "patient" and not db.execute(
            "SELECT 1 FROM patient_identity_records WHERE patient_no=%s AND identity_record=%s",
            (patient, review.identity_record.strip())).fetchone():
        raise HTTPException(403, "Patient identity does not match the reviewed record")
    consent = None
    if review.actor == "proxy":
        consent = review.consent_record.strip()
        match = db.execute("""SELECT scope FROM proxy_consents WHERE record=%s AND reference=%s
            AND proxy_identity=%s AND withdrawn_at IS NULL FOR UPDATE""",
            (consent, review.reference.strip(), review.identity_record.strip())).fetchone()
        if not match or (review.scope == "reschedule" and match[0] != "reschedule"):
            raise HTTPException(403, "Active matching proxy consent required")
    while True:
        code = f"{secrets.randbelow(1000000):06d}"
        grant = db.execute("""INSERT INTO caller_access(id,patient_no,actor,identity_record,consent_record,scope,digest,issued_by,consent_id,expires_at)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,now()+interval '10 minutes')
            ON CONFLICT(patient_no,digest) DO NOTHING RETURNING id""",
            (uuid4(), patient, review.actor, review.identity_record.strip(), review.consent_record.strip() or None,
             review.scope, digest(patient, code),username,consent)).fetchone()
        if grant:
            return {"id": grant[0], "patient": patient, "code": code}
