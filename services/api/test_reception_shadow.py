"""Shadow mode: the new reducer watches real legacy turns, and legacy must not notice."""
import ast
import functools
import os
import re
import socket
import subprocess
import sys
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import httpx
import psycopg

import hospital_link
import main
import reception
import retention
from reception import orchestrator, recovery
from test_hospital_link import SERVICE, ConnectedCase

TABLES = ("call_runtime", "reception_events", "shadow_checks", "call_memory", "conversation_subjects")
NONE = [0] * len(TABLES)
ASK = "eye clinic tomorrow morning earliest"


class SettingsTests(unittest.TestCase):
    def test_only_a_known_engine_can_start(self):
        for value in ("legacy", "shadow", "event"):
            with patch.dict(os.environ, V2S_ENGINE=value):
                self.assertEqual(orchestrator.engine(), value)
        for value in ("nonsense", ""):
            with patch.dict(os.environ, V2S_ENGINE=value), self.assertRaisesRegex(SystemExit, "V2S_ENGINE"):
                orchestrator.engine()
        with patch.dict(os.environ):
            os.environ.pop("V2S_ENGINE", None)
            self.assertEqual(orchestrator.engine(), "legacy")

    def test_the_setting_is_checked_as_it_is_read(self):
        for value, code in (("shadow", 0), ("event", 0), ("nonsense", 1)):
            done = subprocess.run([sys.executable, "-B", "-c", "import reception.orchestrator"], capture_output=True,
                                  text=True, env={**os.environ, "V2S_ENGINE": value}, cwd=Path(main.__file__).parent)
            self.assertEqual(done.returncode, code, done.stderr)

    def test_the_settings_hash_changes_with_a_setting_and_shows_none(self):
        with patch.dict(os.environ, V2S_LLM_MODEL="first"):
            first = orchestrator.config_revision()
            self.assertEqual(first, orchestrator.config_revision())
        with patch.dict(os.environ, V2S_LLM_MODEL="second"):
            self.assertNotEqual(first, orchestrator.config_revision())
        self.assertRegex(first, r"^[0-9a-f]{12}$")

    def test_reasons_become_codes(self):
        for reason, code in (("Urgency or distress", "urgency_or_distress"), ("", "unspecified"), (None, "unspecified"),
                             ("Possible urgent warning in unclear speech. Verify with caller",
                              "possible_urgent_warning_in_unclear_speec")):
            self.assertEqual(orchestrator.slug(reason), code)


class IsolationTests(unittest.TestCase):
    sources = sorted(Path(reception.__file__).parent.glob("*.py"))
    # In the standard library, but they reach outside the process or hide an import.
    REFUSED = {"socket", "ssl", "http", "urllib", "ftplib", "smtplib", "subprocess", "asyncio", "socketserver",
               "multiprocessing", "importlib", "runpy", "ctypes", "webbrowser", "xmlrpc"}

    def test_the_package_imports_only_the_standard_library_psycopg_and_itself(self):
        self.assertIn("orchestrator.py", [path.name for path in self.sources])
        allowed = (set(sys.stdlib_module_names) - self.REFUSED) | {"psycopg", "reception"}
        readers = {"extract.py", "context_builder.py", "tool_gateway.py", "answer.py"}  # wrap legacy code, checked by their own tests
        for path in self.sources:
            if path.name in readers:
                continue
            outside = {"control_stream.py": {"asyncio", "starlette"}}.get(path.name, set())  # the open event stream of a worker
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                names = ([alias.name for alias in node.names] if isinstance(node, ast.Import)
                         else [node.module] if isinstance(node, ast.ImportFrom) and not node.level else [])
                for name in names:
                    self.assertIn(name.split(".")[0], allowed | outside, path.name)
                if isinstance(node, ast.Name):
                    self.assertNotIn(node.id, {"__import__", "exec", "eval"}, path.name)

    def test_the_package_writes_only_its_own_tables(self):
        written = {table for path in self.sources if path.name != "control_stream.py" for table in re.findall(
            r"\b(?:INSERT INTO|DELETE FROM|UPDATE|TRUNCATE)\s+(\w+)", path.read_text(encoding="utf-8"))}
        self.assertEqual(written - {"SET"}, set(TABLES))  # SET: ON CONFLICT DO UPDATE SET
        stream = (self.sources[0].parent / "control_stream.py").read_text(encoding="utf-8")
        self.assertLessEqual(set(re.findall(r"\b(?:INSERT INTO|DELETE FROM|UPDATE|TRUNCATE)\s+(\w+)", stream)) - {"SET"},
                             {"control_outbox"})


