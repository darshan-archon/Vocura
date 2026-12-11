import os
from pathlib import Path
from uuid import uuid4
from secrets import token_hex
from registry import hashed
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

import demo_source
from test_visits import VisitCase


class SourceTests(VisitCase):
    def start_source(self,name):
        path = Path(self.enterContext(TemporaryDirectory()))/"status.db"
        demo_source.initialize(path)
        source = demo_source.server(path,("127.0.0.1",0))
        thread = Thread(target=source.serve_forever,daemon=True)
        thread.start()
        def stop():
            source.shutdown()
            source.server_close()
            thread.join()
        self.addCleanup(stop)
        url = f"http://127.0.0.1:{source.server_port}/visits"
        self.enterContext(patch.dict(os.environ,{name+"_STATUS_URL":url}))
        return path, stop, url

    def test_independent_outages_and_recovery(self):
        lab,stop_lab,lab_url = self.start_source("LAB")
        billing,stop_billing,_ = self.start_source("BILLING")
        demo_source.update(billing,self.ref,"Payment due")
        self.assertIn("no verified report",self.verify("Where is my report?","status"))
        demo_source.update(lab,self.ref,"Processing")
        prior = self.turn("Where is my report?")
        self.assertIn("Processing",prior)
        self.assertIn("Last updated",prior)
        stop_lab()
        cached = self.turn("Where is my report?")
        self.assertIn("source is unavailable",cached)
        self.assertIn(prior,cached)
        demo_source.update(billing,self.ref,"Settled")
        bill = self.turn("What is my bill status?")
        self.assertIn("Settled",bill)
        self.assertNotIn("unavailable",bill)
        stop_billing()
        self.assertIn(bill,self.turn("What is my bill status?"))
        demo_source.update(lab,self.ref,"Ready for collection")
        # Restart the same source at the same URL, retaining the source database.
        port = int(lab_url.split(":")[-1].split("/")[0])
        with demo_source.server(lab,("127.0.0.1",port)) as restored:
            worker=Thread(target=restored.serve_forever,daemon=True)
            worker.start()
            try:
                recovered=self.turn("Where is my report?")
                self.assertIn("Ready for collection",recovered)
                self.assertNotIn("unavailable",recovered)
            finally:
                restored.shutdown()
                worker.join()

    def test_web_reads_only_verified_visit_and_clears_missing_records(self):
        lab,_,_=self.start_source("LAB")
        ticket,token=uuid4(),token_hex(32)
        self.db.execute("""INSERT INTO registry_requests(id,secret_hash,mode,full_name,name_key,birth_date,
            email,state,patient_no) SELECT %s,%s,'lookup','Example','example','1990-01-01','','verified',patient_no
            FROM demo_patients WHERE origin_call=%s""",(ticket,hashed(token),self.call))
        endpoint=f"/api/registry/requests/{ticket}/records/report"
        valid={"X-Registry-Token":token}
        self.assertEqual(404,self.client.get(endpoint,headers={"X-Registry-Token":token_hex(32)}).status_code)
        demo_source.update(lab,self.ref,"Processing")
        first=self.client.get(endpoint,headers=valid).json()
        self.assertEqual((first["status"],first["source"],first["unavailable"]),("Processing","Lab",False))
        self.assertTrue(first["updated_at"])
        # An authoritative absence supersedes the earlier cached result.
        import sqlite3
        from contextlib import closing
        with closing(sqlite3.connect(lab)) as db,db:
            db.execute("DELETE FROM records WHERE reference=?",(self.ref,))
        missing=self.client.get(endpoint,headers=valid).json()
        self.assertEqual((missing["status"],missing["updated_at"],missing["unavailable"]),(None,None,False))

    def test_outage_before_first_read(self):
        _,stop,_=self.start_source("LAB")
        stop()
        reply=self.verify("Where is my report?","status")
        self.assertIn("source is unavailable",reply)
        self.assertIn("no verified report",reply)
        self.assertNotIn("Last updated",reply)
