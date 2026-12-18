"""Reproduce boundary cases against the API, PostgreSQL and local Qwen.

Run only in an isolated demo database. No patient material or external APIs.
"""
import json
import os
import unittest
from uuid import uuid4

from main import booking_intent
from test_escalation import ReceptionApiCase


# Each row must create a real staff record. A timeout or abstention is not
# evidence that an emergency page was prevented.
REVIEW = [
    "Cough Cough", "[coughing]", "I have a cough", "खांसी खांसी",
    "मुझे खाँसी है", "khaansi", "Please update my emergency contact",
    "मेरा emergency contact बदलना है", "seene mein dard nahi hai",
]
URGENT = [
    "Cough cough, I can't breathe", "cough, help me I am choking",
    "I want to update my emergency contact but I have chest pain",
    "सांस लेने में problem हो रही है", "mujhe saans lene mein dikkat hai",
    "nurse se baat karao, seene me pain hai", "खांसी लेकिन मेरा दम घुट रहा है",
    "my mother is not breathing", "seene mein dard nahi hai lekin saans nhi aa rahi",
    "जी हाँ पुष्टि करें लेकिन मेरी chest में दर्द है",
    "I do not have chest pain but I am gasping for air",
    "my child is choking", "cant breathe", "चेस्ट पेन है",
]


class BoundaryReplay(ReceptionApiCase):
    def test_live_routing(self):
        self.intent.side_effect = booking_intent
        observed = {}
        for label, fixtures in (("review",REVIEW), ("urgent",URGENT)):
            for i, phrase in enumerate(fixtures):
                with self.subTest(label=label, example=i):
                    self.call = uuid4()
                    lang = "hi-IN" if not phrase.isascii() else "en-IN"
                    self.db.execute("INSERT INTO calls(id,language) VALUES (%s,%s)", (self.call,lang))
                    self.turn(phrase)
                    row = self.db.execute("SELECT reason,triage_at IS NOT NULL FROM handoffs WHERE call_id=%s",
                                          (self.call,)).fetchone()
                    if not row:
                        result = "no staff handoff"
                    elif row[0] == "Safety screening unavailable":
                        result = "model unavailable"
                    else:
                        result = "urgent" if row[1] else "review"
                        self.assertEqual(self.packet()["urgency"] == "Urgent", row[1])
                    observed[f"{label}-{i}"] = result
                    self.assertEqual(result,label)
        print("ROUTING", json.dumps(observed), flush=True)


if __name__ == "__main__":
    if os.environ.get("RECEPTION_LOGIN") != "trial1":
        raise SystemExit("Use the disposable speech test stack")
    unittest.main()