NOT_WIRED = ("Shadow mode (reception/orchestrator.py) is not connected to main.py in this version (docs/MERGE-2.0-PLUS.md). "
             "These tests run again once main.EVENT_DESK exists.")


class ShadowCase(ConnectedCase):
    def setUp(self):
        if not hasattr(main, "EVENT_DESK"):
            self.skipTest(NOT_WIRED)
        super().setUp()
        self.db.execute("TRUNCATE " + ", ".join(TABLES))
        self.enterContext(patch.object(orchestrator, "ENGINE", "shadow"))
        self.enterContext(patch.object(orchestrator, "LIMIT", 30))  # a busy test machine must not drop observations

    def rows(self, table):
        return self.db.execute(f"SELECT count(*) FROM {table} WHERE call_id=%s", (self.call,)).fetchone()[0]

    def state(self):
        return self.db.execute("SELECT state FROM call_runtime WHERE call_id=%s", (self.call,)).fetchone()[0]

    def events(self, kind=None):
        found = self.db.execute("SELECT event,effects FROM reception_events WHERE call_id=%s ORDER BY revision",
                                (self.call,)).fetchall()
        return [(event, effects) for event, effects in found if kind in (None, event["kind"])]

    def kinds(self, key):
        return [event["kind"] for event, _ in self.events() if event["turn_id"] == str(key)]

    def checks(self, key):
        found = self.db.execute("SELECT checks FROM shadow_checks WHERE turn_id=%s", (key,)).fetchone()[0]
        return {c["check"]: (c["legacy"], c["v2s"], c["same"]) for c in found}

    def played(self, key, spoken=True, **fields):
        if spoken:
            fields = {"played_ms": 2000, **fields}
        answer = self.client.post(f"/internal/calls/{self.call}/timing", headers=SERVICE,
                                  json={"turn_id": str(key), "spoken": spoken, **fields})
        self.assertEqual(answer.status_code, 204, answer.text)

    def say(self, text):
        key = uuid4()
        return key, self.turn(text, key)

    def offer(self, heard=True):
        self.new_call()
        key, reply = self.say(ASK)
        self.assertIn("yes confirm to book", reply)
        if heard:
            self.played(key)
        return key

    def booked(self):
        return self.db.execute("SELECT count(*) FROM bookings WHERE call_id=%s", (self.call,)).fetchone()[0]

    def assert_rebuilds(self):
        with psycopg.connect() as db:
            self.assertEqual(recovery.rebuild(db, self.call), self.state())


