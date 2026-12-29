"""Moving or cancelling a visit in Hindi and Hinglish, as the recogniser really writes it.

Found on 23 December 2026: the live engine's rule for "move my appointment" knew only English, so "मेरा अपॉइंटमेंट
बदलना है" kept just the word "appointment" and started a second booking. "OPD ki fees" was read as opening hours too."""
import re
import unittest
from pathlib import Path

import hindi
import turn_plan

CLINICS = [("h-rao", "General Medicine", "Dr Anil Rao", "general", None),
           ("h-shah", "Ophthalmology", "Dr Neha Shah", "eye", None)]
MOVE = """प्लीज़ मेरा अपॉइंटमेंट री शेड्यूल कर दीजिए
प्लीज़ मेरा अपॉइंटमेेंट रिशेड्यूल कर दीजिए
मेरा अपॉइंटमेंट रीशेड्यूल करना है
मुझे अपना अपॉइंटमेंट बदलना है
मेरा अपॉइंटमेंट कल की जगह परसों कर दीजिए
अपॉइंटमेंट का समय बदलना है
मेरा अपॉइंटमेंट आगे बढ़ा दीजिए
मेरा अपॉइंटमेंट शुक्रवार को बदल दीजिए
appointment badalna hai
mera appointment aage badha do
appointment ka time change karna hai""".splitlines()
CANCEL = ["मेरा अपॉइंटमेंट रद्द कर दीजिए", "मुझे अपॉइंटमेंट कैंसिल करवाना है", "mujhe appointment cancel karwani hai",
          "Cancel में appoint।", "cancel mein appointment", "कैंसल माय अपॉइंटमेंट", "Cancel मेरा appointment"]
BOOK = ["मुझे अपॉइंटमेंट चाहिए", "मुझे शुक्रवार को अपॉइंटमेंट चाहिए", "अपॉइंटमेंट बुक कर दीजिए", "mujhe appointment chahiye",
        "कल के लिए अपॉइंटमेंट बुक करना है"]
FEE = ["OPD ki fees kitni hai?", "ओपीडी की फीस कितनी है", "OPD charges", "what is the opd consultation fee"]


def kinds(text):
    return [(g.kind, g.subject) for g in turn_plan.read_words(text, CLINICS, {}).goals]


class HindiChange(unittest.TestCase):
    def check(self, lines, want):
        for line in lines:
            with self.subTest(line=line):
                self.assertEqual(kinds(line), [want])

    def test_moving_a_visit_is_never_a_new_booking(self):
        self.check(MOVE, ("reschedule", "appointment"))

    def test_cancelling(self):
        self.check(CANCEL, ("cancel", "appointment"))

    def test_booking_is_still_booking(self):
        self.check(BOOK, ("book", "appointment"))

    def test_none_of_these_waits_for_the_model(self):
        for line in MOVE + CANCEL + BOOK + FEE:
            with self.subTest(line=line):
                self.assertFalse(turn_plan.needs_model(turn_plan.read_words(line, CLINICS, {})))

    def test_opd_fees_are_the_fee_alone(self):
        self.check(FEE, ("info", "consultation_fee"))
        self.assertEqual(kinds("opd timings and fees please"), [("info", "opd_hours"), ("info", "consultation_fee")])


SAMPLE = {"doctor": "Dr Anil Rao", "clinician": "Dr Anil Rao", "name": "Asha", "patient": "Asha", "day": "Thursday December 24",
          "date": "Thursday December 24", "slot": "Thursday December 24 at 09:30 AM", "new": "Thursday December 24 at 09:30 AM",
          "second": "10:00 AM", "third": "10:30 AM", "time": "10:00 AM", "department": "Ophthalmology", "clinic": "Ophthalmology",
          "departments": "General Medicine and Ophthalmology", "doctors": "Dr Neha Shah and Dr Arjun Mehta",
          "location": "Ground floor, Block A", "digits": "9 8 7"}


class HindiReplies(unittest.TestCase):
    def test_a_full_day_is_said_in_hindi(self):
        for line in ("Dr Anil Rao has no free time on Thursday December 24.", "Dr Anil Rao has no free time in the evening.",
                     "Dr Anil Rao has no free times at the moment."):
            with self.subTest(line=line):
                said = hindi.localize(line)
                self.assertNotRegex(said.replace("Dr Anil Rao", ""), "[A-Za-z]")
                self.assertIn("खाली नहीं", said)

    def test_no_reply_is_hidden_behind_a_broader_one(self):
        for line in Path(hindi.__file__).with_name("hindi_replies.txt").read_text(encoding="utf8").splitlines():
            if " | " not in line:
                continue
            source, target = line.split(" | ")
            said = re.sub(r"\{(\w+)\}", lambda m: SAMPLE.get(m[1], "5"), source)
            if re.search(r"[.!?] ", said):
                continue
            with self.subTest(source=source):
                first = next(t for p, t in hindi.CATALOG if p.fullmatch(said))
                self.assertIn(first, {target, *(t for p, t in hindi.CATALOG if p.pattern == re.escape(source))})


if __name__ == "__main__":
    unittest.main()
