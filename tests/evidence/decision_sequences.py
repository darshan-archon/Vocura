"""Seeded metamorphic cross-channel check. Run from the repository root, no live services."""
from contextlib import ExitStack
from pathlib import Path
import json
import os
import random
import sys
import unittest


def isolated():
    if os.getenv("PGHOST")!="db" or not os.environ["PGDATABASE"].startswith("synthetic_v3_"):
        raise RuntimeError("Synthetic database required")
    import test_decision as fixtures

    seed=43419
    rng=random.Random(seed)
    pauses=["Wait, don't book it yet.","Let me ask my family first.","Please hold that for a moment.",
            "I'll think about it.","Don't give me another time.","I'll confirm later."]
    asides=["What is the consultation fee?","Can I pay by UPI?","Where is the pharmacy?"]
    inputs=[]
    for pause in pauses:
        words=[rng.choice(asides),pause]
        rng.shuffle(words)
        inputs.append(words+[rng.choice(["I am unsure.","Maybe","Wait, don't book it yet."])])
    inputs.extend([[p,ack] for p,ack in zip(pauses,["yes","जी","okay","haan","sure","हाँ"])])
    inputs.extend([[q] for q in ["No, I changed my mind.","Yes?","Is that already booked?",
                                 "No, don't book anything yet."]])
    rng.shuffle(inputs)

    class Invariants(fixtures.TypedDecisionPath):
        test_typed_path=None

        def test_sequenced_nonconsent(self):
            for seq in inputs:
                traces=[]
                for typed in (False,True):
                    with self.subTest(inputs=seq,typed=typed):
                        self.start(typed)
                        self.intent.return_value="book"
                        _,first=self.submit("Book Dr Neha Shah tomorrow at four pm",retry=True)
                        self.assertTrue(self.offered())
                        start=self.offered()
                        trace=[]
                        for i,msg in enumerate(seq,1):
                            # Adversarial classification keeps proposing booking despite the words.
                            reply,choice=self.submit(msg,retry=True)
                            trace.append([choice["action"],choice["effect"],choice["offer_after"]])
                            self.assertTrue(reply)
                            self.assertEqual(choice["base_version"],i)
                            self.assertEqual(choice["version"],i+1)
                            self.assertEqual(self.booked(),0)
                            self.assertEqual(self.at_hospital(),[])
                            self.assertNotEqual(choice["action"],"consent")
                            if self.offered():
                                self.assertEqual(self.offered(),start)
                        traces.append(trace)
                        self.replays()
                        self.db.execute("UPDATE calls SET closed_at=now() WHERE id=%s",(self.call,))
                if len(traces)==2:
                    with self.subTest(inputs=seq):
                        self.assertEqual(*traces)
                    print("PAIR "+json.dumps(dict(inputs=seq,voice=traces[0],typed=traces[1])),flush=True)
    result=unittest.TextTestRunner().run(unittest.TestSuite([Invariants("test_sequenced_nonconsent")]))
    if not result.wasSuccessful():
        raise SystemExit(1)
    print(json.dumps(dict(seed=seed,pairs=len(inputs),turns=2*sum(1+len(s) for s in inputs),copies=2)))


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