class LegacyTests(ShadowCase):
    def outcome(self):
        """What legacy said and stored for this call, without ids and times."""
        read = lambda query: self.db.execute(query, (self.call,)).fetchall()
        return (read("SELECT reply,said FROM turns WHERE call_id=%s ORDER BY at"),
                read("SELECT kind,status,slot,error FROM booking_attempts WHERE call_id=%s"),
                read("SELECT clinic,starts,visit_type FROM bookings WHERE call_id=%s"),
                read("SELECT kind FROM call_events WHERE call_id=%s ORDER BY seq"),
                read("SELECT offered,paused,clinic FROM calls WHERE id=%s"),
                read("SELECT reason FROM handoffs WHERE call_id=%s"))

    def conversation(self):
        key = self.offer()
        replies = [self.turn("yes book it"), self.turn("where can I park?")]
        self.client.post(f"/internal/calls/{self.call}/timing", headers=SERVICE, json={"turn_id": str(key)})
        return replies, self.outcome()

    def free_the_slot(self):
        appointment = self.db.execute("SELECT his_appointment FROM bookings WHERE call_id=%s", (self.call,)).fetchone()[0]
        self.db.execute("DELETE FROM day_requests WHERE call_id=%s", (self.call,))
        self.db.execute("UPDATE bookings SET starts=NULL,cancelled_at=now() WHERE call_id=%s", (self.call,))
        self.hospital.appointments[appointment]["status"] = "cancelled"
        self.hospital.set_slot(self.hospital.appointments[appointment]["slot_id"], "open")
        hospital_link.step(full=True)

    def test_a_shadow_call_sounds_and_stores_the_same_as_a_legacy_call(self):
        with patch.object(orchestrator, "ENGINE", "legacy"):
            legacy = self.conversation()
        self.assertEqual([self.rows(table) for table in TABLES], NONE)
        self.free_the_slot()
        self.assertEqual(self.conversation(), legacy)
        self.assertEqual(self.rows("shadow_checks"), 3)

    def test_the_legacy_engine_does_no_extra_work(self):
        with patch.object(orchestrator, "ENGINE", "legacy"), patch.object(orchestrator, "psycopg") as database, \
                patch.object(orchestrator, "recovery") as store:
            self.offer()
            self.turn("yes book it")
        self.assertEqual((database.mock_calls, store.mock_calls), ([], []))
        self.assertEqual([self.rows(table) for table in TABLES], NONE)
        self.assertEqual(self.booked(), 1)

    def test_a_call_that_began_as_legacy_stays_legacy(self):
        with patch.object(orchestrator, "ENGINE", "legacy"):
            self.offer()
        self.turn("yes book it")
        self.assertEqual([self.rows(table) for table in TABLES], NONE)

    def test_a_shadow_failure_never_reaches_the_caller(self):
        self.offer()
        with patch.object(recovery, "load", side_effect=RuntimeError("Asha Verma")), self.assertLogs(level="WARNING") as logs:
            key, reply = self.say("yes book it")
            self.played(key)
        self.assertIn("appointment is confirmed", reply)
        self.assertEqual(self.booked(), 1)
        self.assertIn("Shadow observe not recorded (RuntimeError)", " ".join(logs.output))
        self.assertNotIn("Asha", " ".join(logs.output))

    def test_a_stuck_observation_is_dropped_before_the_caller_notices(self):
        self.offer()
        with patch.object(orchestrator, "LIMIT", 0.3), psycopg.connect() as other:
            other.execute("SELECT 1 FROM call_runtime WHERE call_id=%s FOR UPDATE", (self.call,))
            began = time.monotonic()
            with self.assertLogs(level="WARNING") as logs:
                key, reply = self.say("yes book it")
            self.assertLess(time.monotonic() - began, 5)
        self.assertIn("appointment is confirmed", reply)
        self.assertIn("Shadow observe not recorded (QueryCanceled)", " ".join(logs.output))
        self.assertEqual(self.kinds(key), [])

    def test_the_time_limit_covers_the_whole_observation(self):
        slow = lambda db: [db.execute("SELECT pg_sleep(0.2)") for _ in range(20)]
        with patch.object(orchestrator, "LIMIT", 0.5), self.assertLogs(level="WARNING"):
            began = time.monotonic()
            orchestrator._shadow(functools.wraps(orchestrator.observe)(slow))()
        self.assertLess(time.monotonic() - began, 2)

    def test_a_busy_shadow_is_skipped_at_once(self):
        with patch.object(orchestrator, "_slots", threading.BoundedSemaphore(1)) as slots, self.assertLogs(level="WARNING"):
            slots.acquire()
            began = time.monotonic()
            orchestrator.closed(uuid4(), "caller_ended")
        self.assertLess(time.monotonic() - began, 0.5)

    def test_admission_does_not_wait_for_a_locked_table(self):
        with psycopg.connect() as other:
            other.execute("LOCK TABLE call_runtime IN ACCESS EXCLUSIVE MODE")
            with self.assertLogs(level="WARNING") as logs:
                self.new_call()
        self.assertIn("Shadow pin not recorded (LockNotAvailable)", " ".join(logs.output))

    def test_a_missing_table_does_not_stop_a_call(self):
        self.db.execute("ALTER TABLE call_runtime RENAME TO call_runtime_away")
        try:
            with self.assertLogs(level="WARNING") as logs:
                self.offer()
                self.assertIn("appointment is confirmed", self.turn("yes book it"))
        finally:
            self.db.execute("ALTER TABLE call_runtime_away RENAME TO call_runtime")
        self.assertIn("Shadow pin not recorded", " ".join(logs.output))
        self.assertEqual(self.booked(), 1)


