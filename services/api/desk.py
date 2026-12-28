"""The staff desk's view of the hospital system, patient messages and phone alerts.

Everything here reads through hospital_link (the same connector the receptionist uses on calls), so what the desk shows
is what the hospital system holds. There is one desk role: any signed-in member of staff can use every route. Routes
are added by mount(), which main.py calls with its sign-in dependency.
"""
from datetime import date
from typing import Literal
from uuid import UUID

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Query
from pydantic import BaseModel, Field

import callers
import calls
import checkins
import day_wait
import departments
import hospital_link
import outreach
import pager
import permission
import visit_messages

# What hospital staff did in their own system, in the desk's words.
HOSPITAL_ACTIONS = {"book": "Booked", "register": "Registered", "cancel": "Cancelled", "arrive": "Checked in",
                    "complete": "Completed the visit of", "no-show": "Marked a missed visit for", "block": "Blocked a slot",
                    "unblock": "Opened a slot", "bill": "Updated the bill of", "lab": "Updated a lab order", "recall": "Set a reminder for",
                    "integration on": "Switched Vocura on", "integration off": "Switched Vocura off"}


def hospital(read):
    """Run a hospital read, turning connector errors into answers the desk can show."""
    if not hospital_link.connected():
        raise HTTPException(404, "No hospital system is connected")
    try:
        return read()
    except hospital_link.Disabled as exc:
        raise HTTPException(503, "The hospital switched the Vocura connection off") from exc
    except hospital_link.Refused as exc:
        raise HTTPException(404, exc.error.replace("_", " ").capitalize()) from exc
    except hospital_link.Unreachable as exc:
        raise HTTPException(503, "The hospital system is not answering") from exc


class Pause(BaseModel):
    kind: Literal["reminder", "after-visit", "missed-visit", "report", "return", "long-term", "vaccine"]
    paused: bool


