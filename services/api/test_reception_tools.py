"""The tool gateway: what a conversation may ask of the hospital, and everything it may not. Synthetic data only."""
import contextlib
import copy
import json
import os
import re
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import httpx
import psycopg

import audit
import doctor_choice
import hospital_desk
import hospital_link
import waitlist
from reception import events, memory_manager, tool_gateway
from reception.tool_gateway import REGISTRY, Scope, Tool, call, revalidate
from test_hospital_link import ConnectedCase

SLOTS = {"department": "eye", "doctor": "any", "day": "any", "period": "any", "after": "any"}
GOOD = {"find_slots": SLOTS, "propose_booking": {"doctor": "h-shah", "starts": "2030-01-07T10:00"},
        "propose_move": {"doctor": "h-shah", "starts": "2030-01-07T10:00"}, "propose_cancel": {}, "my_details": {},
        "list_departments": {}, "list_doctors": {"department": "eye"}, "on_duty": {}, "delivery_status": {},
        "hospital_info": {"topic": "parking"}, "request_urgent_help": {}, "report_status": {"kind": "bill"},
        "request_staff": {"reason": "caller_requested_staff"}}
PATIENT_TOOLS = ("propose_booking", "propose_move", "propose_cancel", "my_details", "delivery_status", "report_status")


class Untouchable:
    def __getattr__(self, name):
        raise AssertionError("the database was used: " + name)


# ------------------------------------------------------------------ without PostgreSQL

NOW = datetime(2030, 1, 4, 6, 0, tzinfo=timezone.utc)  # 11:30 in India
ROWS = [("h-rao", "General Medicine", "Dr Anil Rao", "general", ""), ("h-shah", "Ophthalmology", "Dr Neha Shah", "eye", ""),
        ("h-mehta", "Ophthalmology", "Dr Arjun Mehta", "eye", "")]
FREE = [datetime(2030, 1, 7, 10), datetime(2030, 1, 7, 16), datetime(2030, 1, 8, 10)]
CALL_ID = "11111111-1111-4111-8111-111111111111"
VISIT = {"id": 71, "patient_id": 7, "slot_id": 900, "doctor_id": 4, "starts": "2030-01-05T09:30:00"}


class Canned:
    """Answers the gateway's own statements. `row` is what the database says about the call."""

    def __init__(self, **row):
        self.row = {"open": True, "language": "en-IN", "disputed": False, "patient": 7, "purpose": "check", "linked": True,
                    "fresh": NOW + timedelta(minutes=2), "code": None, "now": NOW, **row}
        self.later = {}  # what changes after the first look at the call
        self.statements, self.booked = [], False

    @contextlib.contextmanager
    def transaction(self, force_rollback=False):
        assert force_rollback, "a tool must never be able to commit"
        yield

    def execute(self, sql, params=()):
        self.statements.append(sql)
        found = [(1,)]
        if sql == tool_gateway.CALL:
            found = [tuple(self.row.values())]
            self.row.update(self.later)
        elif "FROM bookings" in sql:
            found = [(1,)] if self.booked else []
        elif "SELECT his_id FROM slots" in sql:
            found = [(500 + FREE.index(params[1]) + 10 * [r[0] for r in ROWS].index(params[0]),)]
        elif "knowledge_sections" in sql or "outreach" in sql:
            found = []
        return type("Rows", (), {"fetchone": lambda _: found[0] if found else None, "fetchall": lambda _: found})()


