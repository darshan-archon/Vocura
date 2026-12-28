import itertools
import json
import os
import socket
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

import psycopg
import uvicorn
from starlette.websockets import WebSocketDisconnect
from websockets.exceptions import ConnectionClosed, InvalidStatus
from websockets.sync.client import connect

import main
from accounts import create
from reception import control_stream, orchestrator
from test_hospital_link import SERVICE, ConnectedCase


class Worker:
    """A voice worker's end of the link. Unless `started` says otherwise, its job began a minute after the one before."""
    clock = itertools.count(1_800_000_000_000, 60_000)

    def __init__(self, case, lease=None, after=0, token=None, versions=(control_stream.PROTOCOL,), call=None, started=None):
        self.lease, self.started = lease or str(uuid4()), next(self.clock) if started is None else started
        self.identity = {"X-Worker-Lease": self.lease, "X-Worker-Started": str(self.started)}
        headers = {**self.identity, "X-Control-After": str(after)}
        if token != "":
            headers["X-Service-Token"] = token or SERVICE["X-Service-Token"]
        self.session = case.client.websocket_connect(f"/internal/v2/calls/{call or case.call}/control",
                                                     subprotocols=list(versions), headers=headers)

    def __enter__(self):
        self.socket = self.session.__enter__()
        return self

    def __exit__(self, *error):
        return self.session.__exit__(*error)

    def send(self, kind, **fields):
        self.socket.send_text(json.dumps({"type": kind, **fields}))

    def next(self, ack=True):
        """The next message that is not a heartbeat."""
        for _ in range(40):
            message = json.loads(self.socket.receive_text())
            if ack:
                self.send("ack", revision=message["revision"])
            if message["type"] != "heartbeat":
                return message
        raise AssertionError("only heartbeats arrived")

    def ended(self):
        """The code the API closed the link with."""
        try:
            for _ in range(60):
                self.socket.receive_text()
        except WebSocketDisconnect as end:
            return end.code
        raise AssertionError("the link stayed open")


class ControlCase(ConnectedCase):
    @classmethod
    def setUpClass(cls):
        cls.enterClassContext(patch("triage.monitor", new_callable=AsyncMock))  # no media room exists here
        super().setUpClass()

    def setUp(self):
        super().setUp()
        self.db.execute("TRUNCATE control_outbox")
        self.enterContext(patch.object(control_stream, "PUSH", True))
        self.enterContext(patch.object(control_stream, "HEARTBEAT", 0.3))
        self.enterContext(patch.object(control_stream, "ACK_WITHIN", 60))  # a test reads only now and then
        self.desk = (os.environ["RECEPTION_LOGIN"], os.environ["RECEPTION_PASSWORD"])
        self.other = ("desk-" + uuid4().hex, "fixture-password")
        create(self.db, self.other[0], "receptionist", self.other[1])
        made = self.client.post("/api/calls", json={"language": "en-IN"}).json()
        self.call, self.secret = made["call"], made["close_secret"]

    def rows(self):
        return self.db.execute("SELECT source,owner FROM control_outbox WHERE call_id=%s ORDER BY seq", (self.call,)).fetchall()

    def polled(self):
        return self.client.get(f"/internal/calls/{self.call}/transfer", headers=SERVICE).json()

    def accept(self, auth=None):
        auth = auth or self.desk
        return self.client.post(f"/api/staff/handoffs/{self.call}/accept", auth=auth, headers={"X-Desk-Session": str(self.call)})

    def staff(self, path, body):
        return self.client.post(path.format(self.call), auth=self.desk, json=body, headers={"X-Desk-Session": str(self.call)})

    def microphone(self):
        self.db.execute("UPDATE handoffs SET joined_at=clock_timestamp() WHERE call_id=%s", (self.call,))

    def report(self, action):
        attempt = self.db.execute("SELECT attempt FROM handoffs WHERE call_id=%s", (self.call,)).fetchone()[0]
        return self.staff("/api/staff/handoffs/{}/communication", {"attempt": str(attempt), "action": action})

    def hang_up(self):
        self.client.post(f"/api/calls/{self.call}/end", json={"secret": self.secret}).raise_for_status()


