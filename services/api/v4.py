"""Optional patient identity and session-bound operational notices."""
import asyncio
import base64
import hashlib
import logging
import os
import re
from functools import lru_cache
from uuid import UUID

import httpx
import jwt
import psycopg
from psycopg.types.json import Jsonb
from fastapi import Depends, Header, HTTPException, Response
from pydantic import BaseModel, Field
import leader


PHOTO=re.compile(r"https://lh[0-9]+\.googleusercontent\.com/[\w./=-]{1,900}")


def project():
    url=os.getenv("SUPABASE_URL","").rstrip("/")
    key=os.getenv("SUPABASE_PUBLISHABLE_KEY","")
    if re.fullmatch(r"https://[a-z0-9-]+\.supabase\.co",url) and re.fullmatch(r"sb_publishable_[\w-]+",key):
        return {"url":url,"publishable":key}
    return None


@lru_cache(maxsize=2)
def signing_keys(issuer):
    return jwt.PyJWKClient(issuer+"/.well-known/jwks.json",timeout=3)


def verify_google(token,issuer):
    try:
        header=jwt.get_unverified_header(token)
        if header.get("alg") not in ("ES256","RS256") or not isinstance(header.get("kid"),str):
            raise HTTPException(401)
        key=signing_keys(issuer).get_signing_key_from_jwt(token)
        claims=jwt.decode(token,key.key,algorithms=[key.algorithm_name],issuer=issuer,
            audience="authenticated",options={"require":["sub","exp","iat","session_id","role"]})
        UUID(claims["sub"])
        UUID(claims["session_id"])
        if claims["role"]!="authenticated" or claims.get("is_anonymous") is not False:
            raise HTTPException(403)
        return claims["sub"]
    except jwt.PyJWKClientConnectionError:
        raise HTTPException(503,"Sign-in temporarily unavailable") from None
    except (jwt.PyJWTError,ValueError,TypeError,AttributeError):
        raise HTTPException(401) from None


def visitor(authorization:str=Header("")):
    """The signed-in Google user, checked with Supabase on every request so that a revoked session stops at once.
    It says who holds the Google account, never which patient they are (account.py). A visitor who signed in with their
    mobile number instead brings a session of Vocura's own."""
    if authorization.startswith("Bearer phone-") and len(authorization)<200:
        import account
        return account.phone_visitor(authorization[7:])
    cfg=project()
    if not cfg:
        raise HTTPException(503,"Google sign-in unavailable")
    if not authorization.startswith("Bearer ") or len(authorization)>8192:
        raise HTTPException(401)
    issuer=cfg["url"]+"/auth/v1"
    subject=verify_google(authorization[7:],issuer)
    try:
        info=httpx.get(issuer+"/user",headers={"apikey":cfg["publishable"],
            "Authorization":authorization},timeout=4,follow_redirects=False)
        if info.status_code in (401,403):
            raise HTTPException(401)
        info.raise_for_status()
        record=info.json()
        if (record["id"]!=subject or not record.get("email_confirmed_at")
                or record["app_metadata"]["provider"]!="google"):
            raise HTTPException(403)
        shown=record.get("user_metadata") or {}
        name,picture=shown.get("full_name") or shown.get("name"),shown.get("avatar_url") or shown.get("picture")
    except (httpx.HTTPError,ValueError,KeyError,TypeError,AttributeError):
        raise HTTPException(503,"Sign-in temporarily unavailable") from None
    return {"subject":subject,"email":record.get("email"),
            "name":name[:80] if isinstance(name,str) else None,
            "picture":picture if isinstance(picture,str) and PHOTO.fullmatch(picture) else None}


def push_key():
    key=os.getenv("VAPID_PUBLIC_KEY","")
    private=os.getenv("VAPID_PRIVATE_KEY","")
    if not (re.fullmatch(r"mailto:[^@\s]+@[^@\s]+",os.getenv("VAPID_CONTACT",""))
            and re.fullmatch(r"[a-zA-Z0-9_-]{87}",key)
            and re.fullmatch(r"[a-zA-Z0-9_-]{43}",private)):
        return None
    return matching_key(key,private)


