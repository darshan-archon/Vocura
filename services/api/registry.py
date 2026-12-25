"""Patient registry for the local outpatient demo."""
from email.headerregistry import Address
from email.errors import HeaderParseError
import hashlib
import hmac
import os
import re
import secrets
import unicodedata
from datetime import date
from difflib import SequenceMatcher
from typing import Literal
from uuid import UUID, uuid4

import limits
import psycopg
import registry_mail
from fastapi import APIRouter, Header, HTTPException, Request
from psycopg.rows import dict_row
from pydantic import BaseModel, Field, field_validator

router = APIRouter()
TOKEN = re.compile(r"[0-9a-f]{64}")
EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")
LOOKUP = re.compile(r"am i (?:already )?registered|find my (?:patient )?record|look up my record|existing patient|पहले से पंजीकृत|मेरा रिकॉर्ड")
REGISTER = re.compile(r"new patient|register me|register as a patient|नया मरी[ज़ज]|पंजीकरण")


class Details(BaseModel):
    full_name: str = Field(min_length=2,max_length=100)
    birth_date: date
    email: str = Field(default="",max_length=254)

    @field_validator("full_name")
    @classmethod
    def name(cls, value):
        value = " ".join(value.split())
        if not any(ch.isalpha() for ch in value) or len(value)<2:
            raise ValueError("Enter a full name")
        return value

    @field_validator("email")
    @classmethod
    def address(cls, value):
        value = value.strip().casefold()
        if value and not EMAIL.fullmatch(value):
            raise ValueError("Enter an email address")
        if value:
            try:
                parsed=Address(addr_spec=value)
                if parsed.addr_spec!=value:
                    raise ValueError("Enter one email address")
            except (ValueError,IndexError,HeaderParseError) as exc:
                raise ValueError("Enter one email address") from exc
        return value

    @field_validator("birth_date")
    @classmethod
    def birthday(cls, value):
        if value>date.today():
            raise ValueError("Enter a valid birth date")
        return value


class Start(Details):
    call: UUID | None = None
    call_secret: str = Field(default="",max_length=128,repr=False)
    mode: Literal["lookup","register"]
    patient_number: int | None = Field(default=None,gt=0,lt=10**15)


class LegacyProfile(Details):
    patient_number: int = Field(gt=0,lt=10**15)
    source: str = Field(min_length=2,max_length=160)


class Code(BaseModel):
    code: str = Field(pattern=r"^[0-9]{6}$")


class Decision(BaseModel):
    action: Literal["existing","distinct","reject"]
    patient_number: int | None = None
    note: str = Field(min_length=2,max_length=240)
    candidates: list[int] = Field(default_factory=list,max_length=1000)


class Bind(BaseModel):
    call: UUID
    secret: str = Field(min_length=1,max_length=128)


def name_key(value):
    return " ".join("".join(c if c.isalnum() or unicodedata.category(c).startswith("M") else " "
                            for c in unicodedata.normalize("NFKC",value).casefold()).split())


def hashed(token):
    return hashlib.sha256(token.encode()).hexdigest()


def code_hash(ref, code):
    return hmac.digest(os.environ["SERVICE_TOKEN"].encode(), f"registry:{ref}:{code}".encode(),"sha256").hex()


def lock_registry(db):
    # Serialize the match/create decision, including two requests verified at the same time.
    db.execute("SELECT pg_advisory_xact_lock(870044)")


def candidates(db, req):
    rows=db.execute("""SELECT p.patient_no, coalesce(f.full_name,c.intake_alias,'') AS full_name,
        f.name_key,f.birth_date,f.email FROM demo_patients p JOIN calls c ON c.id=p.origin_call
        LEFT JOIN registry_profiles f USING(patient_no)
        WHERE p.patient_no=%s OR f.birth_date=%s OR f.name_key=%s OR f.email=nullif(%s,'')
        OR (f.patient_no IS NULL AND c.intake_alias IS NOT NULL AND trim(c.intake_alias)<>'')
        ORDER BY p.patient_no""",(req["supplied_number"],req["birth_date"],req["name_key"],req["email"])).fetchall()
    matches=[]
    for row in rows:
        key=row["name_key"] or name_key(row["full_name"])
        similar=SequenceMatcher(None,key,req["name_key"]).ratio()
        if (row["patient_no"]==req["supplied_number"] or key==req["name_key"] or
                (row["email"] and row["email"]==req["email"]) or
                (row["birth_date"]==req["birth_date"] and similar>=0.65)):
            matches.append(row)
    return matches


