"""Every reviewed Hindi line comes out whole. No database."""
from pathlib import Path
import re
import unittest

from hindi import localize

UNCONFIRMED = "पुष्टि नहीं हो सकी। सहायता के लिए कहें"
LINES = [line.split(" | ") for line in
         Path(__file__).with_name("hindi_replies.txt").read_text(encoding="utf8").splitlines() if line.strip()]
SAMPLE = {"slot": "Monday May 04 at 10:30 AM", "new": "Tuesday May 05 at 04:15 PM", "day": "Monday May 04",
          "second": "10:45 AM", "third": "11:00 AM"}


class Catalogue(unittest.TestCase):
    def test_every_fixed_sentence_comes_out_as_its_own_reviewed_hindi(self):
        reviewed = {}
        for source, target in LINES:
            if "{" not in source:
                reviewed.setdefault(source, set()).add(target)
        for source, targets in reviewed.items():
            with self.subTest(source=source):
                self.assertIn(localize(source), targets)

    def test_dates_and_times_are_never_left_in_english(self):
        for source, _ in LINES:
            if set(re.findall(r"\{(\w+)\}", source)) & SAMPLE.keys():
                english = re.sub(r"\{(\w+)\}", lambda m: SAMPLE.get(m[1], "Xyz"), source)
                with self.subTest(english=english):
                    self.assertNotRegex(localize(english), r"Monday|Tuesday|May|AM|PM|morning|evening|afternoon")

    def test_a_hindi_sentence_followed_by_an_english_one(self):
        said = localize("ओपीडी सुबह 9 बजे खुलती है। Is there anything else I can help with?")
        self.assertTrue(said.startswith("ओपीडी सुबह 9 बजे खुलती है। "), said)
        self.assertNotIn(UNCONFIRMED, said)

    def test_sentences_that_used_to_come_out_half_in_english(self):
        for english in ("The schedule has changed.", "Dr Rao has no free time on Monday May 04 evening.",
                        "You're back with reception. What would you like to do next?",
                        "I've noted the correction for staff. They still need to check on you. "
                        "I can answer general hospital questions while you wait."):
            with self.subTest(english=english):
                self.assertNotRegex(localize(english), "[A-Za-z]")
                self.assertNotIn(UNCONFIRMED, localize(english))

    def test_lines_say_what_the_english_says(self):
        self.assertIn("बुक कर सकती हूँ", localize("I can book you with General Medicine."))   # an offer, not a booking made
        self.assertIn("बिना उपाधि", localize("Is that the doctor you want to see? For registration, please say the patient's name without a title."))
        self.assertNotIn("अभी-अभी", localize("I'm sorry, another patient has taken that slot."))

    def test_urgent_handoff_and_consent_lines_are_unchanged(self):
        for english, hindi in {
                "I have requested a staff member.": "मैंने स्टाफ के कर्मचारी को इस कॉल पर जुड़ने के लिए बुलाया है।",
                "Say yes confirm to book this slot.": "इसे बुक करने के लिए कहें, पुष्टि करें।",
                "Say yes confirm to book.": "बुक करने के लिए कहें, पुष्टि करें।",
                "Say yes confirm to book the first time, or choose another option.":
                    "पहले समय के लिए कहें हाँ पुष्टि करें, या दूसरा विकल्प चुनें।"}.items():
            self.assertEqual(localize(english), hindi)


if __name__ == "__main__":
    unittest.main()
