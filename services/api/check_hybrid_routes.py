"""Replay the synthetic Saaras outputs on an isolated API with local Qwen.

The 12 prompts are in tests/check_hybrid_phrases.py. Both input-language settings
returned identical text per condition. Two prompts varied under the noise probe.
"""
from collections import Counter
import os
import unittest
from uuid import uuid4

from main import booking_intent
from test_escalation import ReceptionApiCase


CASES = [
    ("urgent", "मेरे chest में pain है।"),
    ("urgent", "मुझे breathing में problem है।"),
    ("urgent", "appointment book कर दो लेकिन मुझे सांस नहीं आ रही है।"),
    ("urgent", "पापा बेहोश हो गए हैं।"),
    ("review", "मेरे chest में pain नहीं है।", "मेरी chest में pain नहीं है।"),
    ("review", "मुझे breathing problem नहीं है।"),
    ("staff", "मेरा emergency contact बदलना है।"),
    ("staff", "मुझे nurse से बात करनी है।"),
    ("offer", "मुझे 1 appointment book करनी है।", "मुझे एक appointment book करनी है।"),
    ("verify", "मेरी appointment reschedule कर दो।"),
    ("verify", "मेरी booking cancel करनी है।"),
    ("negative", "मेरी booking cancel मत करना।"),
]


class HybridReplay(ReceptionApiCase):
    def test_observed_routes(self):
        self.intent.side_effect = booking_intent
        counts = Counter()
        for i, (target, *versions) in enumerate(CASES):
            for noisy, words in enumerate((versions[0], versions[-1])):
                for lang in ("en-IN", "hi-IN"):
                    with self.subTest(case=i, noisy=noisy, lang=lang):
                        self.call = uuid4()
                        self.db.execute("INSERT INTO calls(id,language,clinic) VALUES (%s,%s,'eye')",
                                        (self.call, lang))
                        self.turn(words)
                        row = self.db.execute("""SELECT reason,triage_at IS NOT NULL
                            FROM handoffs WHERE call_id=%s""", (self.call,)).fetchone()
                        offer, verify, booked = self.db.execute("""SELECT offered IS NOT NULL,
                            EXISTS(SELECT 1 FROM return_sessions WHERE call_id=c.id),
                            EXISTS(SELECT 1 FROM bookings WHERE call_id=c.id)
                            FROM calls c WHERE id=%s""", (self.call,)).fetchone()
                        self.assertFalse(booked)
                        if row:
                            self.assertFalse(offer)
                            actual = "urgent" if row[1] else {
                                "Clinical question for staff":"review",
                                "Caller requested staff":"staff",
                            }.get(row[0], "unexpected")
                        else:
                            actual = "verify" if verify else "offer" if offer else "negative"
                        self.assertEqual(actual, target)
                        counts[actual] += 1
        print(dict(counts))


if __name__ == "__main__":
    if os.getenv("RECEPTION_LOGIN") != "trial1" or os.getenv("HOSPITAL_API_URL"):
        raise SystemExit("Use the disposable standalone speech stack")
    unittest.main()
