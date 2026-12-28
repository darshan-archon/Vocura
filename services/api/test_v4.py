import base64
import os
import time
from uuid import uuid4
from unittest.mock import patch,Mock

import jwt
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
from test_escalation import ReceptionApiCase
import v4


def enc(data):
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


class Integration(ReceptionApiCase):
    def test_gpu_fallback(self):
        import model_gate as gate
        import httpx
        host="https://gpu.example.com"
        self.enterContext(patch.dict(os.environ,VOCURA_ENV="development",VOCURA_SYNTHETIC_GPU="1",
            VOCURA_GPU_URL=host,VOCURA_GPU_TOKEN="a"*48,OLLAMA_URL="http://local"))
        self.enterContext(patch.object(gate,"_remote_retry_at",0))
        body={"model":gate.model()}
        req=httpx.Request("POST",host)
        good=httpx.Response(200,json={**body,"done":True,"message":{"content":"hello"}},request=req)
        with patch("model_gate.httpx.post",side_effect=[good,httpx.ReadTimeout("gone"),good,good]) as send:
            for _ in range(3):
                self.assertIs(gate.post(body,5,True,None),good)
            self.assertEqual([x.args[0] for x in send.call_args_list],
                [host+"/api/chat"]*2+["http://local/api/chat"]*2)
            self.assertNotIn("headers",send.call_args.kwargs)
        with patch.dict(os.environ,VOCURA_ENV="production"):
            self.assertIsNone(gate.remote_config())

    def test_google_binding(self):
        self.enterContext(patch.dict(os.environ,SUPABASE_URL="https://testing.supabase.co",
                                    SUPABASE_PUBLISHABLE_KEY="sb_publishable_test"))
        key=ec.generate_private_key(ec.SECP256R1())
        signer=self.enterContext(patch("v4.signing_keys"))
        signer.return_value.get_signing_key_from_jwt.return_value=Mock(key=key.public_key(),algorithm_name="ES256")
        user=str(uuid4())
        data=dict(sub=user,session_id=str(uuid4()),iss=v4.project()["url"]+"/auth/v1",
                  exp=int(time.time())+90,iat=int(time.time()),aud="authenticated",is_anonymous=False,role="authenticated")
        remote=self.enterContext(patch("v4.httpx.get"))
        remote.return_value.json.return_value={"id":user,"email_confirmed_at":"today","app_metadata":{"provider":"google"}}
        def get(private=key,**kw):
            token=jwt.encode({**data,**kw},private,algorithm="ES256",headers={"kid":"local"})
            return self.client.get("/api/account/me",headers={"Authorization":"Bearer "+token})
        self.assertFalse(get().json()["verifiedPatient"])
        for invalid in (dict(exp=1),dict(iss="https://other"),dict(aud="staff"),dict(sub="bad"),
                        dict(private=ec.generate_private_key(ec.SECP256R1()))):
            self.assertEqual(get(**invalid).status_code,401)
        self.assertEqual(get(role="supervisor").status_code,403)
        remote.return_value.json.return_value["id"]=str(uuid4())
        self.assertEqual(get().status_code,403)
        self.assertEqual(self.client.get("/api/staff/notices",headers={"Authorization":"Bearer bogus"}).status_code,401)

    def test_encrypted_generic_push_does_not_follow_redirects(self):
        import requests
        key=ec.generate_private_key(ec.SECP256R1())
        peer=ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(Encoding.X962,PublicFormat.UncompressedPoint)
        device=dict(endpoint="https://fcm.googleapis.com/send/test",keys=dict(auth=enc(bytes(16)),p256dh=enc(peer)))
        reply=requests.Response()
        reply.status_code=201
        with patch.dict(os.environ,VAPID_PRIVATE_KEY=enc(key.private_numbers().private_value.to_bytes(32,"big")),
                        VAPID_CONTACT="mailto:dev@example.com"),patch.object(requests.Session,"post",return_value=reply) as send:
            self.assertEqual(v4.deliver(device),201)
            self.assertFalse(send.call_args.kwargs["allow_redirects"])
            self.assertNotIn(b"desk",send.call_args.kwargs["data"])

    def test_inbox_dedup_revocation(self):
        auth=os.environ["RECEPTION_LOGIN"],os.environ["RECEPTION_PASSWORD"]
        r=self.client.get("/api/staff/session",auth=auth,headers={"X-Vocura-Client":"console"})
        headers={"X-Desk-Ticket":r.headers["x-desk-ticket"]}
        self.db.execute("INSERT INTO handoffs(call_id,reason) VALUES(%s,'test')",(self.call,))
        def inbox():
            return self.client.get("/api/staff/notices",headers=headers).json()["items"]
        item=inbox()[0]
        self.assertFalse(item["read"])
        self.client.post("/api/staff/notices/"+item["id"]+"/read",headers=headers).raise_for_status()
        self.assertTrue(inbox()[0]["read"])
        self.db.execute("UPDATE handoffs SET triage_at=now() WHERE call_id=%s",(self.call,))
        self.assertFalse(inbox()[0]["read"])
        self.assertTrue(inbox()[0]["urgent"])
        self.client.post("/api/staff/notices/read",json=[item["id"]],headers=headers).raise_for_status()
        self.assertFalse(inbox()[0]["read"])
        self.client.post("/api/staff/notices/read",json=[inbox()[0]["id"]],headers=headers).raise_for_status()
        self.assertTrue(inbox()[0]["read"])
        private=ec.generate_private_key(ec.SECP256R1())
        key=private.public_key().public_bytes(Encoding.X962,PublicFormat.UncompressedPoint)
        self.enterContext(patch.dict(os.environ,VAPID_CONTACT="mailto:dev@example.com",
            VAPID_PUBLIC_KEY=enc(key),VAPID_PRIVATE_KEY=enc(private.private_numbers().private_value.to_bytes(32,"big"))))
        with patch.dict(os.environ,VAPID_PRIVATE_KEY=enc(bytes(32))):
            self.assertIsNone(v4.push_key())
        with patch.dict(os.environ,VAPID_PUBLIC_KEY=enc(bytes(65))):
            self.assertIsNone(v4.push_key())
        device=dict(endpoint="https://fcm.googleapis.com/send/test",keys=dict(auth=enc(bytes(16)),p256dh=enc(key)))
        for url in ("http://localhost","https://fcm.googleapis.com.other.test/a","https://push.apple.com@localhost/b"):
            self.assertEqual(self.client.put("/api/staff/device",json={**device,"endpoint":url},headers=headers).status_code,422)
        with patch("v4.deliver",return_value=201) as send:
            self.client.put("/api/staff/device",json=device,headers=headers).raise_for_status()
            v4.dispatch()
            v4.dispatch()
            send.assert_called_once()
            self.client.delete("/api/staff/session",headers=headers).raise_for_status()
            self.assertFalse(self.db.execute("SELECT 1 FROM desk_devices").fetchone())
            self.assertEqual(self.client.get("/api/staff/notices",headers=headers).status_code,401)
