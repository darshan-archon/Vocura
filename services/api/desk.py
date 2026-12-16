"""The staff desk's view of the hospital system, follow-up approvals and phone alerts.

Everything here reads through hospital_link (the same connector the receptionist uses on calls), so what the desk shows
is what the hospital system holds. Any signed-in staff member can read; sending follow-ups, switching a kind to
automatic and testing phone alerts need a supervisor. Routes are added by mount(), which main.py calls with its sign-in
dependencies.
"""
from datetime import date
from typing import Literal
from uuid import UUID

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Query
from pydantic import BaseModel, Field

import callers
import hospital_link
import outreach
import pager

FRONT_DESK = {"book": "Booked", "register": "Registered", "cancel": "Cancelled", "arrive": "Checked in",
              "complete": "Completed the visit of", "no-show": "Marked a missed visit for", "block": "Blocked a slot",
              "unblock": "Opened a slot", "bill": "Updated the bill of", "lab": "Updated a lab order",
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


class Draft(BaseModel):
    body: str | None = Field(default=None, min_length=1, max_length=600)


class Batch(BaseModel):
    kind: Literal["reminder", "after-visit", "missed-visit"]


class Rule(BaseModel):
    kind: Literal["reminder", "after-visit", "missed-visit"]
    automatic: bool


def mount(app: FastAPI, operator, supervisor):
    @app.get("/api/staff/desk/day")
    def day_book(day: date | None = None, user=Depends(operator)):
        return hospital(lambda: hospital_link.read("/schedule", day=day.isoformat() if day else None))

    @app.get("/api/staff/desk/today")
    def today(user=Depends(operator)):
        return hospital(lambda: hospital_link.read("/today"))

    @app.get("/api/staff/desk/messages")
    def messages(patient: int | None = None, user=Depends(operator)):
        return hospital(lambda: hospital_link.read("/messages", patient=patient, limit=80))

    @app.get("/api/staff/desk/activity")
    def front_desk(user=Depends(operator)):
        rows = hospital(lambda: hospital_link.read("/activity", limit=30))
        return [{**row, "words": FRONT_DESK.get(row["action"], row["action"].capitalize())} for row in rows]

    @app.get("/api/staff/desk/patients")
    def find(q: str = Query(min_length=2, max_length=60), user=Depends(operator)):
        return hospital(lambda: hospital_link.read("/patients", q=q))

    @app.get("/api/staff/desk/patients/{patient}")
    def record(patient: int, user=Depends(operator)):
        found = hospital(lambda: hospital_link.read(f"/patients/{patient}"))
        with psycopg.connect() as db:
            calls = db.execute("""SELECT c.id, c.opened_at, c.language, c.channel, h.reason, h.resolved_at IS NOT NULL
                FROM calls c LEFT JOIN handoffs h ON h.call_id=c.id WHERE c.his_patient=%s
                ORDER BY c.opened_at DESC NULLS LAST LIMIT 10""", (patient,)).fetchall()
            drafts = db.execute("""SELECT kind, status, decided_by, coalesce(decided_at, drafted_at) FROM outreach
                WHERE patient=%s ORDER BY id DESC LIMIT 10""", (patient,)).fetchall()
        found["calls"] = [{"call": str(c), "at": at.isoformat() if at else None, "language": lang, "channel": channel,
                           "handoff": reason, "resolved": resolved} for c, at, lang, channel, reason, resolved in calls]
        found["followUps"] = [{"kind": k, "status": s, "by": by, "at": at.isoformat()} for k, s, by, at in drafts]
        return found

    @app.get("/api/staff/desk/callers")
    def caller_names(call: list[UUID] = Query(default=[], max_length=40), user=Depends(operator)):
        """Names for the calls an activity feed mentions; calls whose caller is still unknown are left out."""
        return callers.names([str(c) for c in call])

    @app.get("/api/staff/desk/link")
    def link(brief: bool = False, user=Depends(operator)):
        """The connection as the desk should see it: state, the change feed, and what Vocura asked lately.
        brief=1 is the every-page status check: state only, no hospital call."""
        if not hospital_link.connected():
            return {"connected": False}
        with psycopg.connect() as db:
            enabled, problem, synced = db.execute("SELECT enabled, problem, synced_at FROM hospital_link").fetchone()
        if brief:
            return {"connected": True, "enabled": enabled, "problem": problem}
        try:
            counts = hospital_link.read("/today")
        except (hospital_link.Unreachable, hospital_link.Disabled, hospital_link.Refused):
            counts = None
        requests = list(reversed(hospital_link.LOG))[:80]
        who = callers.names(list({r["call"] for r in requests if r["call"]}))
        return {"connected": True, "enabled": enabled, "problem": problem, "syncedAt": synced.isoformat() if synced else None,
                "feed": hospital_link.FEED, "today": counts,
                "requests": [{**r, "patient": r.get("patient") or who.get(r["call"])} for r in requests]}

    # ------------------------------------------------------------ follow-ups

    @app.get("/api/staff/outreach")
    def drafts(view: Literal["waiting", "done"] = "waiting", user=Depends(operator)):
        with psycopg.connect() as db:
            return outreach.listing(db, view)

    @app.post("/api/staff/outreach/check")
    def check(user=Depends(operator)):
        with psycopg.connect() as db:
            made = hospital(lambda: outreach.plan(db))
            sent = outreach.send_automatic(db)
        return {"drafted": made, "sent": sent}

    @app.post("/api/staff/outreach/{draft}/send")
    def approve(draft: int, change: Draft, user=Depends(supervisor)):
        with psycopg.connect(autocommit=True) as db:
            try:
                with db.transaction():
                    text = hospital(lambda: outreach.send(db, draft, user["username"], change.body))
            except outreach.Gone as exc:
                raise HTTPException(409, str(exc)) from exc
        if text is None:
            raise HTTPException(409, "The visit changed since this was drafted, so it was not sent.")
        return {"sent": text}

    @app.post("/api/staff/outreach/{draft}/skip")
    def skip(draft: int, user=Depends(supervisor)):
        with psycopg.connect() as db:
            try:
                outreach.skip(db, draft, user["username"])
            except outreach.Gone as exc:
                raise HTTPException(409, str(exc)) from exc
        return {"skipped": True}

    @app.post("/api/staff/outreach/send-all")
    def approve_all(batch: Batch, user=Depends(supervisor)):
        sent = changed = 0
        with psycopg.connect(autocommit=True) as db:  # each message commits on its own: a later failure keeps earlier sends
            ids = [i for (i,) in db.execute("SELECT id FROM outreach WHERE status='waiting' AND kind=%s ORDER BY visit_at, id",
                                            (batch.kind,))]
            for draft in ids:
                try:
                    with db.transaction():
                        text = hospital(lambda: outreach.send(db, draft, user["username"]))
                except outreach.Gone:
                    continue
                sent += text is not None
                changed += text is None
        return {"sent": sent, "expired": changed}

    @app.get("/api/staff/outreach/rules")
    def rules(user=Depends(operator)):
        with psycopg.connect() as db:
            return outreach.rules(db)

    @app.put("/api/staff/outreach/rules")
    def set_rule(rule: Rule, user=Depends(supervisor)):
        with psycopg.connect() as db:
            db.execute("UPDATE outreach_rules SET automatic=%s, changed_by=%s, changed_at=now() WHERE kind=%s",
                       (rule.automatic, user["username"], rule.kind))
            return outreach.rules(db)

    # ------------------------------------------------------------ phone alerts

    @app.get("/api/staff/pager")
    def pager_state(user=Depends(operator)):
        return {"configured": pager.configured()}

    @app.post("/api/staff/pager/test")
    def pager_test(user=Depends(supervisor)):
        if not pager.configured():
            raise HTTPException(404, "Phone alerts are not set up. Add PAGER_URL to .env and restart.")
        try:
            pager.page("Vocura test alert", f"{user['username']} sent a test. Urgent callers will ring like this.")
        except Exception as exc:  # any delivery failure is shown, never raised
            raise HTTPException(503, "The phone alert service did not accept the test") from exc
        return {"sent": True}