@lru_cache(maxsize=2)
def matching_key(key,private):
    from cryptography.hazmat.primitives.asymmetric.ec import SECP256R1, derive_private_key
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    try:
        scalar=int.from_bytes(base64.urlsafe_b64decode(private+"="),"big")
        point=derive_private_key(scalar,SECP256R1()).public_key()
        public=point.public_bytes(Encoding.X962,PublicFormat.UncompressedPoint)
        return key if base64.urlsafe_b64encode(public).decode().rstrip("=")==key else None
    except ValueError:
        return None


class Keys(BaseModel):
    auth: str=Field(pattern=r"^[A-Za-z0-9_-]{22}$")
    p256dh: str=Field(pattern=r"^[A-Za-z0-9_-]{87}$")


class Device(BaseModel):
    endpoint: str=Field(max_length=2048,pattern=(
        r"^https://(?:fcm\.googleapis\.com|updates\.push\.services\.mozilla\.com|"
        r"(?:[a-z0-9-]+\.)?push\.apple\.com|[a-z0-9-]+\.notify\.windows\.com)/[a-zA-Z0-9_./:?%=&~-]+$"))
    keys: Keys


def check_device(device):
    from cryptography.hazmat.primitives.asymmetric.ec import SECP256R1, EllipticCurvePublicKey
    try:
        EllipticCurvePublicKey.from_encoded_point(SECP256R1(),base64.urlsafe_b64decode(device.keys.p256dh+"="))
    except ValueError:
        raise HTTPException(422,"Invalid subscription") from None


ACTIVE="""SELECT h.call_id,coalesce(h.attempt,h.call_id)::text ||
        CASE WHEN h.triage_at IS NULL THEN '-desk' ELSE '-urgent' END AS event_key,
        h.requested_at,h.triage_at IS NOT NULL AS urgent
        FROM handoffs h JOIN calls c ON c.id=h.call_id WHERE h.resolved_at IS NULL
        AND h.accepted_at IS NULL AND h.ended_at IS NULL AND call_live(c)"""


def mount(app,operator):
    @app.get("/api/account/config")
    def config(response:Response):
        response.headers["Cache-Control"]="no-store"
        import hospital_link, permission, whatsapp
        return {"google":project(),"phone":hospital_link.connected(),"demo":permission.demo_enabled(),"whatsapp":whatsapp.number()}

    @app.get("/api/account/me")
    def identity(response:Response,user=Depends(visitor)):
        response.headers["Cache-Control"]="no-store"
        return {"role":"visitor","email":user["email"],"name":user["name"],"picture":user["picture"],"verifiedPatient":False}

    @app.get("/api/staff/notices")
    def notices(response:Response,user=Depends(operator),x_desk_ticket:str=Header("")):
        response.headers["Cache-Control"]="no-store"
        with psycopg.connect() as db:
            items=db.execute(f"""SELECT a.event_key,a.requested_at,a.urgent,s.event_key IS NOT NULL
                FROM ({ACTIVE}) a LEFT JOIN desk_seen s ON s.username=%s AND s.call_id=a.call_id
                AND a.event_key=s.event_key ORDER BY a.urgent DESC,a.requested_at""",(user["username"],)).fetchall()
            linked=db.execute("SELECT 1 FROM desk_devices WHERE digest=%s",(digest(x_desk_ticket),)).fetchone()
        return {"items":[dict(id=i,at=t,urgent=u,read=r) for i,t,u,r in items],
                "key":push_key() if x_desk_ticket else None,"linked":bool(linked)}

    @app.post("/api/staff/notices/{event_key}/read")
    def read(event_key:str,user=Depends(operator)):
        with psycopg.connect() as db:
            db.execute(f"""INSERT INTO desk_seen(username,call_id,event_key)
                SELECT %s,call_id,event_key FROM ({ACTIVE}) a WHERE event_key=%s
                ON CONFLICT(username,call_id) DO UPDATE SET event_key=excluded.event_key""",
                (user["username"],event_key))
        return {"ok":True}

    @app.post("/api/staff/notices/read")
    def read_visible(keys:list[str],user=Depends(operator)):
        if len(keys)>500 or any(len(key)>60 for key in keys):
            raise HTTPException(422)
        with psycopg.connect() as db:
            db.execute(f"""INSERT INTO desk_seen(username,call_id,event_key)
                SELECT %s,call_id,event_key FROM ({ACTIVE}) a WHERE event_key=ANY(%s)
                ON CONFLICT(username,call_id) DO UPDATE SET event_key=excluded.event_key""",
                (user["username"],keys))
        return {"ok":True}

    @app.put("/api/staff/device")
    def link(device:Device,user=Depends(operator),x_desk_ticket:str=Header()):
        if not push_key():
            raise HTTPException(503)
        check_device(device)
        ticket=digest(x_desk_ticket)
        with psycopg.connect() as db:
            if not db.execute("SELECT 1 FROM desk_sessions WHERE digest=%s AND username=%s AND expires_at>now() FOR SHARE",
                              (ticket,user["username"])).fetchone():
                raise HTTPException(401)
            db.execute("DELETE FROM desk_devices WHERE endpoint=%s AND digest<>%s",(device.endpoint,ticket))
            db.execute("""INSERT INTO desk_devices VALUES (%s,%s,%s) ON CONFLICT(digest)
                DO UPDATE SET endpoint=excluded.endpoint,subscription=excluded.subscription""",
                (ticket,device.endpoint,Jsonb(device.model_dump())))
        return {"ok":True}

    @app.delete("/api/staff/device")
    def unlink(user=Depends(operator),x_desk_ticket:str=Header()):
        with psycopg.connect() as db:
            db.execute("DELETE FROM desk_devices WHERE digest=%s",(digest(x_desk_ticket),))
        return {"ok":True}