class GatewayTests(unittest.TestCase):
    def setUp(self):
        self.memory = memory_manager.initial()
        self.visits = [dict(VISIT)]
        self.free = list(FREE)
        for target, name, value in (
                (memory_manager, "load", lambda db, call: self.memory), (hospital_link, "connected", lambda: True),
                (hospital_link, "switched_off", lambda db: False), (doctor_choice, "catalogue", lambda db: ROWS),
                (waitlist, "choices", lambda db, clinic, day, period, limit: [
                    s for s in self.free if day in (None, s.date())]),
                (hospital_desk, "upcoming", lambda patient: self.visits),
                (hospital_desk, "clinic_of", lambda db, visit: ("h-mehta", "Ophthalmology", "Dr Arjun Mehta"))):
            self.enterContext(patch.object(target, name, value))
        self.enterContext(patch.dict(os.environ, SERVICE_TOKEN="test-service-token"))

    def scope(self, **changes):
        return Scope(**{"call": CALL_ID, "turn_id": str(uuid4()), "final": True, "text": "yes please",
                        "subject": self.memory["active"], "memory_revision": self.memory["revision"],
                        "verified_subject": self.memory["active"], **changes})

    def ask(self, name, arguments=None, db=None, **scope):
        return call(db or Canned(), self.scope(**scope), name, GOOD[name] if arguments is None else arguments)

    def refused(self, code, result):
        self.assertEqual(result, {"ok": False, "facts": {}, "source": {}, "error": code})

    def test_all_eight_categories_exist_and_no_argument_can_name_a_person(self):
        self.assertEqual({tool.category for tool in REGISTRY.values()},
                         {"scheduling", "records", "departments", "notifications", "knowledge", "emergency", "billing", "handoff"})
        self.assertEqual({tool.access for tool in REGISTRY.values()}, {"public", "verified", "proposal"})
        self.assertEqual({key for tool in REGISTRY.values() for key in tool.arguments},
                         {"department", "doctor", "day", "period", "after", "starts", "topic", "kind", "reason"})
        self.assertEqual(set(GOOD), set(REGISTRY))
        self.assertEqual({name for name, tool in REGISTRY.items() if tool.patient}, set(PATIENT_TOOLS))
        self.assertEqual(set(tool_gateway.MADE_BY.values()), {n for n, t in REGISTRY.items() if t.access == "proposal"})
        for tool in REGISTRY.values():
            self.assertTrue(tool.patient or tool.access != "verified")

    def test_the_gateway_has_no_write_and_does_not_import_main(self):
        source = Path(tool_gateway.__file__).read_text(encoding="utf-8")
        self.assertNotRegex(source, r"\b(?:INSERT INTO|DELETE FROM|TRUNCATE)\b|\bUPDATE \w+ SET\b|\"(?:POST|PUT|PATCH|DELETE)\"")
        self.assertNotRegex(source, r"(?m)^\s*(?:import|from) main\b")

    def test_unknown_tools_and_wrong_arguments_are_refused_before_the_database(self):
        db = Untouchable()
        for name in ("book", "waitlist.book", "find_slots ", "FIND_SLOTS", "__class__", "", None, 1, True, ["find_slots"], {}):
            self.refused("unknown_tool", call(db, self.scope(), name, {}))
        for name, good in GOOD.items():
            bad = [None, [], "", json.dumps(good), {**good, "patient_id": 7}, {**good, "authorized": True},
                   {**good, "access": "verified"}, {**good, 1: 1}]
            for key in good:
                bad.append({k: v for k, v in good.items() if k != key})
                for value in (None, True, False, 1, 1.5, [], {}, [good[key]], b"eye", "", " ", good[key] + "\n", good[key] + " ",
                              "x" * 101, "9876543210", "+919876543210", "http://example.test/", "7; DROP TABLE bookings",
                              "eye' OR '1'='1", "Asha Verma", "../patients/7", "any\x00"):
                    # A department's name can look like anything, so the catalogue is what refuses an unknown one.
                    if key != "department" or type(value) is not str or value in ("", "Asha Verma", "any\x00", good[key] + "\n"):
                        bad.append({**good, key: value})
            for arguments in bad:
                with self.subTest(tool=name, arguments=arguments):
                    self.refused("invalid_arguments", call(db, self.scope(), name, arguments))

    def test_dates_and_times_must_be_real_and_in_one_form(self):
        for key, values in {"day": ("2030-02-30", "20300107", "2030-W01-1", "07-01-2030", "tomorrow", "२०३०-०१-०७"),
                            "after": ("24:00", "17", "17:60", "17:00:00", "5pm"), "period": ("evening", "ANY"),
                            "doctor": ("h-shah;", "H-shah", "h-शाह", "h shah", "1", "x" * 65), "department": ("Eye", "x" * 101)}.items():
            for value in values:
                self.refused("invalid_arguments", call(Untouchable(), self.scope(), "find_slots", {**SLOTS, key: value}))
        for starts in ("2030-01-07", "2030-01-07 10:00", "2030-01-07T10:00:00", "2030-01-07T10:00Z", "2030-13-07T10:00", "any"):
            self.refused("invalid_arguments", call(Untouchable(), self.scope(), "propose_booking", {"doctor": "h-shah", "starts": starts}))
        for doctor in ("any", "shah", "h-", "h-nobody"):
            self.refused("unknown_doctor", self.ask("propose_booking", {**GOOD["propose_booking"], "doctor": doctor}))
        for name in ("9876543210", "eye'; drop table bookings; --", "http://example.test/", "eye ", " "):
            self.refused("unknown_department", self.ask("list_doctors", {"department": name}))

    def test_every_department_name_in_the_catalogue_can_be_asked_for(self):
        for name in ("Ear, Nose & Throat", "Women's Health", "Obstetrics/Gynaecology", "Dental (Children)", "Ward 5: Burns"):
            with patch.object(doctor_choice, "catalogue", lambda db: ROWS + [("h-bose", name, "Dr Rahul Bose", "new", "")]):
                self.assertEqual(self.ask("list_doctors", {"department": name.lower()})["facts"]["department"], name)
                self.assertTrue(self.ask("find_slots", {**SLOTS, "department": name.lower()})["ok"], name)

    def test_only_a_final_turn_with_words_can_use_a_tool(self):
        for name in REGISTRY:
            for final in (False, None, 1, "true"):
                self.refused("not_final", call(Untouchable(), self.scope(final=final), name, GOOD[name]))
            for text in ("", "  \n", "...", "?!", None):
                self.refused("no_speech", call(Untouchable(), self.scope(text=text), name, GOOD[name]))
        self.assertTrue(self.ask("find_slots", text="हाँ")["ok"])

    def test_three_reads_and_two_proposals_a_turn(self):
        scope = self.scope()
        for name in ("find_slots", "list_doctors", "my_details"):
            self.assertTrue(call(Canned(), scope, name, GOOD[name])["ok"])
        for name in ("find_slots", "my_details", "list_departments"):
            self.refused("read_limit", call(Untouchable(), scope, name, GOOD[name]))
        for name in ("propose_booking", "propose_booking"):
            self.assertTrue(call(Canned(), scope, name, GOOD[name])["ok"])
        for name in ("propose_booking", "propose_cancel"):
            self.refused("proposal_limit", call(Untouchable(), scope, name, GOOD[name]))
        for name in ("request_staff", "request_urgent_help"):
            self.assertTrue(call(Canned(), scope, name, GOOD[name])["ok"], name)

    def test_refused_calls_count_too(self):
        scope = self.scope()
        self.refused("invalid_arguments", call(Untouchable(), scope, "my_details", {"patient": 7}))
        self.refused("unknown_tool", call(Untouchable(), scope, "book", {}))
        self.refused("identity_disputed", call(Canned(disputed=True), scope, "my_details", {}))
        self.refused("read_limit", call(Untouchable(), scope, "my_details", {}))
        reads = []
        with patch.object(hospital_desk, "upcoming", lambda patient: reads.append(patient) or []):
            for _ in range(50):
                call(Canned(purpose="cancel", code=NOW + timedelta(minutes=2)), scope, "propose_cancel", {})
        self.assertEqual(len(reads), 2)

    def test_a_stale_view_of_the_conversation_is_refused(self):
        for name in REGISTRY:
            self.refused("stale_subject", self.ask(name, subject="s2"))
            self.refused("stale_memory", self.ask(name, memory_revision=9))

    def test_patient_tools_need_the_verified_patient_of_this_call(self):
        past = NOW - timedelta(seconds=1)
        for row, code in (({"disputed": True}, "identity_disputed"), ({"patient": None}, "verification_required"),
                          ({"linked": False}, "verification_required"), ({"fresh": None}, "verification_expired"),
                          ({"fresh": past}, "verification_expired"), ({"fresh": NOW}, "verification_expired"),
                          ({"fresh": past, "code": past}, "verification_expired"), ({"open": False}, "call_closed")):
            for name in PATIENT_TOOLS:
                with self.subTest(tool=name, code=code):
                    self.refused(code, self.ask(name, db=Canned(**row)))
        self.assertTrue(self.ask("my_details", db=Canned(fresh=None, code=NOW + timedelta(minutes=1)))["ok"])
        for name in ("find_slots", "request_staff", "request_urgent_help"):  # these need nobody's identity
            self.assertTrue(self.ask(name, db=Canned(patient=None, linked=False, disputed=True))["ok"])

    def test_the_verified_subject_must_always_be_named(self):
        self.assertEqual(list(self.memory["subjects"]), ["s1"])
        for name in PATIENT_TOOLS:  # one subject proves nothing: they may have been verified as somebody unmentioned
            self.refused("subject_unverified", self.ask(name, verified_subject=None))

    def test_a_second_person_in_the_call_does_not_inherit_the_verification(self):
        self.memory, _ = memory_manager.merge(self.memory, 1, [{"kind": "subject", "relation": "mother"}])
        self.assertEqual(self.memory["active"], "s2")
        for name in PATIENT_TOOLS:
            for bound in (None, "s1"):
                self.refused("subject_unverified", self.ask(name, verified_subject=bound))
        self.assertTrue(self.ask("propose_booking", verified_subject="s2")["ok"])

    def test_verification_is_looked_at_again_after_the_hospital_has_answered(self):
        for later in ({"disputed": True}, {"now": NOW + timedelta(minutes=5)}, {"patient": 8}, {"linked": False}):
            db = Canned()
            db.later = later
            result = self.ask("my_details", db=db)
            self.assertFalse(result["ok"])
            self.assertEqual(result["facts"], {})

    def test_a_change_needs_the_code_that_was_given_for_it(self):
        live = NOW + timedelta(minutes=1)
        for name, purpose in (("propose_cancel", "cancel"), ("propose_move", "reschedule"), ("report_status", "bill")):
            for row in ({"purpose": purpose}, {"purpose": purpose, "code": NOW}, {"purpose": "check", "code": live}):
                self.refused("code_required", self.ask(name, db=Canned(**row)))
        result = self.ask("propose_cancel", db=Canned(purpose="cancel", code=live))
        self.assertEqual(result["facts"]["expires_at"], events.stamp(live))  # never longer than the code
        self.assertEqual(result["facts"]["facts"]["current"]["starts"], "2030-01-05T09:30")

    def test_which_appointment_is_never_guessed(self):
        row = {"purpose": "cancel", "code": NOW + timedelta(minutes=1)}
        for visits, code in (([], "no_appointment"), ([{**VISIT, "starts": "2030-01-04T11:00:00"}], "no_appointment"),
                             ([VISIT, {**VISIT, "id": 72}], "staff_needed"), ([{**VISIT, "patient_id": 8}], "unavailable")):
            self.visits = visits
            self.refused(code, self.ask("propose_cancel", db=Canned(**row)))
        self.refused("unavailable", self.ask("my_details"))

    def test_slots_follow_the_request_and_promise_nothing(self):
        found = self.ask("find_slots")["facts"]
        self.assertEqual([s["starts"] for s in found["slots"]], ["2030-01-07T10:00", "2030-01-07T10:00", "2030-01-07T16:00"])
        self.assertIs(found["held"], False)
        found = self.ask("find_slots", {**SLOTS, "department": "ophthalmology", "doctor": "h-shah", "after": "15:00"})["facts"]
        self.assertEqual(found["slots"], [{"doctor": "h-shah", "name": "Dr Neha Shah", "department": "Ophthalmology",
                                           "starts": "2030-01-07T16:00"}])
        self.assertEqual(self.ask("find_slots", {**SLOTS, "day": "2030-01-09"})["facts"]["slots"], [])
        self.refused("unknown_department", self.ask("find_slots", {**SLOTS, "department": "cardiology"}))
        self.refused("unknown_doctor", self.ask("find_slots", {**SLOTS, "doctor": "h-rao"}))
        self.refused("slot_unavailable", self.ask("propose_booking", {"doctor": "h-shah", "starts": "2030-01-07T11:00"}))

    def test_a_digest_names_the_tool_target_slot_subject_and_expiry(self):
        def digest(name="propose_booking", arguments=None, scope=None, **row):
            result = call(Canned(**row), self.scope(**(scope or {})), name, arguments or GOOD["propose_booking"])
            self.assertTrue(result["ok"], result)
            return result["facts"]["digest"]
        first = digest()
        self.assertRegex(first, r"^[0-9a-f]{64}$")
        self.assertEqual(first, digest())
        move = {"purpose": "reschedule", "code": NOW + timedelta(minutes=1)}
        others = [digest(arguments={"doctor": "h-mehta", "starts": "2030-01-07T10:00"}), digest(patient=8),
                  digest(fresh=NOW + timedelta(minutes=1)),
                  digest(arguments={"doctor": "h-shah", "starts": "2030-01-07T16:00"}),
                  digest(scope={"call": str(uuid4())}), digest("propose_move", **move)]
        self.visits = [{**VISIT, "slot_id": 901}]  # the appointment itself was moved
        others.append(digest("propose_move", **move))
        self.memory, _ = memory_manager.merge(self.memory, 1, [{"kind": "subject", "relation": "mother"}])
        others.append(digest(scope={"verified_subject": "s2"}))
        self.assertEqual(len({first, *others}), len(others) + 1)

    def test_a_proposal_fits_the_offer_event(self):
        made = self.ask("propose_booking")["facts"]
        self.assertEqual(set(made), {"tool", "digest", "facts", "expires_at"})
        event = events.make("offer.made", CALL_ID, "api", turn_id=uuid4(), offer_id="o1", offer_revision=1, response_id="r1",
                            tool=made["tool"], digest=made["digest"], expires_at=made["expires_at"])
        self.assertEqual(event["payload"]["tool"], "book")

    def test_revalidation_accepts_only_the_same_live_proposal(self):
        made = self.ask("propose_booking")["facts"]

        def check(proposal=made, db=None, **scope):
            return revalidate(db or Canned(), self.scope(**scope), proposal)["error"]
        self.assertEqual(revalidate(Canned(), self.scope(reads=3), made), {"ok": True, "error": None})
        self.assertEqual(check(final=False), "not_final")
        self.assertEqual(check(memory_revision=4), "stale_memory")
        self.assertEqual(check(db=Canned(patient=8)), "proposal_changed")
        self.assertEqual(check(db=Canned(disputed=True)), "identity_disputed")
        late = NOW + timedelta(minutes=4)
        self.assertEqual(check(db=Canned(now=late)), "verification_expired")
        self.assertEqual(check(db=Canned(now=late, fresh=late + timedelta(minutes=1))), "proposal_expired")
        facts = made["facts"]
        for changed in ({"starts": "2030-01-07T16:00"}, {"doctor": "h-mehta"}, {"name": "Dr Arjun Mehta"}, {"held": True}):
            self.assertEqual(check({**made, "facts": {**facts, **changed}}), "proposal_changed")
        self.assertEqual(check({**made, "facts": {**facts, "starts": "x"}}), "invalid_arguments")
        for broken in (None, [], {}, {**made, "extra": 1}, {**made, "tool": "register"}, {**made, "tool": ["book"]},
                       {**made, "digest": True}, {**made, "expires_at": "9"}, {**made, "facts": None}):
            self.assertEqual(check(broken), "invalid_proposal")
        self.assertEqual(check({**made, "digest": "0" * 64}), "proposal_changed")
        self.assertEqual(check({**made, "expires_at": "2031-01-01T00:00:00.000000Z"}), "proposal_changed")
        self.assertEqual(check(db=Canned(now=NOW + timedelta(seconds=30))), None)
        self.free.remove(FREE[0])
        self.assertEqual(check(), "slot_unavailable")
        self.free = list(FREE)
        booked = Canned()
        booked.booked = True
        self.assertEqual(check(db=booked), "already_booked")

    def test_a_correction_ends_the_offer_and_a_detour_does_not(self):
        def said(*proposals):
            self.memory, _ = memory_manager.merge(self.memory, self.memory["turn"] + 1, list(proposals))

        def prefer(key, value):
            return {"kind": "prefer", "key": key, "value": value}

        def held():
            return revalidate(Canned(), self.scope(), made)["error"]
        said({"kind": "start", "goal": "book"}, prefer("department", "ophthalmology"), prefer("doctor", "h-shah"), prefer("day", "2030-01-07"))
        start = self.memory
        made = self.ask("propose_booking")["facts"]
        self.assertIsNone(held())
        said({"kind": "detour", "goal": "information"})
        self.assertIsNone(held())
        said({"kind": "resume"})
        self.assertIsNone(held())
        said(prefer("day", "2030-01-07"))  # said again, not changed
        self.assertIsNone(held())
        for change in (prefer("day", "2030-01-08"), prefer("doctor", "h-mehta"), prefer("department", "general medicine"),
                       prefer("period", "morning"), {"kind": "forget", "key": "day"}, {"kind": "withdraw"},
                       {"kind": "subject", "relation": "mother"}, {"kind": "forget", "key": "period"}, {"kind": "unsettle"}):
            self.memory = start
            said(change)
            self.assertEqual(held(), "proposal_changed", change)
        self.memory = start
        said({"kind": "start", "goal": "cancel"})
        self.assertEqual(held(), "different_task")
        self.memory, _ = memory_manager.merge(start, start["turn"] + 2, [])  # the turn between was lost
        self.assertEqual(held(), "proposal_changed")
        self.memory = start
        said(prefer("day", "2030-01-08"))
        said(prefer("day", "2030-01-07"))  # and back: the caller must hear the offer again
        self.assertEqual(held(), "proposal_changed")

    def test_staff_and_urgent_requests_are_only_proposed(self):
        for name, reason in (("request_staff", "caller_requested_staff"), ("request_urgent_help", "urgency_or_distress")):
            made = self.ask(name, db=Canned(patient=None, linked=False))["facts"]
            self.assertEqual((made["tool"], made["facts"]), (name, {"reason": reason}))
            self.assertTrue(events.CHECKS["code"](reason))

    def test_what_the_system_cannot_do_is_said_plainly(self):
        self.refused("not_supported", self.ask("on_duty"))
        self.refused("no_answer", self.ask("hospital_info"))
        with patch.object(hospital_link, "connected", lambda: False):
            for name in ("find_slots", "list_doctors", "my_details", "propose_booking"):
                self.refused("not_supported", self.ask(name))

    def test_errors_are_codes_and_quote_nothing(self):
        secret = "Asha Verma 9876543210"
        for error, code in ((RuntimeError(secret), "failed"), (KeyError(secret), "failed"),
                            (hospital_link.Unreachable(secret), "unavailable"), (hospital_link.Refused(secret), "unavailable"),
                            (hospital_link.Disabled(secret), "switched_off")):
            with patch.object(hospital_desk, "upcoming", side_effect=error), self.assertLogs(level="WARNING") as logs:
                tool_gateway.logging.warning("start")
                self.refused(code, self.ask("my_details"))
            self.assertNotIn("Asha", "".join(logs.output))

    def test_every_tool_runs_read_only(self):
        for name in REGISTRY:
            db = Canned()
            self.ask(name, db=db)
            self.assertEqual(db.statements[0], "SET TRANSACTION READ ONLY")