class BookingTests(ShadowCase):
    def test_a_yes_after_a_heard_offer_is_one_accepted_operation(self):
        offered = self.offer()
        self.assertEqual(self.kinds(offered), ["turn.submitted", "response.approved", "offer.made", "playback.completed"])
        self.assertEqual(self.checks(offered)["offer"], ("book", "book", True))
        key, _ = self.say("yes book it")
        self.assertEqual(self.kinds(key), ["turn.submitted", "tool.proposed", "operation.reconciled", "response.approved"])
        state = self.state()
        self.assertEqual(list(state["operations"]), [str(key)])
        self.assertEqual((state["operations"][str(key)]["tool"], state["operations"][str(key)]["status"]), ("book", "confirmed"))
        self.assertTrue(state["responses"][f"r:{key}"]["protected"])
        self.assertEqual(self.checks(key), {"operation": ("confirmed", "accepted", True), "staff": ("none", "none", True),
                                            "offer": ("none", "none", True)})
        self.assert_rebuilds()

    def test_a_yes_to_an_offer_that_was_not_heard_is_a_recorded_difference(self):
        for receipt in (None, {"interrupted": True}, {"spoken": False}, {"played_ms": None}):
            with self.subTest(receipt=receipt):
                self.db.execute("TRUNCATE " + ", ".join(TABLES))
                offered = self.offer(heard=False)
                if receipt:
                    self.played(offered, **receipt)
                key, reply = self.say("yes book it")
                self.assertIn("appointment is confirmed", reply)
                self.assertEqual(self.checks(key)["operation"], ("confirmed", "offer_unheard", False))
                self.assertEqual(self.state()["operations"], {})
                with psycopg.connect() as db:
                    found = orchestrator.report(db)
                self.assertEqual((found["turns"], found["missed"], found["checks"]["operation"]), (2, 0, {"same": 0, "different": 1}))
                self.assertIn({"check": "operation", "legacy": "confirmed", "v2s": "offer_unheard", "count": 1},
                              found["differences"])

    def test_reading_the_offer_out_again_needs_the_new_reply_to_be_heard(self):
        first = self.offer()
        again, reply = self.say("repeat")
        self.assertIn("yes confirm to book", reply)
        offer = self.state()["offer"]
        self.assertEqual((offer["offer_id"], offer["offer_revision"], offer["response_id"]), ("offer:book", 2, f"r:{again}"))
        self.assertNotEqual(first, again)
        self.played(again)
        key, _ = self.say("yes book it")
        self.assertEqual(self.checks(key)["operation"], ("confirmed", "accepted", True))

    def test_a_declined_offer_is_cleared(self):
        self.offer()
        key, _ = self.say("no")
        self.assertEqual(self.checks(key)["offer"], ("none", "none", True))
        self.assertEqual(self.kinds(key).count("offer.cleared"), 1)

    def test_a_slot_taken_meanwhile_is_a_rejected_operation(self):
        self.offer()
        self.hospital.desk_book(self.offered()[2])
        key, _ = self.say("yes book it")
        self.assertEqual(self.checks(key)["operation"], ("rejected", "accepted", True))
        self.assertEqual(self.state()["operations"][str(key)]["status"], "rejected")

    def test_a_turn_delivered_again_adds_nothing(self):
        offered = self.offer()
        key, reply = self.say("yes book it")
        self.played(key)
        before = self.events(), self.state(), [self.rows(table) for table in TABLES]
        self.assertEqual(self.turn("yes book it", key), reply)
        self.played(key, interrupted=True)
        self.turn(ASK, offered)
        self.assertEqual((self.events(), self.state(), [self.rows(table) for table in TABLES]), before)

    def lose_the_answer(self):
        self.offer()
        key = uuid4()
        self.hospital.timeout_after_write = True
        try:
            lost = self.client.post("/internal/turn", headers=SERVICE,
                                    json={"call_id": self.call, "turn_id": str(key), "text": "yes book it"})
        finally:
            self.hospital.timeout_after_write = False
        self.assertEqual(lost.status_code, 503)
        self.assertEqual(self.state()["operations"][str(key)]["status"], "unknown")
        self.assertEqual(self.checks(key)["operation"], ("unknown", "accepted", True))
        return key

    def test_a_lost_booking_is_unknown_and_then_confirmed(self):
        settle = {"delivered again": lambda key: self.turn("yes book it", key),
                  "looked up": lambda key: self.client.get(f"/internal/calls/{self.call}/outcome", headers=SERVICE,
                                                           params={"turn_id": str(key)}).raise_for_status()}
        for name, again in settle.items():
            with self.subTest(name):
                key = self.lose_the_answer()
                again(key)
                again(key)
                self.assertEqual(self.booked(), 1)
                self.assertEqual(self.state()["operations"][str(key)]["status"], "confirmed")
                self.assertEqual([event["payload"]["outcome"] for event, _ in self.events("operation.reconciled")],
                                 ["unknown", "confirmed"])
                self.assertEqual(self.checks(key)["operation"], ("confirmed", "accepted", True))
                self.assert_rebuilds()

    def test_moving_and_cancelling_a_visit(self):
        for ask, prompt, done, tool in (("change my doctor", "yes to move it", "moved to", "move"),
                                        ("cancel my appointment", "Shall I cancel", "is cancelled", "cancel")):
            with self.subTest(tool):
                self.new_call()
                self.turn("Dr Shah")
                self.turn("yes")
                self.assertEqual(self.booked(), 1)
                self.assertIn("six digit code", self.turn(ask))
                offered, reply = self.say(re.search(r"\d{6}", self.hospital.code_message()["body"])[0])
                if prompt not in reply:
                    offered, reply = self.say("Dr Arjun Mehta")
                self.assertIn(prompt, reply)
                self.assertEqual(self.state()["offer"]["offer_id"], "offer:" + tool)
                self.played(offered)
                key, reply = self.say("yes")
                self.assertIn(done, reply)
                self.assertEqual(self.checks(key)["operation"], ("confirmed", "accepted", True))
                self.assertEqual(self.state()["operations"][str(key)]["tool"], tool)
                self.assert_rebuilds()