def mount(app: FastAPI, operator):
    @app.get("/api/staff/desk/day")
    def day_book(day: date | None = None, user=Depends(operator)):
        return hospital(lambda: hospital_link.read("/schedule", day=day.isoformat() if day else None))

    @app.get("/api/staff/desk/departments")
    def department_overview(day: date | None = None, user=Depends(operator)):
        with psycopg.connect() as db:
            return hospital(lambda: departments.overview(db, day))

    @app.get("/api/staff/desk/departments/history")
    def department_history(until: date | None = None, days: int = Query(14, ge=7, le=60), user=Depends(operator)):
        return hospital(lambda: hospital_link.read("/departments/history", days=days, **({"until":until.isoformat()} if until else {})))

    @app.get("/api/staff/desk/doctors/{doctor}/day")
    def doctor_day(doctor: int, day: date | None = None, user=Depends(operator)):
        with psycopg.connect() as db:
            return hospital(lambda: departments.brief(db, doctor, day))

    @app.get("/api/staff/desk/today")
    def today(user=Depends(operator)):
        return hospital(lambda: hospital_link.read("/today"))

    @app.get("/api/staff/desk/messages")
    def messages(patient: int | None = None, user=Depends(operator)):
        found = hospital(lambda: hospital_link.read("/messages", patient=patient, limit=80))
        with psycopg.connect() as db:
            return visit_messages.mark(db, found)

    @app.get("/api/staff/desk/activity")
    def hospital_activity(user=Depends(operator)):
        rows = hospital(lambda: hospital_link.read("/activity", limit=30))
        return [{**row, "words": HOSPITAL_ACTIONS.get(row["action"], row["action"].capitalize())} for row in rows]

    @app.get("/api/staff/desk/patients")
    def find(q: str = Query(min_length=2, max_length=60), user=Depends(operator)):
        return hospital(lambda: hospital_link.read("/patients", q=q))

    @app.get("/api/staff/desk/patients/{patient}")
    def record(patient: int, user=Depends(operator)):
        found = hospital(lambda: hospital_link.read(f"/patients/{patient}"))
        with psycopg.connect() as db:
            found["calls"] = calls.history(db, patient=patient, limit=10)
            found["due"] = outreach.listing(db, "due", patient=patient)
            found["onWhatsapp"] = checkins.known(db, patient)
        return found

    @app.get("/api/staff/desk/callers")
    def caller_names(call: list[UUID] = Query(default=[], max_length=40), user=Depends(operator)):
        """Names for the calls an activity feed mentions; calls whose caller is still unknown are left out."""
        return callers.names([str(c) for c in call])

    @app.get("/api/staff/desk/link")
    def link(user=Depends(operator)):
        """Whether the hospital's records are reachable, for the dot in the desk's rail; no hospital call."""
        if not hospital_link.connected():
            return {"connected": False}
        with psycopg.connect() as db:
            enabled, problem = db.execute("SELECT enabled, problem FROM hospital_link").fetchone()
        return {"connected": True, "enabled": enabled, "problem": problem, "demo": permission.demo_enabled()}

    # ------------------------------------------------------------ patient messages

    @app.get("/api/staff/outreach")
    def messages_listing(view: Literal["due", "sent"] = "due", user=Depends(operator)):
        with psycopg.connect() as db:
            return outreach.listing(db, view)

    @app.post("/api/staff/outreach/check")
    def check(user=Depends(operator)):
        """Read the day book again now instead of waiting for the next minute."""
        with psycopg.connect() as db:
            made = hospital(lambda: outreach.plan(db))
            sent = outreach.send_due(db)
            hospital(lambda: outreach.refresh_delivery(db))
        return {"written": made, "sent": sent}

    @app.post("/api/staff/outreach/{draft}/send")
    def send_now(draft: int, user=Depends(operator)):
        """Send one message now rather than at its time (quiet hours still apply to the automatic run only)."""
        with psycopg.connect(autocommit=True) as db:
            try:
                with db.transaction():
                    text = hospital(lambda: outreach.send(db, draft, user["username"]))
            except outreach.Gone as exc:
                raise HTTPException(409, str(exc)) from exc
        if text is None:
            raise HTTPException(409, "The visit changed, so this message was not sent.")
        return {"sent": text}

    @app.post("/api/staff/desk/waiting/{request}/end")
    def stop_waiting(request: int, user=Depends(operator)):
        with psycopg.connect() as db:
            ended = hospital(lambda: day_wait.take_off(db, request, user["username"]))
        # A confirmed move is useful reconciliation even when removal conflicts.
        if not ended:
            raise HTTPException(409, "This caller is no longer waiting.")
        return {"ended": True}

    @app.post("/api/staff/outreach/{draft}/skip")
    def stop(draft: int, user=Depends(operator)):
        with psycopg.connect() as db:
            try:
                outreach.skip(db, draft, user["username"])
            except outreach.Gone as exc:
                raise HTTPException(409, str(exc)) from exc
        return {"stopped": True}

    @app.get("/api/staff/outreach/rules")
    def rules(user=Depends(operator)):
        with psycopg.connect() as db:
            return outreach.rules(db)

    @app.put("/api/staff/outreach/rules")
    def pause(change: Pause, user=Depends(operator)):
        with psycopg.connect() as db:
            db.execute("UPDATE outreach_rules SET paused=%s, changed_by=%s, changed_at=now() WHERE kind=%s",
                       (change.paused, user["username"], change.kind))
            return outreach.rules(db)

    # ------------------------------------------------------------ phone alerts

    @app.get("/api/staff/pager")
    def pager_state(user=Depends(operator)):
        return {"configured": pager.configured()}

    @app.post("/api/staff/pager/test")
    def pager_test(user=Depends(operator)):
        if not pager.configured():
            raise HTTPException(404, "Phone alerts are not set up. Add PAGER_URL to .env and restart.")
        try:
            pager.page("Vocura test alert", f"{user['username']} sent a test. Urgent callers will ring like this.")
        except Exception as exc:  # any delivery failure is shown, never raised
            raise HTTPException(503, "The phone alert service did not accept the test") from exc
        return {"sent": True}
