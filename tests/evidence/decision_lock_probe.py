"""Distinguish coincident change-feed HTTP from synchronous calls under the turn lock.

Forces one overlap in a throwaway lab without editing the original regression test.
"""
from contextlib import ExitStack
from pathlib import Path
import json
import os
import sys
import unittest


def isolated():
    if os.getenv("PGHOST")!="db" or not os.environ["PGDATABASE"].startswith("synthetic_v3_"):
        raise RuntimeError("Synthetic database required")
    import threading
    from concurrent.futures import ThreadPoolExecutor
    from unittest.mock import patch
    import hospital_link
    import main
    import psycopg
    from test_control import Controlled
    import httpx

    class Collision(Controlled):
        def test_change_monitor(self):
            self.new_call()
            record=[]
            thread=None
            original=main.locked_turn
            handler=self.hospital.handle
            forced=False

            def observe(request):
                # Reproduce the old observer's query on a separate connection.
                with psycopg.connect() as db:
                    try:
                        db.execute("SELECT 1 FROM calls WHERE id=%s FOR UPDATE NOWAIT",(self.call,))
                        busy=False
                    except psycopg.errors.LockNotAvailable:
                        busy=True
                if request.url.path.endswith("/changes"):
                    record.append(dict(path=request.url.path,method=request.method,
                        row_busy=busy,on_turn_thread=thread==threading.get_ident()))
                return handler(request)

            def stall(*args,**kwargs):
                nonlocal forced,thread
                if not forced:
                    forced=True
                    thread=threading.get_ident()
                    with ThreadPoolExecutor(1) as executor:
                        # The same independent job run by hospital_link.follow().
                        executor.submit(hospital_link.step).result(timeout=10)
                return original(*args,**kwargs)

            with patch.object(main,"locked_turn",stall),patch.object(hospital_link,"transport",httpx.MockTransport(observe)):
                reply=self.say("eye clinic earliest")
            self.assertTrue(self.offered(),reply["reply"])
            self.assertEqual(self.booked(),0)
            self.assertTrue(any(r["row_busy"] and not r["on_turn_thread"] for r in record))
            self.assertFalse(any(r["on_turn_thread"] for r in record))
            print(json.dumps(dict(forced_overlap=record,offer=True,writes=self.booked())),flush=True)
    if not unittest.TextTestRunner().run(unittest.TestSuite([Collision("test_change_monitor")])).wasSuccessful():
        raise SystemExit(1)


def main():
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    import v3_lab as lab
    with ExitStack() as stack:
        lab.docker("network","create","--internal",lab.LAB)
        stack.callback(lab.docker,"network","rm",lab.LAB)
        lab.docker("run","--pull=never","-d","--rm","--network",lab.LAB,"--name",lab.LAB+"-db",
            "--network-alias","db","--tmpfs","/var/lib/postgresql/data:rw","-e","POSTGRES_HOST_AUTH_METHOD=trust",lab.DB)
        stack.callback(lab.stop,lab.LAB+"-db")
        lab.ready(lab.LAB+"-db","pg_isready","-h","127.0.0.1","-U","postgres")
        lab.service("api",lab.FIXTURE|lab.OFFLINE|dict(PGDATABASE=lab.database(),MAX_ACTIVE_CALLS=100,
            CALLS_WITHOUT_DEVICE_PER_MINUTE=1000,MAX_CALLS_PER_MINUTE=1000,CALLS_PER_ADDRESS_PER_MINUTE=1000),
            "-","inside",extra=["-i"],stdin=Path(__file__).read_bytes())


if __name__=="__main__":
    isolated() if sys.argv[1:]==["inside"] else main()
