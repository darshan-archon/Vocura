"""The four levels staff see. The emergency level itself is tested with the emergency checks."""
import re
from pathlib import Path
from unittest import TestCase, main

import urgency


class Levels(TestCase):
    def test_an_emergency_is_always_first(self):
        for reason in [*urgency.REASONS, "Urgency or distress", "anything"]:
            self.assertEqual(urgency.level(reason, True), 1)

    def test_a_health_question_moves_up_with_a_worrying_sign(self):
        for said, expected in (("can I take this with food", 3), ("I have a headache", 3), ("मुझे सिर दर्द है", 3), ("what does my report mean", 3),
                               ("he has a high fever", 2), ("my baby has a cold", 2), ("she is pregnant and has a headache", 2), ("उन्हें चक्कर आ रहा है", 2),
                               ("he fell yesterday", 2), ("it is getting worse", 2), ("woh khana nahi kha rahe, ulti ho rahi hai", 2)):
            self.assertEqual(urgency.level("Clinical question for staff", False, [said]), expected, said)

    def test_several_mild_symptoms_together_count(self):
        mild = ["I have a fever", "and a cough", "my body aches and I am so tired"]
        self.assertEqual(urgency.level("Clinical question for staff", False, mild), 2)
        self.assertEqual(urgency.level("Caller requested staff", False, mild), 2)
        self.assertEqual(urgency.level("Clinical question for staff", False, mild[:2]), 3)

    def test_administration_is_last_and_the_unknown_is_not(self):
        self.assertEqual(urgency.level("Caller requested staff", False, ["can I talk to a person"]), 4)
        self.assertEqual(urgency.level("Patient verification failed", False), 4)
        self.assertEqual(urgency.level("Safety screening unavailable", False), 2)
        self.assertEqual(urgency.level("A reason nobody added to the table", False), 2)

    def test_every_reason_in_the_code_is_in_the_table(self):
        """A new reason would be shown as level 2 until somebody decides."""
        used = set()
        for path in Path(__file__).parent.glob("*.py"):
            if not path.name.startswith("test_"):
                used |= set(re.findall(r"handoff\((?:db|cursor), ?(?:turn\.call_id|call|call_id), ?\"([^\"]+)\"", path.read_text(encoding="utf-8")))
        self.assertGreater(len(used), 12)
        self.assertEqual(used - set(urgency.REASONS) - {"Urgency or distress"}, set())


if __name__ == "__main__":
    main()
