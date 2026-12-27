"""How long real questions take, with the real local model and a throwaway database. Nobody may be on a call.

    bash tests/v2s/try.sh speed api check_turn_speed        (the same file runs on an older copy of the source, to compare)"""
import statistics
import time
import unittest
from unittest.mock import patch

import main
import models
from test_reception_event import EventCase

REAL_INTENT = main.booking_intent
LINES = """Where is the sample collection counter and when is it open?|What documents should I bring for a planned admission?
Where can I request a refund and what should I bring?|I want to make a complaint about the hospital service. Who can I speak to?
After checking, how will I know when it's my turn?|Can I consult a doctor over a video call?|Is smoking allowed anywhere on the hospital premises?
मेरा कुछ सामान अस्पताल में खो गया|क्या मैं अस्पताल में अपना छोटा बैग कहीं रख सकती हूँ|मुझे अस्पताल की सेवा के बारे में शिकायत करनी है
सपल देने का काउंटर कहा है और कब खुलता है|मुझे अपना अप्पॉइंटमेंट बदलना है|Are the outpatient clinics, pharmacy and emergency services open on national holidays?"""


class Speed(EventCase):
    natural = True

    def test_speed(self):
        try:
            import fewer_alarms
            self.enterContext(patch.object(fewer_alarms, "ON", True))
        except ImportError:
            pass
        asked, ask = [], models.ask
        self.enterContext(patch.object(models, "ask", lambda *a, **k: asked.append(a[0]) or ask(*a, **k)))
        self.enterContext(patch.object(main, "booking_intent", REAL_INTENT))
        took, calls = [], 0
        for text in (one for line in LINES.split("\n") for one in line.split("|")):
            self.begin("hi-IN" if text[0] > "z" else "en-IN")
            asked.clear()
            started = time.monotonic()
            reply = self.say(text)
            took.append(time.monotonic() - started)
            calls += len(asked)
            print(f"{took[-1]:5.1f} s  {len(asked)} model  {text[:60]} -> {reply[:70]}", flush=True)
            self.db.execute("UPDATE calls SET closed_at=now() WHERE id=%s", (self.call,))
        print(f"SPEED median {statistics.median(took):.1f} s, longest {max(took):.1f} s, model requests {calls} for {len(took)} turns")


if __name__ == "__main__":
    unittest.main()
