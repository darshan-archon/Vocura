import re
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


def read_status(db, patient, kind):
    row = db.execute("""SELECT h.status FROM hospital_status h JOIN bookings b USING(ref)
        JOIN demo_patients p ON p.origin_call=b.call_id WHERE p.patient_no=%s AND h.kind=%s
        ORDER BY h.id DESC LIMIT 1""", (patient,kind)).fetchone()
    if not row:
        return f"Reception has no verified {kind} status for your visit. You can say speak to staff."
    return f"The latest recorded {kind} status for your visit is {row[0]}."
