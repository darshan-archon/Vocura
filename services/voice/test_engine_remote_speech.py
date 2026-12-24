"""The controlled recognition route against a fake provider and a scripted clock. No network, no real key.

This proves the contract only. It says nothing about Sarvam's accuracy, delay, price or receipts.
"""
import asyncio
import io
import json
import logging
import sqlite3
import tempfile
import threading
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

import sarvam_keys
from engine import remote_speech as rs
from engine import speech_router as sr

SECOND = b"\1\0" * 16000
KEYS = {"SARVAM_API_KEY": "sk-first-secret", "SARVAM_API_KEY_2": "sk-second-secret", "SARVAM_API_KEY_3": "sk-third-secret"}
APPROVED = {"service": "sarvam", "region": "test-region", "reference": "fake approval", "fixtures": ["set-a"],
            "credentials": ["SARVAM_API_KEY", "SARVAM_API_KEY_2"], "currency": "INR", "rate_card_date": "2026-12-23",
            "price_micro_per_second": 10, "per_call_micro": 100, "per_day_micro": 200, "seconds": 3,
            "expires": "2027-01-01T00:00:00+00:00"}
NOW = 1_798_000_000  # 2026-12-23


class Provider:
    """The fake service. `wire` records every byte that leaves; `script` says what each attempt does."""
    name, region = "sarvam", "test-region"

    def __init__(self, test, *script):
        self.test, self.script, self.wire, self.connections = test, list(script), [], 0

    def send(self, utterance_id, language, timeout, release):
        self.connections += 1
        step = self.script.pop(0) if self.script else {}
        step.get("connecting", lambda: None)()
        key, audio = release()
        self.wire.append((key, audio, language))
        step.get("sent", lambda: None)()
        self.test.now += step.get("takes", 0)
        if "error" in step:
            raise step["error"]
        reply = rs.Reply(utterance_id, "book a visit", True, language, 1)
        return step.get("replies", lambda reply: [reply])(reply)


