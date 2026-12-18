import json
import os
import re
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import audit
import staff_stream
from accounts import create
from test_visits import VisitCase

ID = re.compile(r"b\d+\.e\d+")


def parse(text):
    """SSE text -> [{id, event, data}] (comments dropped)."""
    out = []
    for block in text.split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.splitlines() if line and not line.startswith(":"))
        if fields:
            out.append(fields)
    return out


def cursor_of(frames):
    return next(i for i, _, _ in reversed(frames) if i)


class EventStreamTests(VisitCase):
    def setUp(self):
        super().setUp()
        self.lead = (os.environ["SUPERVISOR_LOGIN"], os.environ["SUPERVISOR_PASSWORD"])
        self.enterContext(patch("staff_stream.pause", return_value=None))

    def urgent(self, text="I have chest pain"):
        call = uuid4()
        self.db.execute("INSERT INTO calls(id) VALUES (%s)", (call,))
        self.client.post("/internal/turn", headers={"X-Service-Token": os.environ["SERVICE_TOKEN"]},
                         json={"call_id": str(call), "turn_id": str(uuid4()), "text": text}).raise_for_status()
        return call

    def booking(self):
        call, self.call = self.call, uuid4()
        self.db.execute("INSERT INTO calls(id) VALUES (%s)", (self.call,))
        self.offer()
        self.turn("yes confirm")
        ref = self.db.execute("SELECT ref FROM bookings WHERE call_id=%s", (self.call,)).fetchone()[0]
        self.call = call
        return ref

    def frames(self, cursor):
        return staff_stream.staff_frames(self.db, cursor)

    def read(self, header=None, chunks=1, user=None):
        """Drive the real handler until `chunks` chunks arrive, then close it."""
        async def run():
            from main import events
            request = SimpleNamespace(headers={"last-event-id": header} if header else {})
            stream = (await events(request, "", user or {"username": self.auth[0]})).body_iterator
            try:
                return [await anext(stream) for _ in range(chunks)]
            finally:
                await stream.aclose()
        import asyncio
        return "".join(asyncio.run(run()))

    def test_snapshot_is_stamped_and_carries_recent_call_events(self):
        self.urgent()
        frames, cursor = self.frames(None)
        event, first, data = frames[0]
        self.assertIsNone(event)
        self.assertRegex(first, ID.pattern)
        self.assertIn(self.ref, [row["reference"] for row in data])
        self.assertIn("handoff.requested", [d["kind"] for e, _, d in frames if e == "call"])
        self.assertEqual(frames[-1][1], cursor)
        self.assertEqual(self.frames(cursor), ([], cursor))

    def test_resume_returns_only_the_delta_without_duplicates_or_gaps(self):
        self.urgent()
        _, cursor = self.frames(None)
        ref = self.booking()
        call = self.urgent()
        delta, after = self.frames(cursor)
        self.assertEqual([r["reference"] for e, _, d in delta if e == "changes" for r in d], [ref])
        seqs = [d["seq"] for e, _, d in delta if e == "call"]
        self.assertEqual(seqs, sorted(set(seqs)))
        self.assertTrue(seqs and all(d["call"] != str(self.call) for e, _, d in delta if e == "call"))
        self.assertIn(str(call), {d["call"] for e, _, d in delta if e == "call"})
        self.assertEqual(self.frames(after), ([], after))
        # resuming from any frame id in the delta yields exactly the frames after it
        for i, (_, mid, _) in enumerate(delta):
            rest, end = self.frames(mid)
            self.assertEqual(end, after)
            replayed = [(e, d.get("seq")) for e, _, d in rest if e == "call"]
            expected = [(e, d.get("seq")) for e, _, d in delta[i + 1:] if e == "call"]
            self.assertEqual(replayed, expected)

    def test_hidden_events_advance_the_cursor_without_a_frame(self):
        _, cursor = self.frames(None)
        audit.record(self.db, self.call, "notification.queued", ref="V-1", message="hello")
        frames, after = self.frames(cursor)
        self.assertNotEqual(after, cursor)
        self.assertEqual(frames, [(None, after, None)])
        self.assertEqual(staff_stream.sse(*frames[0]), f"id: {after}\n\n")

    def test_future_old_and_malformed_cursors_reset(self):
        self.urgent()
        _, cursor = self.frames(None)
        head = tuple(int(n) for n in re.findall(r"\d+", cursor))
        for bad in (f"b{head[0] + 5}.e{head[1]}", f"b{head[0]}.e{head[1] + 5}", "garbage", "b1", "b-1.e0",
                    "b99999999999999999999999.e0", "b0.e0 ", "b" + "9" * 5000 + ".e0"):
            frames, after = self.frames(bad)
            self.assertEqual([(e, i) for e, i, _ in frames], [("stream.reset", None)], bad)
            self.assertEqual(frames[0][2], {"cursor": cursor})
            self.assertIsNone(after)
        with patch("staff_stream.WINDOW", 1):
            self.urgent()
            self.urgent()
            frames, after = self.frames(f"b{head[0]}.e0")
            self.assertEqual(frames[0][0], "stream.reset")
            self.assertIsNone(after)

    def test_endpoint_resets_and_closes_on_bad_cursors(self):
        _, cursor = self.frames(None)
        for header in ("b9999999.e0", "nonsense"):
            response = self.client.get("/api/staff/events", auth=self.auth, headers={"Last-Event-ID": header})
            self.assertEqual(response.headers["content-type"], "text/event-stream; charset=utf-8")
            self.assertEqual(parse(response.text), [{"event": "stream.reset", "data": json.dumps({"cursor": cursor})}])
        query = self.client.get("/api/staff/events", auth=self.auth, params={"after": "b9999999.e0"})
        self.assertTrue(query.text.startswith("event: stream.reset"))

    def test_endpoint_resumes_from_header_and_ends_when_account_is_deactivated(self):
        user = ("desk-" + uuid4().hex, "fixture-password")
        create(self.db, *user[:1], "receptionist", user[1])
        _, cursor = self.frames(None)
        ref = self.booking()
        stops = []

        async def stop():
            self.db.execute("UPDATE staff_accounts SET active=false WHERE username=%s", (user[0],))
            stops.append(1)
        with patch("staff_stream.pause", stop):
            response = self.client.get("/api/staff/events", auth=user, headers={"Last-Event-ID": cursor})
        self.assertEqual(stops, [1])  # one tick delivered the delta, the next saw the account inactive and ended
        got = parse(response.text)
        self.assertEqual([f["event"] for f in got if "event" in f][:1], ["changes"])
        self.assertEqual([r["reference"] for r in json.loads(got[0]["data"])], [ref])
        self.assertFalse(any("event" not in f and "data" in f for f in got))  # no snapshot frame

    def test_stream_ends_for_a_deactivated_account(self):
        user = ("desk-" + uuid4().hex, "fixture-password")
        create(self.db, user[0], "receptionist", user[1])
        import asyncio

        async def run():
            from main import events
            stream = (await events(SimpleNamespace(headers={}), "", {"username": user[0]})).body_iterator
            await anext(stream)
            self.db.execute("UPDATE staff_accounts SET active=false WHERE username=%s", (user[0],))
            async for _ in stream:  # finishes: the next tick sees the account inactive
                pass
        asyncio.run(run())

    def test_every_desk_shares_the_stream_and_strangers_get_none(self):
        other = ("desk-" + uuid4().hex, "fixture-password")
        create(self.db, other[0], "receptionist", other[1])
        frames, _ = staff_stream.tick(other[0], None)
        self.assertIsNotNone(frames)
        self.assertEqual(staff_stream.tick("nobody-" + uuid4().hex, None)[0], None)
        self.assertEqual(self.client.get("/api/staff/events").status_code, 401)

    def test_every_desk_sees_the_urgent_alert(self):
        call = self.urgent()
        frames, _ = self.frames(None)
        alert = next(d for e, _, d in frames if e == "call" and d["kind"] == "handoff.alerted" and d["call"] == str(call))
        self.assertEqual(alert["detail"], {"desks": True})

    def test_confirmation_and_pager_failure_are_visible_without_media_metadata(self):
        call = self.urgent()
        audit.record(self.db, call, "handoff.confirmed", by="demo", identity="private")
        audit.record(self.db, call, "handoff.page_failed", number=9, message="private")
        frames, _ = self.frames(None)
        shown = {d["kind"]:d["detail"] for e, _, d in frames if e=="call" and d["call"]==str(call)}
        self.assertEqual(shown["handoff.confirmed"], {"by":"demo"})
        self.assertEqual(shown["handoff.page_failed"], {})

    def test_receptionist_frames_hide_identity_tokens_and_internal_text(self):
        call = self.urgent()
        audit.record(self.db, call, "handoff.token_issued", identity="staff-desk-" + str(call))
        audit.record(self.db, call, "handoff.joined", identity="staff-desk-" + str(call))
        audit.record(self.db, call, "booking.unknown", op=str(uuid4()), operation="book", reason="connection reset by peer")
        audit.record(self.db, call, "booking.failed", op=str(uuid4()), operation="book", slot="s", reason="slot unavailable")
        audit.record(self.db, call, "notification.queued", ref="V-1", message="private reminder text")
        audit.record(self.db, call, "knowledge.answered", lang="en", doc_id="HOSP-GUIDE-X-en", version=1, heading="Parking")
        desk, _ = self.frames(None)
        lead = desk
        text = json.dumps([d for e, _, d in desk if e == "call"])
        for hidden in ("staff-desk-", "connection reset", "private reminder", "identity", '"op"', "message"):
            self.assertNotIn(hidden, text)
        calls = {d["kind"]: d for e, _, d in desk if e == "call"}
        self.assertEqual(calls["knowledge.answered"]["detail"]["heading"], "Parking")
        self.assertEqual(calls["booking.failed"]["detail"]["reason"], "slot unavailable")
        self.assertEqual(calls["booking.unknown"]["detail"]["reason"], "booking_transaction_failed")
        self.assertNotIn("notification.queued", calls)
        # the urgent handoff reason label is what /api/staff/handoffs already shows a receptionist
        shown = self.client.get("/api/staff/handoffs", auth=self.auth).json()
        label = next(i["reason"] for i in shown if i["call"] == str(call))
        self.assertEqual(calls["handoff.requested"]["detail"], {"reason": label})
        self.assertNotIn("connection reset", json.dumps(lead))
        unknown = next(d for e, _, d in lead if e == "call" and d["kind"] == "booking.unknown")
        self.assertEqual(unknown["detail"], {"operation": "book", "reason": "booking_transaction_failed"})
        for auth in (self.auth, self.lead):
            response = self.client.get(f"/api/staff/calls/{call}/timeline", auth=auth)
            response.raise_for_status()
            self.assertNotIn("connection reset", response.text)
        self.assertNotIn("staff-desk-", json.dumps(lead))

    def test_timeline_is_ordered_and_masked(self):
        call = self.urgent()
        audit.record(self.db, call, "handoff.token_issued", identity="staff-desk-" + str(call))
        self.db.execute("""INSERT INTO intake(call_id,stage,preferred_name,visit_type) VALUES (%s,'visit','Asha','referral')""", (call,))
        url = f"/api/staff/calls/{call}/timeline"
        body = self.client.get(url, auth=self.auth).json()
        seqs = [e["seq"] for e in body["events"]]
        self.assertEqual(seqs, sorted(seqs))
        self.assertEqual([e["kind"] for e in body["events"]][:2], ["handoff.requested", "handoff.alerted"])
        # Staff work by names: reception sees the name the caller gave, as supervisors do.
        self.assertEqual(body["fields"]["intake"], {"stage": "visit", "name": "Asha", "visitType": "referral"})
        lead = self.client.get(url, auth=self.lead).json()
        self.assertEqual(lead["fields"]["intake"], {"stage": "visit", "name": "Asha", "visitType": "referral"})
        self.assertEqual(body["fields"]["returnPurpose"], None)
        self.assertNotIn("staff-desk-", json.dumps(body))
        self.assertEqual(lead["events"], body["events"])
        self.assertEqual(self.client.get(f"/api/staff/calls/{uuid4()}/timeline", auth=self.auth).status_code, 404)
        self.assertEqual(self.client.get(url).status_code, 401)
        other = ("desk-" + uuid4().hex, "fixture-password")
        create(self.db, other[0], "receptionist", other[1])
        self.assertEqual(self.client.get(url, auth=other).json()["events"], body["events"])

    def test_timeline_keeps_latest_500_visible_events_in_order(self):
        last = self.db.execute("""INSERT INTO call_events(call_id,kind,data)
            SELECT %s,'handoff.requested','{}'::jsonb FROM generate_series(1,501) RETURNING seq""",
            (self.call,)).fetchall()
        audit.record(self.db, self.call, "notification.queued")
        response = self.client.get(f"/api/staff/calls/{self.call}/timeline", auth=self.lead)
        response.raise_for_status()
        self.assertEqual([event["seq"] for event in response.json()["events"]], [seq for seq, in last[-500:]])

    def test_timeline_reports_the_return_session_purpose(self):
        self.db.execute("INSERT INTO return_sessions(call_id,purpose) VALUES (%s,'queue')", (self.call,))
        body = self.client.get(f"/api/staff/calls/{self.call}/timeline", auth=self.auth).json()
        self.assertEqual(body["fields"], {"intake": None, "returnPurpose": "queue"})