class AdmissionTests(ControlCase):
    def refused(self, **options):
        with self.assertRaises(WebSocketDisconnect):
            with Worker(self, **options) as worker:
                worker.next()
        self.assertEqual(self.rows(), [])

    def test_only_an_authorised_worker_with_a_known_version_gets_in(self):
        for options in ({"token": ""}, {"token": "wrong"}, {"versions": ()},
                        {"versions": ("vocura.control.1",)}, {"lease": "not-a-uuid"}, {"after": "x"}, {"after": -1},
                        {"started": "x"}, {"started": -1}, {"started": 10 ** 18},
                        {"call": uuid4()}, {"call": "not-a-uuid"}):
            with self.subTest(options):
                self.refused(**options)
        good = {"x-service-token": SERVICE["X-Service-Token"], "x-worker-lease": str(uuid4()), "x-worker-started": "1800000000000",
                "sec-websocket-protocol": control_stream.PROTOCOL}
        self.assertTrue(control_stream._asked(good))
        self.assertIsNone(control_stream._asked({**good, "x-service-token": "wrong-é"}))  # compare_digest wants bytes

    def test_with_the_flag_off_nothing_is_linked_or_written(self):
        with patch.object(control_stream, "PUSH", False):
            self.refused()
            self.turn("I have chest pain")
            self.accept().raise_for_status()
            self.microphone()
            self.hang_up()
        self.assertEqual(self.rows(), [])

    def test_the_number_of_links_is_bounded(self):
        with patch.object(control_stream, "MOST_LINKS", 1), Worker(self) as first:
            first.next()
            other = self.client.post("/api/calls", json={"language": "en-IN"}).json()["call"]
            with self.assertRaises(WebSocketDisconnect), Worker(self, call=other) as second:
                second.next()

    def test_an_ended_call_tells_the_worker_to_stop_asking(self):
        self.hang_up()
        with Worker(self) as worker:
            self.assertEqual(worker.ended(), control_stream.CLOSED)
        self.assertEqual(self.rows(), [])


class StateTests(ControlCase):
    def test_the_snapshot_is_what_the_poll_says_without_sentences(self):
        self.turn("cancel my appointment")
        with Worker(self) as worker:
            first = worker.next()
        polled = self.polled()
        self.assertEqual((first["type"], first["revision"], first["epoch"]), ("snapshot", 1, 1))
        self.assertEqual(first["state"], {name: polled.get(name) for name in control_stream.FACTS})
        self.assertIs(first["state"]["awaiting_digits"], True)
        self.assertNotIn("welcome", first["state"])

    def test_a_takeover_and_the_hand_back_arrive_in_order(self):
        seen = []
        with Worker(self) as worker:
            last = worker.next()

            def step(act):
                nonlocal last
                act()
                message = worker.next()
                self.assertEqual((message["type"], message["after"]), ("delta", last["revision"]))
                self.assertGreater(message["revision"], last["revision"])
                last = message
                seen.append((message["state"].get("phase", "same"), message["epoch"]))
            step(lambda: self.turn("I have chest pain"))
            step(lambda: self.accept().raise_for_status())
            step(self.microphone)
            step(lambda: self.report("confirmed").raise_for_status())
            step(lambda: self.staff("/api/staff/handoffs/{}/resolve", {"note": "Asha Verma was helped"}).raise_for_status())
            step(lambda: self.staff("/api/staff/calls/{}/handback", {}).raise_for_status())
        self.assertEqual(seen, [("fallback", 1), ("accepted", 1), ("checking_audio", 2), ("connected", 2), ("resolved", 2),
                                (None, 3)])
        self.assertEqual({key: last["state"].get(key) for key in ("status", "phase")}, {"status": None, "phase": None})

    def test_an_ordinary_turn_pushes_the_privacy_facts(self):
        with Worker(self) as worker:
            self.assertIs(worker.next()["state"]["cloudAllowed"], True)
            self.turn("cancel my appointment")
            changed = worker.next()["state"]
            self.assertIs(changed["cloudAllowed"], False)       # a turn may be saved in two steps: privacy is never the later one
            if "awaiting_digits" not in changed:
                changed = worker.next()["state"]
        self.assertIs(changed["awaiting_digits"], True)

    def test_no_words_names_or_numbers_are_sent_or_stored(self):
        with Worker(self) as worker:
            sent = [worker.next()]
            for text in ("my name is Asha Verma", "nine eight one two three four five six seven eight", "I have chest pain"):
                self.turn(text)
                sent.append(worker.next())
        rows = self.db.execute("SELECT to_jsonb(o) FROM control_outbox o").fetchall()
        for private in ("asha", "verma", "9812345678", "chest", "@"):
            self.assertNotIn(private, (json.dumps(sent) + str(rows)).lower())
        self.assertEqual(set(sent[0]["state"]), set(control_stream.FACTS))

    def test_the_end_of_the_call_closes_the_link(self):
        with Worker(self) as worker:
            worker.next()
            self.hang_up()
            self.assertEqual(worker.ended(), control_stream.CLOSED)

    def test_a_failed_read_ends_the_link_so_the_poll_takes_over(self):
        with Worker(self) as worker:
            worker.next()
            with patch.object(main, "transfer_state", side_effect=RuntimeError("Asha Verma")), self.assertLogs(level="WARNING") as logs:
                self.turn("where can I park?")
                self.assertEqual(worker.ended(), 1011)
        self.assertNotIn("Asha", " ".join(logs.output))


