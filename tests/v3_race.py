"""One hundred seeded two-request races against an isolated API database.
No live hospital, provider or user media. Run inside the lab described in docs.
"""
from concurrent.futures import ThreadPoolExecutor
import os
import random
import threading
import time
import unittest
from uuid import uuid4

if (not os.getenv("PGDATABASE","").startswith("synthetic_v3_")
        or os.getenv("PGHOST") != "db" or os.getenv("HOSPITAL_API_URL")):
    raise SystemExit("Disposable, isolated Vocura lab required")

from test_control import Controlled, SERVICE


class Race(Controlled):
    def test_replacement(self):
        with ThreadPoolExecutor(2) as pool:
            for seed in range(100):
                rng = random.Random(seed)
                self.new_call()
                def claim():
                    return self.client.post(f"/internal/calls/{self.call}/owner",headers=SERVICE).json()["epoch"]
                old = claim()
                offer = self.say("eye clinic earliest",epoch=old)
                self.assertIn("Ophthalmology",offer["reply"],seed)
                offered = self.last
                current = claim()
                delays = [rng.random() / 100 for _ in range(2)]
                barrier = threading.Barrier(2)
                def submit(which, epoch, words):
                    packet = dict(call_id=self.call, turn_id=str(uuid4()), text=words, owner_epoch=epoch,
                                  heard=dict(turn_id=offered, phase="completed", after_playout=True))
                    barrier.wait(timeout=10)
                    time.sleep(delays[which])
                    return self.client.post("/internal/turn",headers=SERVICE,json=packet)
                stale = pool.submit(submit,0,rng.choice([old,None,current+1]),"yes confirm")
                warning = pool.submit(submit,1,current,"my father is unconscious")
                first,second = stale.result(timeout=20),warning.result(timeout=20)
                self.assertEqual(first.status_code,200,seed)
                self.assertEqual(first.json()["reply"],"",seed)
                self.assertEqual(second.status_code,200,seed)
                self.assertTrue(second.json()["triage"],seed)
                self.assertEqual((self.booked(),len(self.at_hospital())),(0,0),seed)
                self.assertEqual(self.db.execute("""SELECT count(*) FROM handoffs WHERE call_id=%s
                    AND triage_at IS NOT NULL""",(self.call,)).fetchone(),(1,),seed)
                self.replays()
                if (seed+1)%20 == 0:
                    print("completed",seed+1,flush=True)


unittest.main()
