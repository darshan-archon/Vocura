import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx
import psycopg

import dialogue_state
import hospital_link
import main
import retention
import tracing
from test_hospital_link import SERVICE, ConnectedCase

PRIVATE = ("Asha", "Verma", "1985", "eye clinic")


class SummaryTests(unittest.TestCase):
    def test_the_trace_id_matches_the_worker(self):
        # The same literal is checked in services/voice/test_engine_tracing.py.
        self.assertEqual(tracing.trace_id("00000000-0000-4000-8000-000000000001"), "9d04062ed51deef3")

    def test_percentiles_are_values_that_happened(self):
        self.assertEqual(tracing.summary([]), {"n": 0, "p50": None, "p95": None, "p99": None, "max": None})
        self.assertEqual(tracing.summary([None, 7]), {"n": 1, "p50": 7, "p95": 7, "p99": 7, "max": 7})
        self.assertEqual(tracing.summary(range(100, 0, -1)), {"n": 100, "p50": 50, "p95": 95, "p99": 99, "max": 100})

    def test_operations_hide_every_identifier(self):
        self.assertEqual(tracing.operation("GET", "/patients/42/appointments"), "GET /patients/{id}/appointments")
        self.assertEqual(tracing.operation("GET", "/patients?phone=9876543210"), "GET /patients")
        self.assertEqual(tracing.operation("PUT", "/visits/MRN-0042"), "PUT /visits/{id}")

    def test_nothing_is_recorded_outside_a_turn(self):
        self.assertIsNone(tracing.current())
        tracing.hospital("GET", "/doctors", 0, "ok")
        tracing.save(None, None, None, ms=1, decided_by="rules", model=[])