class RecoveryTests(ControlCase):
    def test_a_worker_that_was_away_gets_what_it_missed(self):
        with Worker(self) as worker:
            known = worker.next()["revision"]
        with Worker(self, worker.lease, known) as worker:
            same = worker.next()
        self.assertEqual((same["type"], same["after"], same["revision"], same["state"]), ("delta", known, known, {}))
        self.turn("I have chest pain")
        self.accept().raise_for_status()
        with Worker(self, worker.lease, known) as worker:
            missed = worker.next()
        self.assertEqual((missed["type"], missed["after"], missed["revision"]), ("delta", known, known + 2))
        self.assertEqual(missed["state"], {name: self.polled().get(name) for name in control_stream.FACTS})

    def test_an_expired_or_impossible_cursor_gets_a_snapshot(self):
        with Worker(self) as worker:
            worker.next()
        with Worker(self, worker.lease, 99) as again:
            self.assertEqual(again.next()["type"], "snapshot")
        for _ in range(3):
            self.db.execute("UPDATE calls SET language='hi-IN' WHERE id=%s", (self.call,))
            self.db.execute("UPDATE calls SET language='en-IN' WHERE id=%s", (self.call,))
        with patch.object(control_stream, "WINDOW", 5), Worker(self, worker.lease, 1) as again:
            self.assertEqual(again.next()["type"], "snapshot")
        with Worker(self, None, 1) as other:  # a new worker cannot know a revision of this call
            self.assertEqual(other.next()["type"], "snapshot")

    def test_a_worker_that_sees_a_gap_asks_again(self):
        with Worker(self) as worker:
            first = worker.next()
            worker.send("refresh", id=7)
            self.assertEqual(worker.next(), {**first, "id": 7})

    def test_a_missed_wake_up_is_found_by_the_next_look(self):
        with Worker(self) as worker:
            worker.next()
            self.db.execute("INSERT INTO control_outbox(call_id,source) VALUES (%s,'handoffs')", (self.call,))  # no NOTIFY
            self.assertEqual(worker.next()["revision"], 2)

    def test_a_change_that_commits_late_is_not_skipped(self):
        self.turn("I have chest pain")
        with Worker(self) as worker, psycopg.connect() as slow:
            worker.next()
            slow.execute("UPDATE handoffs SET joined_at=now() WHERE call_id=%s", (self.call,))
            self.db.execute("UPDATE calls SET language='hi-IN' WHERE id=%s", (self.call,))
            self.assertEqual(worker.next()["state"], {"language": "hi-IN"})
            slow.commit()
            late = worker.next()
            self.assertEqual((late["revision"], late["epoch"], late["state"]["phase"]), (3, 2, "checking_audio"))

    def test_a_change_in_progress_while_a_worker_binds_is_not_lost(self):
        self.turn("I have chest pain")
        with psycopg.connect() as slow:
            slow.execute("UPDATE handoffs SET joined_at=now() WHERE call_id=%s", (self.call,))
            with ThreadPoolExecutor(1) as pool:
                first = pool.submit(self.first_state)
                time.sleep(0.5)
                self.assertFalse(first.done())
                slow.commit()
                self.assertEqual(first.result(10)["phase"], "checking_audio")

    def first_state(self):
        with Worker(self) as worker:
            return worker.next()["state"]

    def test_hanging_up_and_a_desk_report_at_once_do_not_block_each_other(self):
        self.turn("I have chest pain")
        with Worker(self) as worker, psycopg.connect() as desk, ThreadPoolExecutor(1) as pool:
            worker.next()
            desk.execute("SELECT 1 FROM handoffs WHERE call_id=%s FOR UPDATE", (self.call,))
            ending = pool.submit(self.hang_up)  # holds the call, waits for the handoff
            time.sleep(0.5)
            desk.execute("UPDATE handoffs SET fallback_at=now() WHERE call_id=%s", (self.call,))
            desk.commit()
            ending.result(10)

    def test_a_change_that_is_rolled_back_leaves_nothing(self):
        with Worker(self) as worker:
            worker.next()
            with psycopg.connect() as other:
                other.execute("UPDATE calls SET paused=true WHERE id=%s", (self.call,))
                other.rollback()
        self.assertEqual(self.rows(), [("worker", True)])

    def test_old_rows_are_deleted(self):
        self.first_state()
        control_stream.forget(self.db)
        self.assertEqual(len(self.rows()), 1)
        self.db.execute("UPDATE control_outbox SET at=now()-interval '25 hours'")
        control_stream.forget(self.db)
        self.assertEqual(self.rows(), [])