def issue(db, ref, email, patient=None):
    code=f"{secrets.randbelow(1000000):06d}"
    db.execute("""UPDATE registry_requests SET state='code',patient_no=%s,code_hash=%s,
        code_until=now()+interval '10 minutes',failures=0 WHERE id=%s""",(patient,code_hash(ref,code),ref))
    db.execute("""INSERT INTO registry_demo_mail(request_id,recipient,code,channel) VALUES(%s,%s,%s,%s)
        ON CONFLICT(request_id) DO UPDATE SET recipient=excluded.recipient,code=excluded.code,channel=excluded.channel,retry_after=now(),sent_at=now()""",
        (ref,email,code,registry_mail.channel()))


def get_request(db, ref, token):
    if not TOKEN.fullmatch(token):
        raise HTTPException(404,"Request unavailable")
    row=db.execute("""SELECT *,code_until>now() AS current_code FROM registry_requests
        WHERE id=%s AND secret_hash=%s AND expires_at>now() FOR UPDATE""",(ref,hashed(token))).fetchone()
    if not row:
        raise HTTPException(404,"Request expired or unavailable")
    return row


def public(row):
    state=row["state"]
    if state=="verified":
        return {"state":"verified","patient":row["patient_no"]}
    # Lookup never reveals whether there is a candidate prior to contact verification, not even by a code running out.
    # Nor by what staff decided: only a lookup that matched somebody is ever put in front of them.
    if row["mode"]=="lookup" and (state!="closed" or row["reviewed_by"]):
        # Wrong codes close a lookup under review on the caller's screen only; staff still see it.
        return {"state":"closed" if state=="review" and row["failures"]>=5 else "waiting"}
    if state=="code" and not row["current_code"]:
        return {"state":"closed"}
    return {"state":{"code":"waiting","unknown":"waiting"}.get(state,state)}


@router.post("/api/registry/requests/{ref}/start")
def start(ref: UUID, data: Start, request: Request, x_registry_token: str = Header(max_length=128)):
    if not TOKEN.fullmatch(x_registry_token) or (data.mode=="register" and not data.email):
        raise HTTPException(422,"A valid session and registration email are required")
    key=name_key(data.full_name)
    with psycopg.connect(row_factory=dict_row) as db:
        lock_registry(db)
        if db.execute("SELECT 1 FROM registry_requests WHERE id=%s",(ref,)).fetchone():
            return public(get_request(db,ref,x_registry_token))
        address=limits.client_address(request)
        if address and not limits.hit(db,limits.digest("registry",address),
                limits.setting("REGISTRY_STARTS_PER_ADDRESS","30"),600):
            raise HTTPException(429,"Please try again later or contact reception")
        count=db.execute("""SELECT count(*) AS total,count(*) FILTER (WHERE
            (name_key=%s AND birth_date=%s) OR email=nullif(%s,'') OR supplied_number=%s) AS same
            FROM registry_requests WHERE created_at>now()-interval '10 minutes'""",
            (key,data.birth_date,data.email,data.patient_number)).fetchone()
        if count["same"]>=5 or count["total"]>=120:
            raise HTTPException(429,"Please try again later or contact reception")
        if data.call:
            current=db.execute("""UPDATE calls SET registry_mode=%s,offered=NULL WHERE id=%s
                AND close_digest=%s AND registry_patient IS NULL AND call_live(calls) RETURNING id""",
                (data.mode,data.call,hashed(data.call_secret))).fetchone()
            if not current:
                raise HTTPException(409,"Start a new call for another patient")
        req=db.execute("""INSERT INTO registry_requests(id,secret_hash,mode,full_name,name_key,birth_date,email,
            supplied_number,state) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,'unknown') RETURNING *""",
            (ref,hashed(x_registry_token),data.mode,data.full_name,key,data.birth_date,
             data.email if data.mode=="register" else "",data.patient_number)).fetchone()
        matches=candidates(db,req)
        if data.mode=="lookup" and len(matches)==1:
            match=matches[0]
            if (match["name_key"]==key and match["birth_date"]==data.birth_date and match["email"]
                    and data.patient_number in (None,match["patient_no"])):
                issue(db,ref,match["email"],match["patient_no"])
                return {"state":"waiting"}
        # A registration always gets a code first, match or not; verify() sends it to review once the address is proven.
        if data.mode=="register":
            issue(db,ref,data.email)
        elif matches:
            db.execute("UPDATE registry_requests SET state='review' WHERE id=%s",(ref,))
        return public(get_request(db,ref,x_registry_token))


