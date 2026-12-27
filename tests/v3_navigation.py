"""Run only via tests/v3_lab.py navigation on a temporary database."""
import json
import os
import statistics
import time
import unittest
from unittest.mock import patch
from control import navigation
import hospital_desk
import hospital_link
import test_navigation

assert os.environ["PGHOST"] == "db" and os.environ["SERVICE_TOKEN"] == "synthetic-test-only"
assert not os.getenv("GROQ_API_KEY") and not os.getenv("HOSPITAL_API_URL")

times = {"resolve_command": [], "transition": [], "api_back": [], "synthetic_message_post": []}


def measured(key, fn):
    def run(*args, **kw):
        start = time.perf_counter()
        result = fn(*args, **kw)
        if key != "synthetic_message_post" or args[:2] == ("POST", "/messages"):
            times[key].append((time.perf_counter()-start)*1000)
        return result
    return run


class Timings(test_navigation.NavigationTests):
    def exercise(self):
        original = hospital_link.send
        for text in ["Go back", "No go back", "Previous question", "पीछे जाओ", "peeche jao"] * 2:
            with self.subTest(text=text):
                self.visit()
                with patch.object(hospital_link, "send", measured("synthetic_message_post",original)):
                    self.assertIn("six digit", self.turn("2 april 1985"))
                with patch.object(navigation, "apply", measured("transition", navigation.apply)), \
                     patch.object(navigation, "classify", measured("resolve_command", navigation.classify)):
                    measured("api_back",self.turn)(text)
                row = hospital_desk.session(self.db,self.call)
                self.assertEqual(row[0],"phone")
                self.assertIsNone(row[7])


result = unittest.TextTestRunner().run(unittest.TestSuite([Timings("exercise")]))
if not result.wasSuccessful():
    raise SystemExit(1)
for k,v in times.items():
    print(json.dumps(dict(operation=k,n=len(v),median_ms=round(statistics.median(v),3),max_ms=round(max(v),3))))