def unwired(why):
    return unittest.skipUnless(hasattr(main, "EVENT_DESK"), why)


class OwnerTests(ControlCase):
    def test_a_new_worker_ends_the_old_one_for_good(self):
        with Worker(self) as old:
            old.next()
            with Worker(self) as new:
                self.assertEqual(new.next()["epoch"], 2)
                self.assertEqual(old.ended(), control_stream.REPLACED)
                with Worker(self, old.lease, 1) as back:
                    self.assertEqual(back.ended(), control_stream.REPLACED)
                self.turn("where can I park?")
                self.assertEqual(new.next()["epoch"], 2)
        self.assertEqual([control_stream.retired(self.call, lease, started) for lease, started in (
            (UUID(old.lease), old.started), (UUID(new.lease), new.started), (None, 0))], [True, False, False])

    def test_a_late_worker_of_an_older_job_does_not_take_the_call(self):
        with Worker(self) as new:
            new.next()
            for seconds in (0.5, 1.5):
                threading.Timer(seconds, new.send, ("ack",), {"revision": 1}).start()
            with Worker(self, started=new.started - 60_000) as late:
                self.assertEqual(late.ended(), control_stream.REPLACED)
            self.turn("where can I park?")
            self.assertEqual(new.next()["epoch"], 1)  # still linked, still the owner

    def test_the_clock_may_step_back_between_two_jobs(self):
        with Worker(self) as old:
            old.next()
            with Worker(self, started=old.started - 1700) as new:
                self.assertEqual(new.next()["epoch"], 2)
                self.assertEqual(old.ended(), control_stream.REPLACED)

    def test_a_wrong_clock_does_not_lock_out_the_only_worker(self):
        self.enterContext(patch.object(control_stream, "GONE_AFTER", 1.5))
        with Worker(self) as dead:
            dead.next()
        behind = {"lease": str(uuid4()), "started": dead.started - 60_000}
        self.assertTrue(control_stream.retired(self.call, UUID(behind["lease"]), behind["started"]))
        for attempt in range(4):  # it waits until the owner is known to be gone, and asks again if a clock step made that unclear
            try:
                with Worker(self, **behind) as new:
                    self.assertEqual(new.next()["epoch"], 2)
                break
            except WebSocketDisconnect:
                self.assertLess(attempt, 3, "the only worker stayed locked out")
        self.assertEqual([control_stream.retired(self.call, UUID(lease), started) for lease, started in (
            (dead.lease, dead.started), behind.values())], [True, False])

    def test_an_acknowledgement_written_late_does_not_prove_that_the_owner_lives(self):
        self.enterContext(patch.object(control_stream, "GONE_AFTER", 2))
        with Worker(self) as dead:
            dead.next()

        self.db.execute("UPDATE control_outbox SET seen=clock_timestamp()-interval '1 second'")

        def late():
            with psycopg.connect() as db:
                db.execute(control_stream.SEEN, ([self.call], [dead.lease], [0.9]))
        threading.Timer(0.8, late).start()  # heard before the newcomer asked, written after it did
        with Worker(self, started=dead.started - 60_000) as new:
            self.assertEqual(new.next()["epoch"], 2)

    def test_an_owner_last_seen_in_the_future_is_not_recent(self):
        with Worker(self) as dead:
            dead.next()
        for ahead, kept_out in ((1, True), (30, False)):
            self.db.execute("UPDATE control_outbox SET seen=clock_timestamp()+make_interval(secs=>%s)", (ahead,))
            self.assertIs(control_stream.retired(self.call, uuid4(), dead.started - 60_000), kept_out)

    def test_the_wait_for_the_owner_ends(self):
        asked = []

        def undecided(*_):
            asked.append(1)
            return (control_stream.UNDECIDED, 0) if len(asked) < 20 else None
        with patch.object(control_stream, "GONE_AFTER", 0.5), patch.object(control_stream, "_bind", undecided):
            with self.assertRaises(WebSocketDisconnect), Worker(self) as worker:
                worker.next()
        self.assertLess(len(asked), 6)

    def test_an_older_worker_counts_once_the_owner_is_gone(self):
        with Worker(self) as dead:
            dead.next()
        self.db.execute("UPDATE control_outbox SET seen=now()-interval '10 seconds'")
        self.assertFalse(control_stream.retired(self.call, uuid4(), dead.started - 60_000))

    def test_an_acknowledgement_is_written_down_for_every_api_process(self):
        with Worker(self) as worker:
            worker.next()
            self.db.execute("UPDATE control_outbox SET seen=now()-interval '10 seconds'")
            worker.send("ack", revision=1)
            time.sleep(1)
            self.assertTrue(self.db.execute("SELECT seen>now()-interval '3 seconds' FROM control_outbox").fetchone()[0])

    def test_a_worker_that_never_linked_is_retired_once_a_newer_one_has(self):
        lease = uuid4()
        self.assertFalse(control_stream.retired(self.call, lease, 1))
        with Worker(self) as new:
            new.next()
        self.assertEqual([control_stream.retired(self.call, lease, started) for started in (0, new.started - 60_000, new.started + 60_000)],
                         [True, True, False])

    @unwired("The voice worker of this version names itself by owner_epoch, not by this link: test_control.py covers it")
    def test_a_replaced_worker_can_call_staff_but_confirm_nothing(self):
        patient = self.hospital.register("Asha Verma", "1985-04-02", "98" + str(uuid4().int)[:8])
        self.db.execute("UPDATE calls SET his_patient=%s WHERE id=%s", (patient, self.call))
        with Worker(self) as old:
            old.next()
        self.assertIn("yes", self.turn("eye clinic tomorrow morning earliest").lower())
        with Worker(self) as new:
            new.next()
        booked = "SELECT count(*) FROM bookings WHERE call_id=%s"
        said = self.say_as(old, "yes book it")
        self.assertEqual(self.db.execute(booked, (self.call,)).fetchone()[0], 0, said)
        again = self.say_as(new, "yes book it")
        self.assertEqual(self.db.execute(booked, (self.call,)).fetchone()[0], 1, (said, again))
        self.say_as(old, "I have chest pain")
        self.assertTrue(self.db.execute("SELECT triage_at FROM handoffs WHERE call_id=%s", (self.call,)).fetchone()[0])
        self.assertEqual([self.timing_as(worker) for worker in (old, new, None)], [409, 204, 204])

    def test_a_repeat_by_a_worker_replaced_meanwhile_is_the_same_turn(self):
        with Worker(self) as old:
            old.next()
        turn = uuid4()
        said = self.say_as(old, "where can I park?", turn)
        with Worker(self) as new:
            new.next()
        self.assertEqual(self.say_as(old, "where can I park?", turn), said)
        turn = uuid4()
        said = self.say_as(old, "what are the visiting hours?", turn)
        self.assertEqual(self.say_as(new, "what are the visiting hours?", turn), said)

    def say_as(self, worker, text, turn=None):
        answer = self.client.post("/internal/turn", headers={**SERVICE, **worker.identity},
                                  json={"call_id": self.call, "turn_id": str(turn or uuid4()), "text": text})
        answer.raise_for_status()
        return answer.json()["reply"]

    def timing_as(self, worker):
        headers = {**SERVICE, **(worker.identity if worker else {})}
        turn = self.db.execute("SELECT turn_id FROM turns WHERE call_id=%s ORDER BY at LIMIT 1", (self.call,)).fetchone()[0]
        return self.client.post(f"/internal/calls/{self.call}/timing", headers=headers, json={"turn_id": str(turn)}).status_code

    def test_a_replacement_in_another_api_process_is_noticed(self):
        with Worker(self) as old:
            old.next()
            self.db.execute("INSERT INTO control_outbox(call_id,source,owner,lease,started) VALUES (%s,'worker',true,%s,%s)",
                            (self.call, uuid4(), old.started + 60_000))
            self.assertEqual(old.ended(), control_stream.REPLACED)

    def test_the_same_worker_may_connect_again(self):
        with Worker(self) as first:
            first.next()
            with Worker(self, first.lease, 1) as second:
                self.assertEqual(second.next()["epoch"], 1)
                self.assertEqual(first.ended(), control_stream.AGAIN)
        self.assertEqual(self.rows(), [("worker", True)])

    def test_the_number_of_workers_of_one_call_is_bounded(self):
        with patch.object(control_stream, "MOST_LEASES", 2):
            self.first = [self.bind() for _ in range(2)]
            with self.assertRaises(WebSocketDisconnect):
                self.bind()

    def bind(self):
        with Worker(self) as worker:
            return worker.next()

    def test_two_desks_compete_for_one_call(self):
        self.turn("I have chest pain")
        with Worker(self) as worker:
            worker.next()
            with ThreadPoolExecutor(2) as pool:
                codes = sorted(answer.status_code for answer in pool.map(self.accept, (self.desk, self.other)))
            self.assertEqual(codes, [200, 403])
            self.assertEqual(worker.next()["state"], {"phase": "accepted", "status": "Staff accepted"})
        self.assertEqual([source for source, _ in self.rows()], ["worker", "handoffs"])

    def test_losing_staff_or_the_link_during_acceptance_leaves_one_task(self):
        self.turn("I have chest pain")
        with Worker(self) as worker:
            known = worker.next()["revision"]
            self.accept().raise_for_status()
        self.report("failed").raise_for_status()
        with Worker(self, worker.lease, known) as worker:
            self.assertEqual(worker.next()["state"]["phase"], "fallback")
        self.assertEqual(self.db.execute("""SELECT count(*), count(accepted_by) FROM handoffs WHERE call_id=%s AND resolved_at IS NULL""",
                                         (self.call,)).fetchone(), (1, 0))
        self.accept(self.other).raise_for_status()


