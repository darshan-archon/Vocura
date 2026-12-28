"""Hindi as it is spoken at the desk: the same facts as the reviewed sentences, in everyday words."""
from datetime import datetime, timedelta
import re
import unittest
from unittest import mock
from zoneinfo import ZoneInfo

import hindi
import hindi_voice

NAMES = {"Ophthalmology": "नेत्र रोग विभाग", "Paediatrics": "बाल रोग विभाग", "ENT": "नाक, कान, गला विभाग",
         "General Medicine": "जनरल मेडिसिन", "Dr Neha Shah": "डॉ नेहा शाह", "Dr Arjun Mehta": "डॉ अर्जुन मेहता",
         "First floor, Block B": "पहली मंजिल, ब्लॉक बी"}
TOMORROW = datetime.now(ZoneInfo("Asia/Kolkata")) + timedelta(days=1)
OFFER = "Ophthalmology with Dr Neha Shah has an appointment on {} India time. "
ONE = "Say yes confirm to book this slot."


class HindiVoice(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.dict(hindi.VALUES, NAMES)
        patch.start()
        self.addCleanup(patch.stop)

    def say(self, english, talk=""):
        line = hindi_voice.spoken(hindi.localize(english), english, talk)
        self.assertNotIn("भारतीय समय", line)
        self.assertNotRegex(line, "पूर्वाह्न|अपराह्न|स्लॉट|पुष्टि नहीं हो सकी")
        return line

    def test_an_offer_names_the_doctor_once_and_uses_everyday_times(self):
        first = OFFER.format(f"{TOMORROW:%A %B %d} at 10:00 AM") + ONE
        self.assertEqual(self.say(first), "डॉ नेहा शाह के पास कल सुबह 10 बजे का समय खाली है। क्या मैं यह समय बुक कर दूँ?")
        later = OFFER.format(f"{TOMORROW:%A %B %d} at 05:45 PM") + ONE
        self.assertEqual(self.say(later, "You: " + first + "\nCaller: शाम को?"),
                         "कल शाम 5:45 बजे का समय खाली है। क्या मैं यह समय बुक कर दूँ?")

    def test_a_thank_you_before_the_time_keeps_its_space(self):
        line = self.say("Thank you, Asha. " + OFFER.format(f"{TOMORROW:%A %B %d} at 10:00 AM") + ONE)
        self.assertTrue(line.startswith("धन्यवाद, Asha। डॉ नेहा शाह के पास कल"), line)

    def test_a_doctor_who_was_only_listed_is_still_named_in_the_offer(self):
        listed = "You: Which doctor would you like in Ophthalmology: Dr Neha Shah or Dr Arjun Mehta?"
        self.assertIn("डॉ नेहा शाह", self.say(OFFER.format(f"{TOMORROW:%A %B %d} at 10:00 AM") + ONE, listed))

    def test_the_question_comes_last(self):
        line = self.say(OFFER.format("Monday May 04 at 10:00 AM") + "Say yes confirm to book the first time, or choose another "
                        "option. Option two is 10:15 AM and option three is 10:30 AM.")
        self.assertIn("सोमवार 4 मई को सुबह 10 बजे", line)
        self.assertIn("सुबह 10:15 और 10:30 बजे भी खाली है।", line)
        self.assertTrue(line.endswith("?"))

    def test_every_hour_gets_the_right_part_of_the_day(self):
        for time, words in (("12:15 PM", "दोपहर 12:15"), ("03:30 PM", "दोपहर 3:30"), ("04:00 PM", "शाम 4"),
                            ("08:30 PM", "रात 8:30"), ("09:05 AM", "सुबह 9:05")):
            self.assertIn(words + " बजे", self.say(OFFER.format("Monday May 04 at " + time) + ONE))

    def test_numbers_survive(self):
        for english in ("The patient is now registered. The patient number is 2 4 1 0 4 0 2. Please keep this number.",
                        "Your Ophthalmology appointment is confirmed. You will see Dr Neha Shah on Monday May 04 at 12:15 PM "
                        "India time. On the day, please come to First floor, Block B.",
                        "Your appointment is moved to Monday May 04 at 05:30 PM India time.",
                        "Shall I cancel your appointment with Dr Neha Shah on Monday May 04 at 09:30 AM India time?"):
            wanted = sorted(n.lstrip("0") or "0" for n in re.findall(r"\d+", english) if n != "00")
            self.assertEqual(sorted(re.findall(r"\d+", self.say(english))), wanted, english)

    def test_departments_are_listed_in_plain_words(self):
        line = self.say("Which department would you like: General Medicine, Ophthalmology, Paediatrics or ENT?")
        self.assertEqual(line, "आपको किस विभाग में दिखाना है: जनरल मेडिसिन, आँखों का, बच्चों का या ईएनटी?")


if __name__ == "__main__":
    unittest.main()
