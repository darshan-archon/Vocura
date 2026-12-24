import asyncio
import os
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from livekit import api
import triage
import jwt
from uuid import uuid4
from test_escalation import ControlledMediaCase
from accounts import create


class SupervisionTests(ControlledMediaCase):
    def setUp(self):
        super().setUp()
        self.lead = (os.environ["SUPERVISOR_LOGIN"],os.environ["SUPERVISOR_PASSWORD"])
        self.desk = (os.environ["RECEPTION_LOGIN"],os.environ["RECEPTION_PASSWORD"])
        self.nurse = ("test-"+uuid4().hex,"fixture-password")
        create(self.db,self.nurse[0],"receptionist",self.nurse[1])
        self.url = f"/api/staff/calls/{self.call}/supervision"
        self.back = f"/api/staff/calls/{self.call}/handback"

    def action(self,mode,auth):
        return self.client.post(self.url,auth=auth,json={"mode":mode},headers={"X-Desk-Session":str(self.call)})

    def confirm(self):
        self.db.execute("UPDATE handoffs SET joined_at=now() WHERE call_id=%s",(self.call,))
        self.client.post(f"/api/staff/handoffs/{self.call}/communication",auth=self.lead,
                         headers={"X-Desk-Session":str(self.call)},
                         json={"action":"confirmed","attempt":self.packet()["attempt"]}).raise_for_status()

    def test_grants_for_every_desk_and_nobody_else(self):
        for mode in ("listen","join","takeover"):
            self.assertEqual(self.action(mode,None).status_code,401)
            self.assertEqual(self.action(mode,("nobody-"+uuid4().hex,"x")).status_code,401)
        for mode, auth in (("listen",self.desk),("join",self.nurse)):
            response=self.action(mode,auth)
            response.raise_for_status()
            grant=jwt.decode(response.json()["token"],os.environ["LIVEKIT_API_SECRET"],algorithms=["HS256"],leeway=5)["video"]
            self.assertEqual(grant["room"],str(self.call))
            self.assertTrue(grant["canSubscribe"])
            self.assertEqual(grant["canPublish"],mode=="join")
            self.assertFalse(grant["canPublishData"])
            if mode=="join": self.assertEqual(grant["canPublishSources"],["microphone"])
        self.assertEqual(self.db.execute("SELECT paused FROM calls WHERE id=%s",(self.call,)).fetchone(),(False,))
        self.assertIsNone(self.db.execute("SELECT 1 FROM handoffs WHERE call_id=%s",(self.call,)).fetchone())
        self.db.execute("UPDATE calls SET closed_at=now() WHERE id=%s",(self.call,))
        for mode in ("listen","join","takeover"):
            self.assertEqual(self.action(mode,self.lead).status_code,409)

    def test_explicit_resolution_and_handback(self):
        self.action("takeover",self.lead).raise_for_status()
        self.assertTrue(self.db.execute("SELECT paused FROM calls WHERE id=%s",(self.call,)).fetchone()[0])
        self.assertEqual(self.client.post(self.back,auth=self.desk).status_code,409)  # resolve first
        self.assertEqual(self.client.post(self.back,auth=self.lead).status_code,409)
        self.confirm()
        self.client.post(f"/api/staff/handoffs/{self.call}/resolve",auth=self.lead,headers={"X-Desk-Session":str(self.call)},json={"note":"Returned to patient reception"}).raise_for_status()
        self.assertTrue(self.db.execute("SELECT paused FROM calls WHERE id=%s",(self.call,)).fetchone()[0])
        key = uuid4()
        self.assertEqual(self.turn("book an appointment",key),"")
        self.client.post(self.back,auth=self.lead).raise_for_status()
        self.assertEqual(self.turn("book an appointment",key),"")
        self.assertIn("confirm to book",self.turn("book an appointment"))
        self.turn("I have chest pain")
        self.assertEqual(self.client.post(self.back,auth=self.lead).status_code,409)
        self.assertEqual(self.packet()["urgency"],"Urgent")

    def test_observer_lifecycle_is_independent_and_audited_once(self):
        participant = SimpleNamespace(state=api.ParticipantInfo.ACTIVE)
        get = AsyncMock(return_value=participant)
        room = SimpleNamespace(room=SimpleNamespace(get_participant=get,remove_participant=AsyncMock()))
        def observe(connected=False,expired=False,closed=False,ended=False):
            asyncio.run(triage.inspect_observer(room,(identity,self.call,mode,self.lead[0],connected,expired,closed,ended)))
        for mode in ("listen","join"):
            token = self.action(mode,self.lead).json()["token"]
            identity = jwt.decode(token,options={"verify_signature":False})["sub"]
            participant.state = api.ParticipantInfo.ACTIVE
            observe()
            observe()
            get.side_effect = TimeoutError
            observe(connected=True)
            self.assertIsNone(self.db.execute("SELECT ended_at FROM supervision_sessions WHERE identity=%s",(identity,)).fetchone()[0])
            get.side_effect = None
            participant.state = api.ParticipantInfo.DISCONNECTED
            observe(connected=True)
            observe(connected=True)
            participant.state = api.ParticipantInfo.ACTIVE
            observe(connected=True,ended=True)
            observe(connected=True,closed=True)
        mode = "listen"
        participant.state = api.ParticipantInfo.DISCONNECTED
        token = self.action(mode,self.lead).json()["token"]
        identity = jwt.decode(token,options={"verify_signature":False})["sub"]
        observe(expired=True)
        kinds = [r[0] for r in self.db.execute("SELECT kind FROM call_events WHERE call_id=%s ORDER BY seq",(self.call,))]
        self.assertEqual(kinds,["supervision.granted","supervision.connected","supervision.left","supervision.connected","supervision.left"]*2+
                         ["supervision.granted","supervision.failed"])
        self.assertFalse(self.db.execute("SELECT paused FROM calls WHERE id=%s",(self.call,)).fetchone()[0])

    def test_stale_join_cannot_bypass_staff_request(self):
        self.turn("Speak to staff")
        self.assertEqual(self.action("join",self.lead).status_code,409)
        self.assertTrue(self.packet()["canAccept"])
        self.assertIsNone(self.packet()["owner"])
        self.assertFalse(self.db.execute("SELECT 1 FROM supervision_sessions WHERE call_id=%s", (self.call,)).fetchone())

    def test_takeover_respects_whoever_accepted_the_urgent_caller(self):
        self.turn("I have chest pain")
        self.client.post(f"/api/staff/handoffs/{self.call}/accept",auth=self.nurse).raise_for_status()
        self.assertEqual(self.action("takeover",self.lead).status_code,409)
        self.action("listen",self.lead).raise_for_status()
        self.assertEqual(self.packet()["phase"],"accepted")
        self.assertEqual(self.client.post(self.back,auth=self.lead).status_code,409)

    def test_second_episode_retires_old_identity_even_if_it_reconnects(self):
        def identity():
            token = self.action("takeover",self.lead).json()["token"]
            return jwt.decode(token,options={"verify_signature":False})["sub"]
        old = identity()
        self.confirm()
        self.client.post(f"/api/staff/handoffs/{self.call}/resolve",auth=self.lead,headers={"X-Desk-Session":str(self.call)},json={"note":"Completed"}).raise_for_status()
        self.client.post(self.back,auth=self.lead).raise_for_status()
        new = identity()
        self.assertNotEqual(old,new)
        self.assertEqual(identity(),new)
        room = SimpleNamespace(get_participant=AsyncMock(),remove_participant=AsyncMock())
        with patch("triage.microphone_connected",new=AsyncMock(return_value=False)):
            asyncio.run(triage.refresh(SimpleNamespace(room=room)))
        removed = [args.args[0].identity for args in room.remove_participant.await_args_list]
        self.assertIn(old,removed)
        self.assertNotIn(new,removed)

    def test_routine_fallback_stays_open_to_every_desk_and_failed_claim_can_retry(self):
        self.turn("Speak to staff")
        self.db.execute("UPDATE handoffs SET requested_at=now()-interval '2 minutes' WHERE call_id=%s",(self.call,))
        asyncio.run(triage.inspect_routine(None,self.call,None))
        self.assertEqual(self.packet()["phase"],"fallback")
        accept = f"/api/staff/handoffs/{self.call}/accept"
        self.client.post(accept,auth=self.lead).raise_for_status()
        self.assertEqual(self.client.post(accept,auth=self.desk).status_code,403)  # taken by someone else
        self.db.execute("UPDATE handoffs SET accepted_at=now()-interval '2 minutes' WHERE call_id=%s",(self.call,))
        asyncio.run(triage.inspect_routine(SimpleNamespace(room=SimpleNamespace(get_participant=AsyncMock(side_effect=TimeoutError))),self.call,self.lead[0]))
        packet = self.packet()
        self.assertEqual(packet["phase"],"fallback")
        self.assertIsNone(packet["owner"])
        self.client.post(accept,auth=self.lead).raise_for_status()
        self.assertEqual(self.packet()["phase"],"accepted")

    def test_disabled_account_loses_live_listening_access(self):
        account = ("observer-"+uuid4().hex,"fixture-password")
        create(self.db,account[0],"receptionist",account[1])
        identity = jwt.decode(self.action("listen",account).json()["token"],options={"verify_signature":False})["sub"]
        room = SimpleNamespace(get_participant=AsyncMock(return_value=SimpleNamespace(state=api.ParticipantInfo.ACTIVE)),
                               remove_participant=AsyncMock())
        asyncio.run(triage.refresh(SimpleNamespace(room=room)))
        self.db.execute("UPDATE staff_accounts SET active=false WHERE username=%s",(account[0],))
        asyncio.run(triage.refresh(SimpleNamespace(room=room)))
        self.assertIn(identity,[args.args[0].identity for args in room.remove_participant.await_args_list])
        self.assertIsNotNone(self.db.execute("SELECT ended_at FROM supervision_sessions WHERE identity=%s",(identity,)).fetchone()[0])
        self.assertIn(self.action("listen",account).status_code,(401,403))