@unwired("Shadow mode is not connected to main.py in this version")
class RuntimeEpochTests(ControlCase):
    def setUp(self):
        self.enterContext(patch.object(orchestrator, "ENGINE", "shadow"))  # a call is given its engine when it opens
        self.enterContext(patch.object(orchestrator, "LIMIT", 30))
        super().setUp()

    def test_the_state_of_a_new_engine_call_follows_the_ownership_epoch(self):
        self.turn("where can I park?")
        seen = [self.runtime()]  # nobody follows it yet
        for _ in range(2):
            with Worker(self) as worker:
                worker.next()
            self.turn("what are the visiting hours?")
            seen.append(self.runtime())
        self.assertEqual(seen, [0, 1, 2])

    def runtime(self):
        owner, state = self.db.execute("SELECT owner_epoch, state FROM call_runtime WHERE call_id=%s", (self.call,)).fetchone()
        self.assertEqual(owner, state["epoch"])
        return owner


class LinkTests(ControlCase):
    def test_a_worker_that_does_not_acknowledge_is_dropped(self):
        with patch.object(control_stream, "ACK_WITHIN", 0.5), Worker(self) as worker:
            worker.next(ack=False)
            self.assertEqual(worker.ended(), control_stream.SILENT)

    def test_malformed_and_oversized_messages_end_the_link(self):
        for bad in ("{", "[]", '{"type":"ack"}', '{"type":"ack","revision":true}', '{"type":"ack","revision":99}',
                    '{"type":"speak"}', '{"type":"refresh"}', '{"type":"refresh","id":"1"}', "x" * 5000):
            with self.subTest(bad[:30]), Worker(self) as worker:
                worker.next()
                worker.socket.send_text(bad)
                self.assertEqual(worker.ended(), control_stream.MALFORMED)

    def test_all_links_share_one_database_connection_that_ends_with_them(self):
        connect, opened = control_stream.connect, []

        async def counted(*args, **kwargs):
            opened.append(await connect(*args, **kwargs))
            return opened[-1]
        with patch.object(control_stream, "connect", counted):
            with Worker(self) as first:
                first.next()
                self.call = self.client.post("/api/calls", json={"language": "en-IN"}).json()["call"]
                with Worker(self) as second:
                    second.next()
                    self.turn("where can I park?")
                    second.next()
                    time.sleep(1)
                    self.assertEqual(len(opened), 1)
            for _ in range(50):
                if opened[0].closed:
                    break
                time.sleep(0.1)
        self.assertTrue(opened[0].closed)

    def test_a_real_socket_carries_the_whole_protocol(self):
        with socket.create_server(("127.0.0.1", 0)) as listening:
            # The options of the Dockerfile. The app has been started by the test client already.
            server = uvicorn.Server(uvicorn.Config(main.app, lifespan="off", log_level="error", ws_max_size=4096, ws_max_queue=8))
            serving = threading.Thread(target=server.run, args=([listening],))
            serving.start()
            try:
                address = "ws://127.0.0.1:%d/internal/v2/calls/%s/control" % (listening.getsockname()[1], self.call)
                self.exchange(address)
            finally:
                server.should_exit = True
                serving.join(10)
        self.assertFalse(serving.is_alive())

    def exchange(self, address):
        def link(started, **headers):
            return connect(address, subprotocols=[control_stream.PROTOCOL], open_timeout=10, additional_headers={
                **SERVICE, "X-Worker-Lease": str(uuid4()), "X-Worker-Started": str(started), **headers})

        def until(worker, kind):
            for _ in range(20):
                message = json.loads(worker.recv(timeout=5))
                worker.send(json.dumps({"type": "ack", "revision": message["revision"]}))
                if message["type"] == kind:
                    return message
            raise AssertionError("no " + kind)
        with self.assertRaises(InvalidStatus) as refused:
            link(1, **{"X-Service-Token": "wrong"})
        self.assertEqual(refused.exception.response.status_code, 403)
        with link(1_800_000_000_000) as old:
            self.assertEqual(old.subprotocol, control_stream.PROTOCOL)
            self.assertIsNone(until(old, "snapshot")["state"]["phase"])
            until(old, "heartbeat")
            self.turn("I have chest pain")
            self.assertEqual(until(old, "delta")["state"]["phase"], "fallback")
            with link(1_800_000_060_000) as new:
                self.assertEqual(until(new, "snapshot")["epoch"], 2)
                with self.assertRaises(ConnectionClosed) as closed:
                    until(old, "never")
                self.assertEqual(closed.exception.rcvd.code, control_stream.REPLACED)

    def test_no_heartbeat_without_a_working_database(self):
        real, down, opened = control_stream.connect, threading.Event(), []

        async def connect(*args, **kwargs):
            if down.is_set():
                raise psycopg.OperationalError("down")
            opened.append(await real(*args, **kwargs))
            return opened[-1]
        with patch.object(control_stream, "connect", connect), Worker(self) as worker:
            worker.next()
            with self.assertLogs(level="WARNING"):
                down.set()
                self.db.execute("SELECT pg_terminate_backend(%s)", (opened[-1].info.backend_pid,))  # this test's own
                time.sleep(1.5)
            threading.Timer(1, down.clear).start()
            began = time.monotonic()
            self.turn("cancel my appointment")
            self.assertIs(worker.next()["state"]["awaiting_digits"], True)  # it recovers by itself
            self.assertGreater(time.monotonic() - began, 0.8)
