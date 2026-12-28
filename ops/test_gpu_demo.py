from unittest import TestCase,main
from unittest.mock import patch
from threading import Thread
import http.client,json
import gpu_demo as gpu


class Proxy(TestCase):
    def test_gateway(self):
        with gpu.ThreadingHTTPServer(("127.0.0.1",0),gpu.Gateway) as server:
            server.token="a"*40
            Thread(target=server.serve_forever,daemon=True).start()
            def request(path,body=None,auth=True):
                conn=http.client.HTTPConnection(*server.server_address,timeout=2)
                conn.request("POST" if body else "GET",path,json.dumps(body) if body else None,
                    {"Authorization":"Bearer "+server.token} if auth else {})
                with conn.getresponse() as res:
                    res.read()
                    return res.status
            try:
                with patch.object(gpu,"upstream") as call:
                    self.assertEqual(request("/health",auth=False),401)
                    call.return_value={"models":[{"name":gpu.MODEL}]}
                    self.assertEqual(request("/health"),200)
                    body={"model":gpu.MODEL,"stream":False,"messages":[{"role":"user","content":"hello"}]}
                    self.assertEqual(request("/api/chat",body,False),401)
                    self.assertEqual(request("/api/pull",body),404)
                    self.assertEqual(request("/api/chat",{**body,"model":"other"}),400)
                    call.return_value={"model":gpu.MODEL,"done":True,"message":{"content":"hi"}}
                    self.assertEqual(request("/api/chat",body),200)
                    call.side_effect=TimeoutError()
                    self.assertEqual(request("/api/chat",body),503)
            finally:
                server.shutdown()


if __name__=="__main__":
    main()