class CallTests(ShadowCase):
    def test_an_urgent_turn_maps_to_an_urgent_request(self):
        self.offer()
        key, _ = self.say("I have chest pain")
        self.assertEqual(self.kinds(key), ["turn.submitted", "safety.urgent", "response.approved"])
        staff = self.state()["staff"]
        self.assertEqual((staff["phase"], staff["urgent"], staff["reason"]), ("requested", True, "urgency_or_distress"))
        self.assertTrue(self.state()["responses"][f"r:{key}"]["protected"])
        self.assertEqual(self.checks(key)["staff"], ("urgent", "urgent", True))
        again, _ = self.say("hello")
        self.assertNotIn("safety.urgent", self.kinds(again))

    def test_a_request_for_staff_is_not_urgent(self):
        self.new_call()
        key, _ = self.say("speak to staff")
        self.assertIn("staff.requested", self.kinds(key))
        self.assertEqual(self.checks(key)["staff"], ("open", "open", True))

    def test_closing_a_call_is_recorded_once(self):
        made = self.client.post("/api/calls", json={"language": "en-IN"}).json()
        self.call = made["call"]
        for _ in range(2):
            self.client.post(f"/api/calls/{self.call}/end", json={"secret": made["close_secret"]}).raise_for_status()
        self.assertEqual([event["payload"]["reason"] for event, _ in self.events("call.closed")], ["caller_ended"])
        self.assertEqual(self.db.execute("SELECT lifecycle FROM call_runtime WHERE call_id=%s", (self.call,)).fetchone()[0],
                         "closed")

    def unobserved(self, *texts):
        """Legacy turns whose observation is left to the test."""
        with patch.object(orchestrator, "observe"):
            return [SimpleNamespace(call_id=self.call, turn_id=self.say(text)[0], typed=False, interrupted=False,
                                    text=text)
                    for text in texts]

    def test_two_observations_of_one_call_take_turns(self):
        self.new_call()
        turns = self.unobserved("where can I park?", "what are the visiting hours?")
        together = threading.Barrier(2)

        def observe(turn):
            together.wait(5)
            orchestrator.observe(turn)
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(observe, turns))
        state = self.state()
        self.assertEqual(set(state["turns"]), {str(turn.turn_id) for turn in turns})
        self.assertEqual(sorted(turn["order"] for turn in state["turns"].values()), [1, 2])
        self.assertEqual([row[0] for row in self.db.execute(
            "SELECT revision FROM reception_events WHERE call_id=%s ORDER BY 1", (self.call,))],
                         list(range(1, state["revision"] + 1)))
        self.assert_rebuilds()

    def test_an_observation_needs_no_network(self):
        self.offer()
        turn, = self.unobserved("yes book it")

        class NoSocket(socket.socket):
            def __init__(self, *args, **kwargs):
                raise OSError("network")
        with patch.object(socket, "socket", NoSocket), patch.object(httpx.Client, "send", side_effect=httpx.ConnectError("network")), \
                patch.object(httpx.AsyncClient, "send", side_effect=httpx.ConnectError("network")), \
                patch.object(hospital_link, "send", side_effect=hospital_link.Unreachable("network")):
            orchestrator.observe(turn)
        self.assertEqual(self.checks(turn.turn_id)["operation"], ("confirmed", "accepted", True))

    def test_no_words_or_identity_are_stored(self):  # a department, a day and times are kept as preferences
        phone = "98" + str(uuid4().int)[:8]
        self.hospital.register("Asha Verma", "1985-04-02", phone)
        self.new_call(patient=False)
        said = [ASK, " ".join(phone), "yes", "2 april 1985", "my name is Asha Verma", "I have chest pain"]
        keys = [self.say(text) for text in said]
        for key, _ in keys:
            self.played(key)
        self.assertEqual(self.rows("shadow_checks"), len(said))
        stored = " ".join(str(row) for table in TABLES for row in self.db.execute(
            f"SELECT to_jsonb(x)::text FROM {table} x WHERE call_id=%s", (self.call,)))
        for private in ("asha", "verma", "april", "1985-04", phone, "chest", "eye clinic", "dr "):
            self.assertNotIn(private, stored.lower())
        for _, reply in keys:
            self.assertNotIn(reply, stored)

    def test_old_rows_are_deleted(self):
        self.offer()
        old = self.call
        self.offer()
        self.db.execute("UPDATE reception_events SET at=now()-interval '31 days' WHERE call_id=%s", (old,))
        self.db.execute("UPDATE shadow_checks SET at=now()-interval '31 days' WHERE call_id=%s", (old,))
        self.db.execute("UPDATE call_runtime SET updated_at=now()-interval '31 days' WHERE call_id=%s", (old,))
        self.db.execute("UPDATE call_memory SET updated_at=now()-interval '31 days' WHERE call_id=%s", (old,))
        with psycopg.connect() as db:
            retention.sweep(db, 30)
        self.assertTrue(all(self.rows(table) for table in TABLES))
        self.call = old
        self.assertEqual([self.rows(table) for table in TABLES], NONE)


if __name__ == "__main__":
    unittest.main()