@router.get("/api/registry/delivery")
def delivery_channel():
    return {"channel":registry_mail.channel()}


@router.get("/api/registry/requests/{ref}")
def status(ref: UUID, x_registry_token: str = Header(max_length=128)):
    with psycopg.connect(row_factory=dict_row) as db:
        return public(get_request(db,ref,x_registry_token))


@router.post("/api/registry/requests/{ref}/verify")
def verify(ref: UUID, data: Code, x_registry_token: str = Header(max_length=128)):
    with psycopg.connect(row_factory=dict_row) as db:
        lock_registry(db)
        row=get_request(db,ref,x_registry_token)
        if row["state"]=="verified":
            return public(row)
        if row["state"]!="code" or not row["current_code"] or not hmac.compare_digest(
                row["code_hash"] or "",code_hash(ref,data.code)):
            db.execute("""UPDATE registry_requests SET failures=failures+1,
                state=CASE WHEN failures>=4 AND state<>'review' THEN 'closed' ELSE state END
                WHERE id=%s AND state IN ('code','unknown','review')""",(ref,))
            return {"state":"invalid"}
        patient=row["patient_no"]
        if patient is None:
            remaining=[m for m in candidates(db,row) if m["patient_no"] not in row["approved_distinct"]]
            if remaining:
                db.execute("UPDATE registry_requests SET state='review',code_hash=NULL WHERE id=%s",(ref,))
                db.execute("DELETE FROM registry_demo_mail WHERE request_id=%s",(ref,))
                return {"state":"review"}
            origin=uuid4()
            db.execute("INSERT INTO calls(id) VALUES(%s)",(origin,))
            patient=db.execute("INSERT INTO demo_patients(origin_call) VALUES(%s) RETURNING patient_no",
                               (origin,)).fetchone()["patient_no"]
            db.execute("""INSERT INTO registry_profiles(patient_no,full_name,name_key,birth_date,email,source,recorded_by)
                VALUES(%s,%s,%s,%s,%s,'Self-registration','patient')""",
                (patient,row["full_name"],row["name_key"],row["birth_date"],row["email"]))
        db.execute("""UPDATE registry_requests SET state='verified',patient_no=%s,code_hash=NULL,
            expires_at=now()+interval '15 minutes' WHERE id=%s""",(patient,ref))
        db.execute("DELETE FROM registry_demo_mail WHERE request_id=%s",(ref,))
        return {"state":"verified","patient":patient}


@router.post("/api/registry/requests/{ref}/bind")
def bind(ref: UUID, data: Bind, x_registry_token: str = Header(max_length=128)):
    with psycopg.connect(row_factory=dict_row) as db:
        return link_call(db,ref,x_registry_token,data.call,data.secret)