class TraceTests(ConnectedCase):
    def setUp(self):
        super().setUp()
        self.db.execute("TRUNCATE turn_traces")
        main.app.dependency_overrides[main.operator] = lambda: {"username": "desk", "role": "receptionist"}
        self.addCleanup(main.app.dependency_overrides.clear)

    def stored(self, key):
        return self.db.execute("SELECT trace,api,voice FROM turn_traces WHERE turn_id=%s", (key,)).fetchone()

    def voice(self, key, call=None, **fields):
        return self.client.post(f"/internal/calls/{call or self.call}/timing", headers=SERVICE,
                                json={"turn_id": str(key), **fields})

    def view(self, **params):
        response = self.client.get("/api/staff/engineering/timing", params=params)
        response.raise_for_status()
        return response

    def book(self):
        self.new_call()
        self.turn("eye clinic tomorrow morning earliest")
        key = uuid4()
        return key, self.turn("yes book it", key)

    def test_a_booking_shares_one_trace_with_the_hospital(self):
        seen = {}
        real = self.hospital.transport

        def watch(request):
            seen[request.method] = request.headers.get("x-trace-id")
            return real.handle_request(request)
        with patch.object(hospital_link, "transport", httpx.MockTransport(watch)):
            key, _ = self.book()
            hospital_link.step()  # the background sync belongs to no turn
        self.assertEqual(seen, {"POST": tracing.trace_id(key), "GET": None})
        trace, api, _ = self.stored(key)
        self.assertEqual((trace, api["outcome"]), (tracing.trace_id(key), "committed"))
        self.assertIn(("POST /appointments", "ok"), [(s["op"], s["outcome"]) for s in api["hospital"]])
        self.assertTrue(all(s["ms"] >= 0 for s in api["hospital"]))

    def test_a_retry_keeps_the_first_record(self):
        key, reply = self.book()
        first = self.stored(key)
        self.assertEqual(self.turn("yes book it", key), reply)
        self.assertEqual(self.stored(key), first)

    def test_an_unknown_booking_is_recorded_then_replaced_when_it_commits(self):
        self.new_call()
        self.turn("eye clinic tomorrow morning earliest")
        key = uuid4()
        with patch("main.run_turn", side_effect=main.waitlist.BookingUnknown(uuid4(), self.call, "book")):
            answer = self.client.post("/internal/turn", headers=SERVICE,
                                      json={"call_id": self.call, "turn_id": str(key), "text": "yes book it"})
        self.assertEqual(answer.status_code, 503)
        self.assertEqual(self.stored(key)[1]["outcome"], "unknown")
        self.assertEqual(self.view().json()["counts"]["unknown"], 1)
        self.turn("yes book it", key)
        self.assertEqual(self.stored(key)[1]["outcome"], "committed")

    def test_model_answers_are_timed(self):
        token = dialogue_state.start_delivery()
        self.addCleanup(dialogue_state.finish_delivery, token)
        self.new_call()
        dialogue_state.timing("intent", 1.25, "answered")
        key = uuid4()
        trace = tracing.start(key, 0.5)
        try:
            tracing.save(self.db, self.call, key, ms=1300, decided_by="model", model=dialogue_state.inferences())
        finally:
            tracing.finish(trace)
        data = self.view().json()
        stages = {row["stage"]: row for row in data["stages"]}
        self.assertEqual((stages["model"]["p50"], stages["api_queue"]["p50"], stages["api_turn"]["p50"]), (1250, 500, 1300))
        self.assertEqual((data["model"], data["decided_by"]), ({"intent: answered": 1}, {"model": 1}))

    def test_a_tracing_failure_cannot_undo_a_booking(self):
        self.db.execute("ALTER TABLE turn_traces RENAME TO turn_traces_away")
        self.addCleanup(self.db.execute, "ALTER TABLE turn_traces_away RENAME TO turn_traces")
        with self.assertLogs(level="WARNING") as logs:
            self.book()
        self.assertIn("Turn timing not stored", " ".join(logs.output))
        self.assertEqual(self.db.execute("SELECT count(*) FROM bookings WHERE ref IN (SELECT ref FROM booking_attempts WHERE call_id=%s)",
                                         (self.call,)).fetchone()[0], 1)

    def test_the_worker_part_is_accepted_once_and_in_either_order(self):
        self.new_call()
        early = uuid4()
        self.assertEqual(self.voice(early, first_audio_ms=2500, spoken=True).status_code, 204)
        self.turn("Where can I park?", early)
        self.voice(early, first_audio_ms=9, spoken=False)
        trace, api, voice = self.stored(early)
        self.assertEqual((trace, api["outcome"], voice["first_audio_ms"], voice["spoken"]),
                         (tracing.trace_id(early), "committed", 2500, True))

    def test_the_worker_endpoint_refuses_everything_else(self):
        self.new_call()
        key = str(uuid4())
        url = f"/internal/calls/{self.call}/timing"
        self.assertEqual(self.client.post(url, headers={"X-Service-Token": "wrong"}, json={"turn_id": key}).status_code, 403)
        self.assertEqual(self.voice(key, call=uuid4()).status_code, 404)
        for bad in ({"text": "my chest hurts"}, {"stt_ms": -1}, {"stt_ms": 10**9}, {"stt_ms": "abc"}):
            self.assertEqual(self.voice(key, **bad).status_code, 422, bad)
        self.assertIsNone(self.stored(key))

    def test_the_page_needs_a_sign_in_and_holds_nothing_private(self):
        key, reply = self.book()
        self.voice(key, stt_ms=300, first_audio_ms=2500, spoken=True, interrupted=True, hold=True)
        response = self.view()
        self.assertEqual(response.headers["cache-control"], "no-store")
        data = response.json()
        self.assertEqual(data["counts"], {"voice_turns": 1, "spoken": 1, "interrupted": 1, "holds": 1, "unknown": 0})
        self.assertEqual(len(data["recent"]), 2)
        phone = self.hospital.patients[self.patient]["phone"]
        for private in (*PRIVATE, phone, self.call, str(key), reply):
            self.assertNotIn(str(private), response.text)
        self.assertEqual(self.client.get("/api/staff/engineering/timing?hours=0").status_code, 422)
        main.app.dependency_overrides.clear()
        self.assertEqual(self.client.get("/api/staff/engineering/timing").status_code, 401)

    def test_old_traces_are_deleted(self):
        self.new_call()
        old, new = uuid4(), uuid4()
        self.voice(old)
        self.voice(new)
        self.db.execute("UPDATE turn_traces SET at=now()-interval '31 days' WHERE turn_id=%s", (old,))
        with psycopg.connect() as db:
            retention.sweep(db, 30)
        self.assertIsNone(self.stored(old))
        self.assertIsNotNone(self.stored(new))
