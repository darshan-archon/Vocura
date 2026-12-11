import re
import os
from datetime import datetime
from urllib.parse import quote
from zoneinfo import ZoneInfo

import httpx
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel


OPTIONS = {"billing": {"Processing", "Payment due", "Settled"}, "report": {"Processing", "Ready for collection"}}


class StatusUpdate(BaseModel):
    kind: Literal["billing", "report"]
    status: Literal["Processing", "Payment due", "Settled", "Ready for collection"]


def requested_record(words):
    if re.search(r"\b(bill|billing|payment status)\b", words):
        return "billing"
    if re.search(r"\b(report|reports)\b", words):
        return "report"
    return None


def record_update(db, ref, change):
    if change.status not in OPTIONS[change.kind]:
        raise HTTPException(422, "Invalid status for this record type")
    if not db.execute("SELECT 1 FROM bookings WHERE ref=%s FOR UPDATE", (ref,)).fetchone():
        raise HTTPException(404, "Unknown appointment")
    last = db.execute("""SELECT status FROM hospital_status WHERE ref=%s AND kind=%s ORDER BY id DESC LIMIT 1""",
                      (ref, change.kind)).fetchone()
    if last != (change.status,):
        db.execute("INSERT INTO hospital_status(ref,kind,status) VALUES (%s,%s,%s)", (ref,change.kind,change.status))


SYSTEMS = {"report":"LAB", "billing":"BILLING"}


def status_for_visit(db, ref, kind):
    prefix = SYSTEMS[kind]
    url = os.getenv(prefix+"_STATUS_URL","").rstrip("/")
    if not url:
        column = "report" if kind=="report" else "billing"
        row = db.execute(f"""SELECT status,stamp FROM (
            SELECT status,recorded_at AS stamp FROM hospital_status WHERE ref=%s AND kind=%s
            UNION ALL SELECT {column}_status,coalesce({column}_updated_at,updated_at)
            FROM visit_status WHERE ref=%s) AS records WHERE status IS NOT NULL ORDER BY stamp DESC LIMIT 1""",
            (ref,kind,ref)).fetchone()
        return {"status":row[0] if row else None,"updated_at":row[1] if row else None,
                "source":"Reception","unavailable":False}
    # Serialize reads for this visit so an older response cannot overwrite a newer observation.
    key = (ref,kind,url)
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",("|".join(key),))
    unavailable = False
    try:
        token = os.getenv(prefix+"_STATUS_TOKEN")
        response = httpx.get(url+"/"+quote(ref,safe=""),timeout=2.0,
                             headers={"Authorization":"Bearer "+token} if token else {})
        if response.status_code==404:
            db.execute("DELETE FROM source_status WHERE ref=%s AND kind=%s AND source=%s",key)
        else:
            response.raise_for_status()
            result = response.json()
            if (not isinstance(result,dict) or result.get("reference")!=ref or
                    result.get("status") not in OPTIONS[kind]):
                raise ValueError("Invalid source status")
            stamp = datetime.fromisoformat(result["updated_at"])
            if stamp.tzinfo is None:
                raise ValueError("Source timestamp requires an offset")
            db.execute("""INSERT INTO source_status(ref,kind,source,status,updated_at) VALUES(%s,%s,%s,%s,%s)
                ON CONFLICT(ref,kind,source) DO UPDATE SET status=excluded.status,updated_at=excluded.updated_at
                WHERE excluded.updated_at>=source_status.updated_at""",(*key,result["status"],stamp))
    except (httpx.HTTPError,ValueError,TypeError,KeyError,OverflowError):
        unavailable = True
    row = db.execute("SELECT status,updated_at FROM source_status WHERE ref=%s AND kind=%s AND source=%s",key).fetchone()
    return {"status":row[0] if row else None,"updated_at":row[1] if row else None,
            "source":"Lab" if kind=="report" else "Billing","unavailable":unavailable}


def read_status(db, patient, kind):
    booking = db.execute("""SELECT b.ref FROM bookings b JOIN demo_patients p ON p.origin_call=b.call_id
        WHERE p.patient_no=%s""",(patient,)).fetchone()
    data = status_for_visit(db,booking[0],kind) if booking else {}
    prefix = f"The {kind} source is unavailable. " if data.get("unavailable") else ""
    if not data.get("status"):
        return prefix+f"Reception has no verified {kind} status for your visit. You can say speak to staff."
    stamp = data["updated_at"].astimezone(ZoneInfo("Asia/Kolkata"))
    return prefix+f"The latest recorded {kind} status for your visit is {data['status']}. Last updated {stamp:%d %b %Y at %H:%M} IST."