def digest(ticket):
    return hashlib.sha256(ticket.encode()).hexdigest()


def deliver(subscription,data="desk",ttl=45):
    from pywebpush import webpush, WebPushException
    import requests
    # No redirects to arbitrary hosts. No caller detail, action URL or identifier.
    class Direct(requests.Session):
        def post(self,*args,**kwargs):
            return super().post(*args,**kwargs,allow_redirects=False)
    try:
        with Direct() as client:
            response=webpush(subscription_info=subscription,data=data,ttl=ttl,timeout=4,
                vapid_private_key=os.environ["VAPID_PRIVATE_KEY"],
                vapid_claims={"sub":os.environ["VAPID_CONTACT"]},requests_session=client)
        return response.status_code
    except WebPushException as exc:
        return getattr(exc.response,"status_code",503)
    except (requests.RequestException,ValueError,KeyError):
        return 503


def dispatch():
    with psycopg.connect(connect_timeout=3) as db:
        db.execute("""DELETE FROM desk_devices d USING desk_sessions s,staff_accounts a
            WHERE d.digest=s.digest AND a.username=s.username AND (NOT a.active OR s.expires_at<=now())""")
        if not push_key():
            return
        db.execute(f"""INSERT INTO desk_dispatch(digest,call_id,event_key)
            SELECT d.digest,a.call_id,a.event_key FROM desk_devices d CROSS JOIN ({ACTIVE}) a
            ON CONFLICT DO NOTHING""")
        job=db.execute(f"""WITH pick AS (
            SELECT q.digest,q.call_id,q.event_key,d.subscription FROM desk_dispatch q JOIN desk_devices d USING(digest)
            JOIN ({ACTIVE}) a USING(call_id,event_key)
            WHERE q.sent_at IS NULL AND q.tries<3 AND q.next_try<=now()
            ORDER BY a.urgent DESC,q.next_try LIMIT 1 FOR UPDATE OF q SKIP LOCKED)
            UPDATE desk_dispatch q SET tries=tries+1,next_try=now()+interval '30 seconds'
            FROM pick p WHERE (q.digest,q.call_id,q.event_key)=(p.digest,p.call_id,p.event_key)
            RETURNING q.digest,q.call_id,q.event_key,p.subscription""").fetchone()
    if not job:
        return
    ticket,call,key,device=job
    code=deliver(device)
    with psycopg.connect(connect_timeout=3) as db:
        if code in (404,410):
            db.execute("DELETE FROM desk_devices WHERE digest=%s AND endpoint=%s",(ticket,device["endpoint"]))
        elif 200<=code<300:
            db.execute("UPDATE desk_dispatch SET sent_at=now() WHERE digest=%s AND call_id=%s AND event_key=%s",
                       (ticket,call,key))
        else:
            logging.warning("Desk push failed with status %d",code)
    return True


async def worker():
    while True:
        try:
            busy=await asyncio.to_thread(dispatch)
            leader.passed(worker)
        except (psycopg.Error,ValueError,KeyError,OSError):
            logging.warning("Desk push worker unavailable")
            busy=False
        await asyncio.sleep(.1 if busy else 5)


worker.every=10