class Case(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root, self.rounds = Path(folder.name), 0
        self.addCleanup(setattr, sarvam_keys, "NOTES", sarvam_keys.NOTES)
        self.fresh()

    def fresh(self):
        """Everything approved and nothing spent, in a new folder."""
        self.rounds += 1
        self.folder = self.root / str(self.rounds)
        self.folder.mkdir()
        sarvam_keys.NOTES = self.folder / "keys.json"
        self.now = 1000.0
        self.policy = sr.Policy("public", True, "set-a")
        self.authorized, self.authorizations = True, 0
        self.local_calls = []
        self.file = self.folder / "approval.json"
        self.approve()
        self.wall = NOW
        self.ledger = rs.Ledger(self.folder / "spend.db", now=lambda: self.wall)
        self.ledger.create()
        self.settings = sr.Settings("sarvam", "local", frozenset({"sarvam"}), 1000, 1000)

    def approve(self, **changes):
        self.file.write_text(json.dumps({**APPROVED, **changes}))

    def set(self, **changes):
        self.policy = replace(self.policy, **changes)

    async def local(self, audio, language):
        self.local_calls.append(audio)
        return sr.Transcript("local words", True, 0.9, "hi")

    async def authorize(self):
        self.authorizations += 1
        return self.authorized

    def route(self, *script, call="call-1", **changes):
        self.provider = Provider(self, *script)
        options = {"approval": lambda: rs.read_approval(self.file, now=lambda: NOW), "ledger": self.ledger,
                   "policy": lambda: self.policy, "authorize": self.authorize, "env": KEYS, "clock": lambda: self.now}
        return sr.Route(call, changes.pop("settings", self.settings), changes.pop("local", self.local),
                        changes.pop("provider", self.provider), **{**options, **changes})

    async def hear(self, route, utterance="u1", audio=SECOND, language="en-IN", spoken=None):
        return await route.hear(utterance, audio, language, spoken or self.policy)

    def rows(self):
        with sqlite3.connect(self.folder / "spend.db") as db:
            rows = db.execute("SELECT * FROM remote_speech").fetchall()
        db.close()
        return rows

    async def assert_local(self, route, reason, sends=0, **arguments):
        heard = await self.hear(route, **arguments)
        self.assertEqual((heard.text, heard.provider, heard.reason, heard.repeat), ("local words", "local", reason, False))
        self.assertEqual((len(self.provider.wire), len(self.local_calls)), (sends, 1))
        return heard


class Allowed(Case):
    async def test_an_approved_public_utterance_is_sent_once_with_identity_finality_and_language(self):
        heard = await self.hear(self.route(), language="hi-IN")
        self.assertEqual(heard, sr.Heard("u1", "book a visit", True, "hi-IN", "sarvam"))
        self.assertEqual(self.provider.wire, [("sk-first-secret", SECOND, "hi-IN")])
        self.assertEqual((self.local_calls, self.ledger.spent("call-1")), ([], 10))

    async def test_the_language_the_provider_heard_is_kept(self):
        heard = await self.hear(self.route({"replies": lambda r: [r._replace(language="hi-IN")]}))
        self.assertEqual(heard.language, "hi-IN")
        heard = await self.hear(self.route({"replies": lambda r: [r._replace(language=None)]}, call="call-2"))
        self.assertEqual(heard.language, "en-IN")

    async def test_a_partial_is_never_a_final(self):
        heard = await self.hear(self.route({"replies": lambda r: [r._replace(text="book", final=False), r]}))
        self.assertEqual((heard.text, heard.final), ("book a visit", True))
        await self.assert_local(self.route({"replies": lambda r: [r._replace(final=False)]}, call="call-2"), "bad_reply", 1)


class Denied(Case):
    """Each condition alone keeps every byte here, whether it fails before connecting or at the last moment."""

    def failures(self):
        def stop():
            Path(str(self.file) + ".stop").touch()
        yield "private_stage", lambda: self.set(stage="identity")
        yield "private_stage", lambda: self.set(stage="digits")
        yield "private_stage", lambda: self.set(stage="codes")
        yield "unknown_stage", lambda: self.set(stage=None)
        yield "no_consent", lambda: self.set(consent=False)
        yield "no_consent", lambda: self.set(consent="yes")
        yield "not_synthetic", lambda: self.set(fixture="a real caller")
        yield "unknown_state", lambda: setattr(self, "policy", None)
        yield "killed", stop
        yield "not_approved", lambda: self.file.unlink()
        yield "not_approved", lambda: self.file.write_text("{")
        yield "not_approved", lambda: self.approve(expires="2026-01-01T00:00:00+00:00")
        yield "not_approved", lambda: self.approve(expires="2027-01-01T00:00:00")  # no time zone
        yield "not_approved", lambda: self.approve(service="another")
        yield "not_approved", lambda: self.approve(region="another")
        yield "not_approved", lambda: self.approve(price_micro_per_second=0)
        yield "not_approved", lambda: self.approve(per_call_micro=True)
        yield "no_budget", lambda: self.approve(per_call_micro=9)
        yield "no_budget", lambda: self.approve(per_day_micro=9)
        yield "no_budget", lambda: self.approve(per_call_micro=0)

    async def test_before_connecting(self):
        for number, (reason, fail) in enumerate(self.failures()):
            self.fresh()
            with self.subTest(number=number, reason=reason):
                route, spoken = self.route(), self.policy
                fail()
                await self.assert_local(route, reason, spoken=self.policy or spoken)
                self.assertEqual((self.provider.connections, self.ledger.spent()), (0, 0))

    async def test_while_connecting(self):
        for number, (reason, fail) in enumerate(self.failures()):
            self.fresh()
            with self.subTest(number=number, reason=reason):
                await self.assert_local(self.route({"connecting": fail}), reason)
                self.assertEqual((self.provider.connections, self.ledger.spent()), (1, 0))

    async def test_local_mode_touches_nothing_remote(self):
        def never(*_):
            raise AssertionError("local mode looked at the remote side")
        for settings in (sr.Settings.read({}), sr.Settings("sarvam", "local"), sr.Settings("local", "local", frozenset({"sarvam"}), 9, 9)):
            self.local_calls.clear()
            route = self.route(settings=settings, approval=never, policy=never, authorize=never, ledger=None)
            await self.assert_local(route, "remote_disabled")
            self.assertEqual(self.provider.connections, 0)

    async def test_a_failing_local_pass_never_goes_to_the_cloud(self):
        async def broken(audio, language):
            raise sr.Failed("unavailable")
        heard = await self.hear(self.route(settings=sr.Settings.read({}), local=broken))
        self.assertEqual((heard.text, heard.repeat, self.provider.connections), ("", True, 0))

    async def test_speech_captured_in_a_private_stage_is_not_sent_after_the_stage_ends(self):
        await self.assert_local(self.route(), "state_changed", spoken=replace(self.policy, stage="digits"))
        self.assertEqual(self.provider.connections, 0)

    async def test_the_server_must_agree_and_recently(self):
        self.authorized = False
        await self.assert_local(self.route(), "not_authorized")
        self.assertEqual(self.provider.connections, 0)
        self.local_calls.clear()
        self.authorized = True
        self.approve(seconds=60)  # a longer approval does not extend the hard limit
        await self.assert_local(self.route({"connecting": lambda: setattr(self, "now", self.now + 5)}, call="c2"), "timeout")

    async def test_a_hanging_authorization_is_bounded(self):
        self.approve(seconds=0.05)
        await self.assert_local(self.route(authorize=asyncio.Event().wait), "timeout")

    async def test_only_approved_key_names_are_used(self):
        self.approve(credentials=["SARVAM_API_KEY_3"])
        await self.hear(self.route())
        self.assertEqual(self.provider.wire[0][0], "sk-third-secret")
        self.approve(credentials=["HOME"])
        await self.assert_local(self.route(call="c2"), "not_approved")
        self.approve()
        self.local_calls.clear()
        await self.assert_local(self.route(call="c3", env={}), "no_key")

    async def test_a_key_withdrawn_while_connecting_is_not_used(self):
        await self.assert_local(self.route({"connecting": lambda: self.approve(credentials=["SARVAM_API_KEY_2"])}), "no_key")

    async def test_the_call_turning_private_while_the_record_is_busy(self):
        holds = self.ledger.holds

        def slow(*arguments):
            self.set(stage="digits")
            return holds(*arguments)
        self.ledger.holds = slow
        await self.assert_local(self.route(), "private_stage")

    async def test_a_kill_switch_that_cannot_be_read_counts_as_on(self):
        with mock.patch("engine.remote_speech.os.lstat", side_effect=PermissionError):
            await self.assert_local(self.route(), "killed")
        self.assertEqual(self.provider.connections, 0)

    async def test_a_dangling_link_is_still_a_kill_switch(self):
        Path(f"{self.file}.stop").symlink_to("nowhere")
        await self.assert_local(self.route(), "killed")

    async def test_unusable_audio_stays_here(self):
        for number, audio in enumerate((b"", b"\0", SECOND * 30)):
            self.local_calls.clear()
            await self.assert_local(self.route(call=str(number)), "bad_audio", audio=audio)


class Trouble(Case):
    async def test_failures_get_one_local_pass_and_the_call_stays_local(self):
        for number, (reason, step) in enumerate((
                ("timeout", {"takes": 3}),  # the late final is there, and is thrown away
                ("unavailable", {"error": ConnectionResetError("sk-first-secret")}),
                ("timeout", {"error": TimeoutError()}),
                ("rate_limited", {"error": sr.Failed("rate_limited")}),
                ("bad_reply", {"replies": lambda r: []}),
                ("bad_reply", {"replies": lambda r: None}),
                ("bad_reply", {"replies": lambda r: [r._replace(text="a\0b")]}),
                ("bad_reply", {"replies": lambda r: [r._replace(text="a" * 3001)]}),
                ("bad_reply", {"replies": lambda r: [r._replace(utterance_id="another")]}),
                ("bad_reply", {"replies": lambda r: [r._replace(language="fr-FR")]}),
                ("bad_reply", {"replies": lambda r: [r, r._replace(text="cancel it")]}))):
            with self.subTest(number=number, reason=reason):
                self.local_calls.clear()
                self.approve(per_day_micro=100000)
                route = self.route(step, call=f"call-{number}")
                heard = await self.assert_local(route, reason, sends=1)
                self.assertEqual((self.local_calls, heard.language), ([SECOND], "hi-IN"))
                self.local_calls.clear()
                await self.assert_local(route, "stopped", sends=1, utterance="u2")

    async def test_an_answer_without_words_gets_a_local_pass_but_does_not_end_the_trial(self):
        route = self.route({"replies": lambda r: [r._replace(text="  ")]})
        await self.assert_local(route, "no_words", sends=1)
        self.assertEqual((await self.hear(route, "u2")).provider, "sarvam")

    async def test_revoked_after_the_send_discards_the_answer_and_still_counts_the_cost(self):
        for number, change in enumerate(({"stage": "identity"}, {"consent": False}, {"fixture": None})):
            with self.subTest(change=change):
                self.local_calls.clear()
                self.policy = sr.Policy("public", True, "set-a")
                route = self.route({"sent": lambda: self.set(**change)}, call=f"call-{number}")
                heard = await self.hear(route)
                self.assertEqual((heard.provider, len(self.provider.wire), len(self.local_calls)), ("local", 1, 1))
                self.assertEqual(self.ledger.spent(f"call-{number}"), 10)

    async def test_revoked_while_the_cost_is_being_recorded(self):
        settle = self.ledger.settle

        def slow(*arguments):
            settle(*arguments)
            self.set(stage="identity")
        self.ledger.settle = slow
        await self.assert_local(self.route(), "private_stage", sends=1)

    async def test_without_a_local_answer_the_caller_is_asked_to_repeat(self):
        async def broken(audio, language):
            raise RuntimeError("words")
        for local in (None, broken):
            heard = await self.hear(self.route({"error": OSError()}, call=str(local), local=local))
            self.assertEqual(heard, sr.Heard("u1", "", True, "en-IN", "local", None, "unavailable", True))

    async def test_a_hung_provider_cannot_send_or_answer_after_the_deadline(self):
        for step in ("connecting", "sent"):
            with self.subTest(step=step):
                self.local_calls.clear()
                self.approve(seconds=2)
                go, done = threading.Event(), threading.Event()
                route = self.route({step: lambda: go.wait(5)}, call=step)
                send = self.provider.send

                def watched(*arguments):
                    try:
                        return send(*arguments)
                    finally:
                        done.set()
                self.provider.send = watched
                heard = await self.hear(route)
                go.set()
                self.assertTrue(await asyncio.to_thread(done.wait, 5))
                sent = step == "sent"
                self.assertEqual((heard.reason, len(self.local_calls), len(self.provider.wire)), ("timeout", 1, int(sent)))
                self.assertEqual(self.ledger.spent(step), 10 if sent else 0)

    async def test_the_same_final_is_delivered_once(self):
        route = self.route({"replies": lambda r: [r, r]})
        first, second = await asyncio.gather(self.hear(route), self.hear(route))
        self.assertEqual((first.text, second, await self.hear(route)), ("book a visit", None, None))
        self.assertEqual((len(self.provider.wire), self.local_calls), (1, []))

    async def test_a_cancelled_utterance_can_be_heard_again_but_not_sent_again(self):
        go = threading.Event()
        self.addCleanup(go.set)
        route = self.route({"sent": lambda: go.wait(5)})
        task = asyncio.create_task(self.hear(route))
        while not self.provider.wire:
            await asyncio.sleep(0.01)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        await self.assert_local(route, "duplicate", sends=1)
        self.assertEqual(self.ledger.spent(), 10)

    async def test_a_provider_cannot_retry_by_itself(self):
        route = self.route()

        def twice(utterance_id, language, timeout, release):
            self.provider.wire.append(release())
            release()
        self.provider.send = twice
        await self.assert_local(route, "already_sent", sends=1)


class Keys(Case):
    quota = {"error": sr.Failed("quota_exhausted")}

    async def test_an_exhausted_key_hands_over_and_goes_last_next_time(self):
        heard = await self.hear(self.route(self.quota))
        self.assertEqual((heard.provider, [sent[0] for sent in self.provider.wire]), ("sarvam", ["sk-first-secret", "sk-second-secret"]))
        self.assertEqual((self.authorizations, self.ledger.spent()), (2, 10))  # asked again, charged once
        await self.hear(self.route(call="call-2"))
        self.assertEqual(self.provider.wire[0][0], "sk-second-secret")

    async def test_every_condition_is_checked_again_after_a_key_change(self):
        for number, (reason, fail) in enumerate(Denied.failures(self)):
            self.fresh()
            with self.subTest(number=number, reason=reason):
                heard = await self.hear(self.route({**self.quota, "sent": fail}))
                self.assertEqual((heard.provider, len(self.provider.wire), len(self.local_calls)), ("local", 1, 1))
                self.assertEqual(self.ledger.spent(), 0)

    async def test_authorization_withdrawn_between_keys(self):
        route = self.route({**self.quota, "sent": lambda: setattr(self, "authorized", False)})
        await self.assert_local(route, "not_authorized", sends=1)

    async def test_all_keys_exhausted(self):
        await self.assert_local(self.route(self.quota, self.quota), "quota_exhausted", sends=2)
        self.assertEqual(self.ledger.spent(), 0)

    async def test_other_refusals_do_not_try_another_key(self):
        await self.assert_local(self.route({"error": sr.Failed("auth")}), "auth", sends=1)

    async def test_keys_and_words_stay_out_of_logs_reprs_errors_and_the_record(self):
        for number, step in enumerate(({}, {"error": RuntimeError("sk-first-secret book a visit")}, self.quota)):
            route = self.route(step, call=f"call-{number}")
            with self.assertLogs(level=logging.DEBUG) as logs:
                logging.debug("start")
                heard = await self.hear(route)
            seen = "".join(logs.output) + repr(route) + repr(vars(self.ledger)) + str(heard.reason) + str(self.rows())
            seen += f"{heard} {[key for key, _, _ in self.provider.wire]}" + self.file.read_text()
            for secret in (*KEYS.values(), "book a visit", "local words"):
                self.assertNotIn(secret, seen)


class Spend(Case):
    async def test_the_call_cap_the_daily_cap_and_the_environment_cap(self):
        self.approve(per_call_micro=20, per_day_micro=30)
        route = self.route()
        for utterance in "ab":
            self.assertEqual((await self.hear(route, utterance)).provider, "sarvam")
        self.assertEqual((await self.hear(route, "c")).reason, "no_budget")
        self.assertEqual((await self.hear(self.route(call="call-2"))).provider, "sarvam")
        self.assertEqual((await self.hear(self.route(call="call-3"))).reason, "no_budget")
        self.approve()
        small = replace(self.settings, per_call=9)
        self.assertEqual((await self.hear(self.route(call="call-4", settings=small))).reason, "no_budget")

    async def test_actual_usage_replaces_the_estimate_and_unknown_usage_does_not(self):
        audio = SECOND * 3
        for number, (seconds, spent) in enumerate(((2, 20), (None, 30), (-1, 30), (float("nan"), 30), ("2", 30))):
            step = {"replies": lambda r: [r._replace(seconds=seconds)]}
            await self.hear(self.route(step, call=str(number)), audio=audio)
            self.assertEqual(self.ledger.spent(str(number)), spent)

    async def test_a_charge_above_the_reservation_stops_every_later_call(self):
        await self.hear(self.route({"replies": lambda r: [r._replace(seconds=2)]}))
        self.assertEqual(self.ledger.spent(), 20)
        self.assertEqual((await self.hear(self.route(call="call-2"))).reason, "no_budget")

    async def test_the_reservation_exists_before_the_first_byte(self):
        found = []
        await self.hear(self.route({"connecting": lambda: found.append(self.ledger.spent())}))
        self.assertEqual(found, [10])

    async def test_calls_at_the_same_moment_cannot_share_the_last_of_the_budget(self):
        self.approve(per_day_micro=30)
        approval = rs.read_approval(self.file, now=lambda: NOW)
        states = await asyncio.gather(*[asyncio.to_thread(rs.Ledger(self.ledger.path, self.ledger.now).reserve,
                                                          f"r{n}", f"c{n}", 10, 100, approval.per_day) for n in range(6)],
                                      return_exceptions=True)
        self.assertEqual((states.count("reserved"), self.ledger.spent()), (3, 30))

    async def test_the_daily_cap_from_the_environment(self):
        await self.assert_local(self.route(settings=replace(self.settings, per_day=9)), "no_budget")

    async def test_the_daily_total_starts_again_at_midnight(self):
        self.approve(per_day_micro=10)
        self.wall = 1_798_070_399  # 23:59:59 UTC
        self.assertEqual((await self.hear(self.route(call="c1"))).provider, "sarvam")
        self.assertEqual((await self.hear(self.route(call="c2"))).reason, "no_budget")
        self.wall += 1
        self.assertEqual((await self.hear(self.route(call="c3"))).provider, "sarvam")
        self.assertEqual((await self.hear(self.route(call="c4"))).reason, "no_budget")

    def test_a_settled_reservation_does_not_allow_a_send(self):
        self.ledger.reserve("r1", "c1", 10, 100, 100)
        self.assertTrue(self.ledger.holds("r1", 100, 100))
        self.ledger.settle("r1", 10)
        self.assertFalse(self.ledger.holds("r1", 100, 100))

    async def test_a_missing_or_empty_record_denies_and_is_not_made_again(self):
        for path in (":memory:", self.folder, self.folder / "missing" / "x.db", self.ledger.path):
            self.local_calls.clear()
            if path == self.ledger.path:
                path.unlink()
            heard = await self.hear(self.route(ledger=rs.Ledger(path)))
            self.assertEqual((heard.provider, self.provider.wire, len(self.local_calls)), ("local", [], 1))
        self.assertFalse(self.ledger.path.exists())
        self.ledger.path.touch()
        self.assertEqual((await self.hear(self.route())).provider, "local")

    async def test_a_record_deleted_while_connecting_denies(self):
        await self.assert_local(self.route({"connecting": lambda: self.ledger.path.unlink()}), "unavailable")

    def test_making_the_record_twice_does_not_clear_it(self):
        self.ledger.reserve("r1", "c1", 10, 100, 100)
        with self.assertRaises(sqlite3.Error):
            self.ledger.create()
        self.assertEqual(self.ledger.spent(), 10)

    async def test_a_cost_that_cannot_be_recorded_stops_this_call_at_once_and_soon_every_call(self):
        def locked(*_):
            raise sqlite3.OperationalError("database is locked")
        self.ledger.settle, settle = locked, self.ledger.settle
        route = self.route()
        with self.assertLogs(level="WARNING"):
            await self.assert_local(route, "stopped", sends=1)
        self.ledger.settle = settle
        self.assertEqual((await self.hear(route, "u2")).reason, "stopped")
        self.assertEqual((len(self.provider.wire), self.ledger.spent()), (1, 10))
        self.wall += rs.UNSETTLED_SECONDS + 1
        self.assertEqual((await self.hear(self.route(call="call-2"))).reason, "no_budget")


class Socket:
    """Stands in for the TLS socket under the real http.client. Every byte sent is kept."""

    def __init__(self, status, body):
        self.sent, self.reply = b"", b"HTTP/1.1 %d X\r\nContent-Length: %d\r\n\r\n%s" % (status, len(body), body)

    def sendall(self, data):
        self.sent += data

    def makefile(self, mode):
        return io.BytesIO(self.reply)

    def close(self):
        pass


class Wire(Case):
    """The real adapter, transport and http.client. Only opening the TLS socket is replaced."""

    def setUp(self):
        super().setUp()
        self.sockets, self.status, self.connecting = [], 200, lambda: None
        test = self

        def connect(self):
            test.connecting()
            self.sock = Socket(test.status, b'{"transcript": "book a visit"}')
            test.sockets.append(self.sock)
        patcher = mock.patch("http.client.HTTPSConnection.connect", connect)
        patcher.start()
        self.addCleanup(patcher.stop)

    def real(self, **changes):
        return self.route(provider=rs.Sarvam("test-region"), **changes)

    async def test_a_connection_is_opened_only_for_an_allowed_utterance(self):
        for change in ({"stage": "digits"}, {"consent": False}, {"fixture": None}):
            self.fresh()
            self.set(**change)
            self.assertEqual((await self.hear(self.real())).provider, "local")
        self.fresh()
        self.assertEqual((await self.hear(self.real(settings=sr.Settings.read({})))).provider, "local")
        self.assertEqual(self.sockets, [])
        for language, code in (("en-IN", b"unknown"), ("hi-IN", b"hi-IN")):
            heard = await self.hear(self.real(call=language), language=language)
            self.assertEqual((heard.text, heard.provider, heard.language), ("book a visit", "sarvam", language))
            sent = self.sockets.pop().sent
            self.assertEqual((sent.count(b"POST /speech-to-text"), sent.count(SECOND), self.sockets), (1, 1, []))
            self.assertIn(b"api-subscription-key: sk-first-secret\r\n", sent)
            self.assertIn(b'name="language_code"\r\n\r\n' + code, sent)

    async def test_refusals_are_typed_and_only_402_uses_another_key(self):
        for status, reason, sends in ((429, "rate_limited", 1), (401, "auth", 1), (403, "auth", 1),
                                      (500, "unavailable", 1), (402, "quota_exhausted", 2)):
            self.status = status
            self.sockets.clear()
            self.assertEqual((await self.hear(self.real(call=str(status)))).reason, reason)
            self.assertEqual(len(self.sockets), sends)

    async def test_permission_withdrawn_while_connecting_sends_nothing(self):
        for reason, change in (("private_stage", lambda: self.set(stage="identity")),
                               ("killed", lambda: Path(f"{self.file}.stop").touch())):
            self.fresh()
            self.sockets.clear()
            self.connecting = change
            self.assertEqual((await self.hear(self.real())).reason, reason)
            self.assertEqual([socket.sent for socket in self.sockets], [b""])

    async def test_a_connect_that_outlasts_the_deadline_sends_nothing(self):
        self.approve(seconds=2)
        go, started = threading.Event(), threading.Event()
        self.addCleanup(go.set)
        self.connecting = lambda: (started.set(), go.wait(20))
        route, done = self.real(), threading.Event()
        send = route.provider.send

        def watched(*arguments):
            try:
                return send(*arguments)
            finally:
                done.set()
        route.provider.send = watched
        heard = await self.hear(route)
        self.assertEqual((heard.reason, len(self.local_calls), started.is_set()), ("timeout", 1, True))
        go.set()  # the connection opens now, with the call still public and approved
        self.assertTrue(await asyncio.to_thread(done.wait, 20))
        self.assertEqual([socket.sent for socket in self.sockets], [b""])
        self.assertEqual(self.ledger.spent(), 0)


class Recognizer(Case):
    """The route inside the recognizer the worker really uses, through its existing `cloud` seam."""

    def recognizer(self, *script):
        from livekit import rtc
        from local_speech import LocalRecognizer
        from livekit.agents import stt
        self.trial = rs.Trial(self.route(*script, local=None), lambda: ("u1", self.policy))
        recognizer = LocalRecognizer("en-IN", {}, cloud=self.trial)
        recognizer.decode = mock.Mock(return_value=stt.SpeechData(language="en", text="local words"))
        frame = rtc.AudioFrame(SECOND, 16000, 1, 16000)
        return recognizer, lambda: recognizer._recognize_impl([frame])

    async def test_a_remote_answer_needs_no_local_pass_and_the_same_audio_is_never_sent_again(self):
        recognizer, listen = self.recognizer()
        self.assertEqual((await listen()).alternatives[0].text, "book a visit")
        recognizer.decode.assert_not_called()
        self.assertEqual((await listen()).alternatives[0].text, "local words")
        self.assertEqual(len(self.provider.wire), 1)

    async def test_a_denied_or_failed_send_gets_exactly_one_local_pass(self):
        for step, change, sends in (({"error": OSError()}, {}, 1), ({}, {"stage": "identity"}, 0)):
            self.set(**change)
            recognizer, listen = self.recognizer(step)
            self.trial.route.call_id = f"call-{sends}"
            self.assertEqual((await listen()).alternatives[0].text, "local words")
            self.assertEqual((recognizer.decode.call_count, len(self.provider.wire)), (1, sends))

    async def test_a_language_switch_keeps_the_route(self):
        recognizer, listen = self.recognizer()
        recognizer.set_language("hi-IN")
        await listen()
        self.assertEqual(self.provider.wire[0][2], "hi-IN")
        recognizer.set_language("en-IN")
        self.assertIs(recognizer.cloud, self.trial)


class Private(unittest.TestCase):
    def test_words_do_not_show_in_reprs(self):
        for value in (sr.Transcript("my words", True), sr.Heard("u1", "my words", True, "en-IN", "local"),
                      rs.Reply("u1", "my words", True)):
            self.assertNotIn("my words", f"{value} {value!r} {[value]}")


if __name__ == "__main__":
    unittest.main()