# ------------------------------------------------------------------ with PostgreSQL and the stand-in hospital

class HospitalToolTests(ConnectedCase):
    def setUp(self):
        super().setUp()
        self.person()

    def person(self, purpose="check"):
        """A new call whose caller has just given a matching date of birth."""
        self.phone = "98" + str(uuid4().int)[:8]
        self.patient = self.hospital.register("Asha Verma", "1985-04-02", self.phone)
        self.call = str(uuid4())
        self.db.execute("INSERT INTO calls(id,his_patient) VALUES (%s,%s)", (self.call, self.patient))
        self.db.execute("""INSERT INTO hospital_sessions(call_id,stage,purpose,patient,phone,name,born)
            VALUES (%s,'done',%s,%s,%s,'Asha Verma','1985-04-02')""", (self.call, purpose, self.patient, self.phone))
        audit.record(self.db, self.call, "hospital.lookup", matches=1)
        audit.record(self.db, self.call, "hospital.identified", purpose=purpose)
        return self.call, self.patient

    def session(self, values, call=None):
        self.db.execute(f"UPDATE hospital_sessions SET {values} WHERE call_id=%s", (call or self.call,))

    def identified(self, ago):
        """Put the identity check this long in the past."""
        self.db.execute("""UPDATE call_events SET at=clock_timestamp()-%s::interval
            WHERE call_id=%s AND kind='hospital.identified'""", (ago, self.call))

    def code(self, purpose, until="5 minutes"):
        self.session(f"purpose='{purpose}',code_digest='verified',code_until=clock_timestamp()+interval '{until}'")

    def scope(self, call=None, **changes):
        call = call or self.call
        with self.db.transaction():
            memory = memory_manager.load(self.db, call)
        return Scope(**{"call": call, "turn_id": str(uuid4()), "final": True, "text": "please check", "subject": memory["active"],
                        "memory_revision": memory["revision"], "verified_subject": memory["active"], **changes})

    def ask(self, name, arguments=None, db=None, call_id=None, **scope):
        result = call(db or self.db, self.scope(call_id, **scope), name, arguments or {})
        self.assertEqual(set(result), {"ok", "facts", "source", "error"})
        said = re.sub(r"[0-9a-f]{64}", "", json.dumps(result).lower())  # a digest can contain any digits by chance
        for private in ("asha", "verma", self.phone, "1985-04-02", str(2410000 + self.patient), '"patient', '"id"',
                        '"reference"', '"mrn"', '"phone"'):
            self.assertNotIn(private, said)
        return result

    def refused(self, code, result):
        self.assertEqual(result, {"ok": False, "facts": {}, "source": {}, "error": code})

    def slots(self, **changes):
        result = self.ask("find_slots", {**SLOTS, **changes})
        self.assertTrue(result["ok"], result)
        return result["facts"]["slots"]

    def choice(self, **changes):
        slot = self.slots(**changes)[0]
        return {"doctor": slot["doctor"], "starts": slot["starts"]}

    def his_slot(self, choice):
        return self.db.execute("SELECT his_id FROM slots WHERE clinic=%s AND starts=%s",
                               (choice["doctor"], choice["starts"])).fetchone()[0]

    def visit(self, patient=None, doctor=4):
        """An appointment made at the front desk with Dr Mehta (4), known to Vocura."""
        slot = next(s for s in self.hospital.slots.values() if s["status"] == "open" and s["doctor_id"] == doctor)
        made = self.hospital.make(slot["id"], patient or self.patient, "new", "front desk", None)
        hospital_link.step()
        return made

    def state(self):
        counts = [self.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in (
            "bookings", "booking_attempts", "events", "visit_messages", "handoffs", "answer_sources", "call_memory")]
        writes = [s for s in list(self.hospital.sources) if s[0] != "GET" and s[2] == "call"]
        session = self.db.execute("SELECT to_jsonb(h) FROM hospital_sessions h WHERE call_id=%s", (self.call,)).fetchone()
        return counts, writes, copy.deepcopy(self.hospital.appointments), session

    @contextlib.contextmanager
    def untouched(self):
        before = self.state()
        yield
        self.assertEqual(self.state(), before)

    def test_no_tool_changes_a_booking_a_session_or_the_hospital(self):
        self.visit()
        choice = self.choice()
        for name, good in GOOD.items():
            purpose = {"propose_move": "reschedule", "propose_cancel": "cancel", "report_status": "bill"}.get(name, "check")
            self.code(purpose)
            arguments = choice if name in ("propose_booking", "propose_move") else good
            with self.subTest(tool=name), self.untouched():
                error = {"on_duty": "not_supported", "report_status": "no_visit"}.get(name)
                self.assertEqual(self.ask(name, arguments)["error"], error)

    def test_partial_silent_and_injected_input_leaves_no_trace(self):
        choice = self.choice()
        with self.untouched():
            self.refused("not_final", self.ask("propose_booking", choice, final=False))
            self.refused("no_speech", self.ask("propose_booking", choice, text=" ... "))
            self.refused("unknown_tool", self.ask("waitlist.book", choice))
            for extra in ({"patient_id": 1}, {"confirmed": True}, {"access": "verified"}, {"sql": "DELETE FROM bookings"}):
                self.refused("invalid_arguments", self.ask("propose_booking", {**choice, **extra}))
            self.refused("invalid_arguments", self.ask("find_slots", {**SLOTS, "department": "eye'; DELETE FROM bookings; --"}))
            self.assertTrue(self.ask("hospital_info", {"topic": "parking"}, text="where do I park")["ok"])

    def test_a_tool_cannot_write_even_if_it_tries(self):
        def write(caller):
            caller.db.execute("INSERT INTO calls(id) VALUES (%s)", (uuid4(),))
            return {}, {}
        with patch.dict(REGISTRY, list_departments=Tool("departments", "public", {}, write)), self.assertLogs(level="WARNING"):
            before = self.db.execute("SELECT count(*) FROM calls").fetchone()
            self.refused("failed", self.ask("list_departments"))
            self.assertEqual(self.db.execute("SELECT count(*) FROM calls").fetchone(), before)

    def test_a_tool_leaves_the_turns_transaction_usable(self):
        with psycopg.connect() as db:
            made = uuid4()
            db.execute("INSERT INTO calls(id) VALUES (%s)", (made,))
            self.assertTrue(self.ask("my_details", db=db)["ok"])
            with patch.object(doctor_choice, "catalogue", lambda db: db.execute("SELECT nonsense")), self.assertLogs(level="WARNING"):
                self.refused("failed", self.ask("list_departments", db=db))
            db.execute("UPDATE calls SET paused=true WHERE id=%s", (made,))  # still open, and writable again
        self.assertTrue(self.db.execute("SELECT paused FROM calls WHERE id=%s", (made,)).fetchone()[0])

    def test_slots_are_the_hospitals_open_ones(self):
        opened = sorted((s["starts"], s["doctor_id"]) for s in self.hospital.slots.values()
                        if s["status"] == "open" and s["doctor_id"] in (3, 4))[:3]
        self.assertEqual(sorted(s["starts"] for s in self.slots()), sorted(f"{at:%Y-%m-%dT%H:%M}" for at, _ in opened))
        self.assertTrue(all(s["starts"].endswith("T16:00") for s in self.slots(after="15:00")))
        self.assertTrue(all(s["starts"][11:] < "12:00" for s in self.slots(period="morning")))
        self.assertEqual(self.slots(day="2020-01-01"), [])
        choice = self.choice()
        self.hospital.desk_book(self.his_slot(choice))
        hospital_link.step()
        self.assertNotIn(choice, [{"doctor": s["doctor"], "starts": s["starts"]} for s in self.slots()])
        self.refused("slot_unavailable", self.ask("propose_booking", choice))

    def test_the_directory_comes_from_the_hospital(self):
        self.assertEqual(self.ask("list_departments")["facts"]["departments"],
                         [{"department": "general", "name": "General Medicine"}, {"department": "eye", "name": "Ophthalmology"}])
        self.assertEqual(self.ask("list_doctors", {"department": "ophthalmology"})["facts"]["doctors"],
                         [{"doctor": "h-shah", "name": "Dr Neha Shah"}, {"doctor": "h-mehta", "name": "Dr Arjun Mehta"}])
        self.refused("unknown_department", self.ask("list_doctors", {"department": "cardiology"}))

    def test_an_unreachable_hospital_is_unavailable_never_a_guess(self):
        choice = self.choice()
        self.code("cancel")

        def down(request):
            raise httpx.ConnectError("down")
        with patch.object(hospital_link, "transport", httpx.MockTransport(down)):
            hospital_link.step()
            for name, arguments in (("find_slots", SLOTS), ("propose_booking", choice), ("my_details", {}), ("propose_cancel", {})):
                with self.subTest(tool=name):
                    self.refused("unavailable", self.ask(name, arguments))
            self.assertTrue(self.ask("request_staff", GOOD["request_staff"])["ok"])

    def test_a_hospital_that_switched_vocura_off(self):
        choice = self.choice()
        self.hospital.enabled = False
        hospital_link.step()
        for name, arguments in (("find_slots", SLOTS), ("propose_booking", choice), ("my_details", {})):
            self.refused("switched_off", self.ask(name, arguments))

    def test_another_patients_data_is_out_of_reach(self):
        other_call, other = self.call, self.patient
        self.visit(other)
        self.person()
        self.assertEqual(self.ask("my_details")["facts"]["upcoming"], 0)
        self.assertEqual(self.ask("my_details", call_id=other_call)["facts"]["upcoming"], 1)
        self.code("cancel")
        self.refused("no_appointment", self.ask("propose_cancel"))
        self.session(f"patient={other}")  # a session for one patient in a call verified for another
        self.refused("verification_required", self.ask("my_details"))
        self.refused("verification_required", self.ask("propose_cancel"))

    def test_verification_is_read_from_the_database_on_every_call(self):
        self.assertTrue(self.ask("my_details")["ok"])
        self.identified("3 minutes")
        self.refused("verification_expired", self.ask("my_details"))
        self.session("code_digest='verified',code_until=clock_timestamp()-interval '1 second'")
        self.refused("verification_expired", self.ask("my_details"))
        self.session("code_until=clock_timestamp()+interval '1 minute'")
        self.assertTrue(self.ask("my_details")["ok"])
        for stage in ("dob", "who", "code", "failed", "confirm_phone"):
            self.session(f"stage='{stage}'")
            self.refused("verification_required", self.ask("my_details"))
        self.session("stage='done'")
        self.db.execute("UPDATE calls SET identity_disputed=true WHERE id=%s", (self.call,))
        self.refused("identity_disputed", self.ask("my_details"))
        self.refused("identity_disputed", self.ask("propose_booking", self.choice()))
        self.db.execute("UPDATE calls SET identity_disputed=false,closed_at=now() WHERE id=%s", (self.call,))
        self.refused("call_closed", self.ask("list_departments"))

    def test_a_candidate_who_was_never_verified_is_nobody(self):
        """Withdrawing during the date of birth question leaves stage 'done' and the candidate's number behind."""
        self.db.execute("UPDATE calls SET his_patient=NULL WHERE id=%s", (self.call,))
        for name in ("my_details", "delivery_status"):
            self.refused("verification_required", self.ask(name))
        self.refused("verification_required", self.ask("propose_booking", self.choice()))

    def test_only_the_identity_check_itself_starts_the_clock(self):
        self.identified("4 minutes")
        hospital_desk.save(self.db, self.call, stage="done", purpose="check")  # any later request does this
        self.refused("verification_expired", self.ask("my_details"))
        self.refused("verification_expired", self.ask("propose_booking", self.choice()))
        self.db.execute("DELETE FROM call_events WHERE call_id=%s AND kind='hospital.identified'", (self.call,))
        self.refused("verification_required", self.ask("my_details"))

    def test_a_newer_unfinished_check_ends_the_older_one(self):
        """Also when it was withdrawn, which leaves stage 'done' and may leave the same patient."""
        for kind in ("hospital.lookup", "hospital.verification_failed"):
            self.person()
            self.assertTrue(self.ask("my_details")["ok"])
            audit.record(self.db, self.call, kind)
            for stage in ("dob", "done"):
                self.session(f"stage='{stage}',updated_at=clock_timestamp()")
                self.refused("verification_required", self.ask("my_details"))
            audit.record(self.db, self.call, "hospital.identified", purpose="check")
            self.assertTrue(self.ask("my_details")["ok"])

    def test_a_real_spoken_check_opens_the_tools_and_asking_again_does_not_renew_it(self):
        phone = "97" + str(uuid4().int)[:8]
        self.patient = self.hospital.register("Asha Verma", "1985-04-02", phone)
        self.phone = phone
        self.new_call(patient=False)
        self.turn("check my appointment")
        self.turn(" ".join(phone))
        self.turn("yes")
        self.refused("verification_required", self.ask("my_details"))
        self.turn("2 april 1985")
        self.assertTrue(self.ask("my_details")["ok"])
        self.identified("4 minutes")
        self.turn("check my appointment")
        self.refused("verification_expired", self.ask("my_details"))

    def test_verification_runs_out_inside_a_long_transaction(self):
        with psycopg.connect() as db:
            db.execute("SELECT now()")
            self.identified("179.7 seconds")
            time.sleep(0.6)
            self.assertTrue(db.execute("""SELECT now()<at+interval '3 minutes' FROM call_events WHERE call_id=%s
                AND kind='hospital.identified'""", (self.call,)).fetchone()[0])  # now() would still have accepted it
            self.refused("verification_expired", self.ask("my_details", db=db))

    def test_a_relative_needs_their_own_verification(self):
        memory, _ = memory_manager.merge(memory_manager.initial(), 1, [{"kind": "subject", "relation": "mother"}])
        old = self.scope()
        memory_manager.save(self.db, self.call, memory)
        self.refused("stale_subject", call(self.db, old, "my_details", {}))
        for bound in (None, "s1"):
            self.refused("subject_unverified", self.ask("my_details", verified_subject=bound))
            self.refused("subject_unverified", self.ask("propose_booking", self.choice(), verified_subject=bound))
        self.assertTrue(self.ask("my_details", verified_subject=memory["active"])["ok"])

    def test_message_status_is_the_patients_own(self):
        self.refused("invalid_arguments", self.ask("delivery_status", {"patient": self.patient}))
        self.assertEqual(self.ask("delivery_status")["facts"], {"messages": []})
        other = self.hospital.register("Other Person", "1970-01-01", "9000000001")
        for number, (patient, kind, delivery) in enumerate(((self.patient, "reminder", "queued at hospital"),
                                                            (other, "missed-visit", "delivered"))):
            self.db.execute("""INSERT INTO outreach(kind,appointment,reference,patient,patient_name,mrn,language,visit_at,doctor,
                department,body,status,delivery,decided_at) VALUES (%s,%s,'APT-T',%s,'Asha Verma','2410000','en',
                now()+interval '1 day','Dr Neha Shah','Ophthalmology','Private text','sent',%s,now())""",
                            (kind, 900000 + self.patient * 10 + number, patient, delivery))
        self.assertEqual(self.ask("delivery_status")["facts"],
                         {"messages": [{"kind": "reminder", "status": "queued at hospital"}]})

    def test_bill_and_report_status_without_amounts_or_test_names(self):
        appointment = {"patient_id": self.patient, "starts": "2026-01-05T10:00:00"}
        visit = {"appointment": appointment, "bill": {"amount": 500, "status": "payment due"},
                 "lab": [{"test": "Lipid profile", "status": "processing"}]}
        ask_hospital = hospital_link.request

        def answer(method, path, key=None, **kwargs):
            return [visit] if path.endswith("/visits") else ask_hospital(method, path, key, **kwargs)
        with patch.object(hospital_link, "request", answer):
            self.refused("code_required", self.ask("report_status", {"kind": "bill"}))
            self.code("bill")
            self.refused("code_required", self.ask("report_status", {"kind": "report"}))
            self.assertEqual(self.ask("report_status", {"kind": "bill"})["facts"],
                             {"kind": "bill", "visit_day": "2026-01-05", "statuses": ["payment due"]})
            self.code("report")
            self.assertEqual(self.ask("report_status", {"kind": "report"})["facts"]["statuses"], ["processing"])
            appointment["patient_id"] += 1
            self.refused("unavailable", self.ask("report_status", {"kind": "report"}))

    def test_moving_and_cancelling_are_proposed_for_the_one_appointment(self):
        self.visit()
        choice = self.choice(doctor="h-shah")
        self.refused("code_required", self.ask("propose_move", choice))
        self.code("reschedule")
        with self.untouched():
            moved = self.ask("propose_move", choice)["facts"]
            self.assertEqual((moved["tool"], moved["facts"]["doctor"], moved["facts"]["current"]["doctor"]),
                             ("move", "h-shah", "h-mehta"))
            self.assertEqual(revalidate(self.db, self.scope(), moved)["error"], None)
            self.refused("different_department", self.ask("propose_move", self.choice(department="general")))
            self.refused("code_required", self.ask("propose_cancel"))
        self.code("cancel")
        with self.untouched():
            cancelled = self.ask("propose_cancel")["facts"]
            self.assertEqual(revalidate(self.db, self.scope(), cancelled)["error"], None)
        self.session("code_until=clock_timestamp()")
        self.assertEqual(revalidate(self.db, self.scope(), cancelled)["error"], "code_required")
        self.code("cancel")
        self.visit()
        self.assertEqual(revalidate(self.db, self.scope(), cancelled)["error"], "staff_needed")

    def test_a_correction_saved_after_the_offer_ends_it(self):
        def said(*proposals):
            with self.db.transaction():
                memory = memory_manager.load(self.db, self.call)
                memory, _ = memory_manager.merge(memory, memory["turn"] + 1, list(proposals))
                memory_manager.save(self.db, self.call, memory)
        choice = self.choice()
        said({"kind": "start", "goal": "book"}, {"kind": "prefer", "key": "day", "value": choice["starts"][:10]})
        made = self.ask("propose_booking", choice)["facts"]
        said({"kind": "detour", "goal": "information"})
        self.assertIsNone(revalidate(self.db, self.scope(), made)["error"])
        self.assertEqual(revalidate(self.db, self.scope(), {**made, "expires_at": "2099-01-01T00:00:00.000000Z"})["error"],
                         "proposal_changed")
        said({"kind": "prefer", "key": "day", "value": "2030-01-08"})
        self.assertEqual(revalidate(self.db, self.scope(), made)["error"], "proposal_changed")

    def race(self, callers):
        people = [self.person() for _ in range(callers)]
        choice = self.choice()
        slot, when = self.his_slot(choice), datetime.fromisoformat(choice["starts"])
        with self.untouched():
            offers = {who: self.ask("propose_booking", choice, call_id=who) for who, _ in people}
        self.assertTrue(all(offer["ok"] for offer in offers.values()), offers)  # an offer holds nothing
        self.assertEqual(len({offer["facts"]["digest"] for offer in offers.values()}), callers)
        ops, together = {who: uuid4() for who, _ in people}, threading.Barrier(callers)

        def confirm(who):
            with psycopg.connect() as db:
                db.execute("SELECT 1 FROM calls WHERE id=%s FOR UPDATE", (who,))
                valid = revalidate(db, self.scopes[who], offers[who]["facts"])
                together.wait(30)
                facts = offers[who]["facts"]["facts"]
                return valid, waitlist.book(db, who, datetime.fromisoformat(facts["starts"]), op=ops[who], call=who,
                                            clinic=facts["doctor"])
        self.scopes = {who: self.scope(who, text="yes confirm") for who, _ in people}
        with ThreadPoolExecutor(callers) as pool:
            answers = dict(zip(ops, pool.map(confirm, ops)))
        self.assertTrue(all(valid["ok"] for valid, _ in answers.values()), answers)  # so only the writer decided the race
        winners = [who for who, (_, reference) in answers.items() if reference]
        self.assertEqual(len(winners), 1, answers)
        winner, reference = winners[0], answers[winners[0]][1]

        made = [(number, a) for number, a in self.hospital.appointments.items() if a["slot_id"] == slot and a["status"] == "booked"]
        self.assertEqual(len(made), 1)
        number, appointment = made[0]
        self.assertEqual((appointment["patient_id"], appointment["key"]), (dict(people)[winner], str(ops[winner])))
        local = self.db.execute("""SELECT b.ref,b.call_id::text,b.clinic,b.starts,b.his_appointment,c.his_doctor FROM bookings b
            JOIN clinics c ON c.id=b.clinic WHERE b.call_id=ANY(%s::uuid[]) OR (b.clinic=%s AND b.starts=%s)""",
                                (list(ops), choice["doctor"], when)).fetchall()
        view = self.hospital.view(number)
        self.assertEqual(local, [(reference, winner, choice["doctor"], when, number, view["doctor_id"])])
        self.assertEqual(view["starts"], when.isoformat())
        attempts = self.db.execute("""SELECT status,ref FROM booking_attempts WHERE call_id=ANY(%s::uuid[])
            ORDER BY status DESC""", (list(ops),)).fetchall()
        self.assertEqual(attempts, [("succeeded", reference)] + [("failed", None)] * (callers - 1))
        for who in ops:
            self.assertEqual(revalidate(self.db, self.scopes[who], offers[who]["facts"])["error"],
                             "already_booked" if who == winner else "slot_unavailable")

    def test_two_confirmations_of_one_slot(self):
        self.race(2)

    def test_eight_confirmations_of_one_slot(self):
        self.race(8)


if __name__ == "__main__":
    unittest.main()