def link_call(db, ref, token, call_id, secret):
    row=get_request(db,ref,token)
    if row["state"]!="verified" or row["call_id"] not in (None,call_id):
        raise HTTPException(409,"Verify this session before connecting it to one call")
    call=db.execute("""SELECT registry_patient FROM calls c WHERE id=%s AND close_digest=%s
        AND call_live(c) FOR UPDATE""",
        (call_id,hashed(secret))).fetchone()
    if not call:
        raise HTTPException(404,"Call unavailable")
    if call["registry_patient"] not in (None,row["patient_no"]) or db.execute("""SELECT 1 FROM bookings
            WHERE call_id=%s UNION ALL SELECT 1 FROM return_sessions WHERE call_id=%s
            UNION ALL SELECT 1 FROM intake WHERE call_id=%s OR handling_call=%s""",
            (call_id,call_id,call_id,call_id)).fetchone():
        raise HTTPException(409,"Start a new call to use this verified record")
    db.execute("UPDATE calls SET registry_patient=%s,registry_mode=NULL WHERE id=%s",(row["patient_no"],call_id))
    db.execute("UPDATE registry_requests SET call_id=%s WHERE id=%s",(call_id,ref))
    return {"linked":True}


def reviews():
    with psycopg.connect(row_factory=dict_row) as db:
        rows=db.execute("""SELECT id,mode,full_name,name_key,birth_date,email,supplied_number FROM registry_requests
            WHERE state='review' AND expires_at>now() ORDER BY created_at""").fetchall()
        for row in rows:
            row["candidates"]=candidates(db,row)
        return rows


def decide(ref, decision, user):
    if not decision.note.strip():
        raise HTTPException(422,"Record the identity evidence reviewed")
    with psycopg.connect(row_factory=dict_row) as db:
        lock_registry(db)
        row=db.execute("""SELECT * FROM registry_requests WHERE id=%s AND state='review'
            AND expires_at>now() FOR UPDATE""",(ref,)).fetchone()
        if not row:
            raise HTTPException(409,"This review is no longer open")
        matches=candidates(db,row)
        if decision.action=="existing":
            choice=next((m for m in matches if m["patient_no"]==decision.patient_number),None)
            if not choice or not choice["email"]:
                raise HTTPException(409,"Choose a candidate with a reviewed contact on file")
            issue(db,ref,choice["email"],choice["patient_no"])
        elif decision.action=="distinct" and row["mode"]=="register":
            if set(decision.candidates)!={m["patient_no"] for m in matches}:
                raise HTTPException(409,"Candidates changed. Refresh the queue before deciding")
            db.execute("UPDATE registry_requests SET approved_distinct=%s WHERE id=%s",
                       ([m["patient_no"] for m in matches],ref))
            issue(db,ref,row["email"])
        elif decision.action=="reject":
            db.execute("UPDATE registry_requests SET state='closed' WHERE id=%s",(ref,))
        else:
            raise HTTPException(422,"A lookup cannot create a patient")
        db.execute("UPDATE registry_requests SET reviewed_by=%s,review_note=%s,reviewed_at=now() WHERE id=%s",
                   (user,decision.note.strip(),ref))
        return {"saved":True}


def enroll(data,user):
    if not data.email or not data.source.strip():
        raise HTTPException(422,"A reviewed contact and source record are required")
    with psycopg.connect() as db:
        lock_registry(db)
        if not db.execute("SELECT 1 FROM demo_patients WHERE patient_no=%s",(data.patient_number,)).fetchone():
            raise HTTPException(404,"Unknown patient number")
        saved=db.execute("""INSERT INTO registry_profiles(patient_no,full_name,name_key,birth_date,email,source,recorded_by)
            VALUES(%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING patient_no""",
            (data.patient_number,data.full_name,name_key(data.full_name),data.birth_date,data.email,data.source.strip(),user)).fetchone()
        if not saved:
            raise HTTPException(409,"This patient already has a registry profile")
        return {"saved":True}


def demo_mail(ref):
    with psycopg.connect(row_factory=dict_row) as db:
        mail=db.execute("""SELECT m.recipient,m.code FROM registry_demo_mail m JOIN registry_requests r
            ON r.id=m.request_id WHERE m.request_id=%s AND m.channel='demo' AND r.state='code' AND r.code_until>now()
            AND r.expires_at>now()""",(ref,)).fetchone()
        if not mail:
            raise HTTPException(404,"No current message")
        return mail
