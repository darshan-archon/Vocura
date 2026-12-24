"""Hindi as it is spoken at the desk: the same facts as the reviewed sentences, in everyday words. No database."""
import re
import unittest
from pathlib import Path
from unittest import mock

import hindi
from hindi_voice import spoken

NAMES = {"Ophthalmology": "नेत्र रोग विभाग", "Dr Neha Shah": "डॉ नेहा शाह", "First floor, Block B": "पहली मंजिल, ब्लॉक बी"}
OFFER = "Ophthalmology with Dr Neha Shah has an appointment on {} India time."
SLOT = "Monday May 04 at {}"
FACTS = ("नेत्र रोग विभाग", "डॉ नेहा शाह")


def numbers(text):
    return sorted(int(n) for n in re.findall(r"\d+", text))


class HindiVoice(unittest.TestCase):
    def setUp(self):
        self.enterContext(mock.patch.dict(hindi.VALUES, NAMES))

    def test_an_offer_keeps_the_doctor_department_date_and_time(self):
        self.assertEqual(spoken(hindi.localize(OFFER.format(SLOT.format("10:00 AM"))), FACTS),
                         "नेत्र रोग विभाग में डॉ नेहा शाह के पास सोमवार 4 मई को सुबह 10 बजे का समय खाली है।")

    def test_every_minute_of_the_day_is_said_right(self):
        parts = {"सुबह": range(4, 12), "दोपहर": range(12, 16), "शाम": range(16, 20), "रात": [*range(20, 24), *range(0, 4)]}
        for minute in range(24 * 60):
            hour, rest = divmod(minute, 60)
            formal = f"{'अपराह्न' if hour >= 12 else 'पूर्वाह्न'} {hour % 12 or 12:02d}:{rest:02d} बजे"
            part = next(name for name, hours in parts.items() if hour in hours)
            self.assertEqual(spoken(formal), f"{part} {hour % 12 or 12}" + (f":{rest:02d}" if rest else "") + " बजे", formal)

    def test_numbers_dates_and_names_survive_in_every_reviewed_line(self):
        values = {"slot": "Monday May 04 at 12:15 PM", "new": "Friday December 11 at 05:30 PM", "day": "Sunday March 01",
                  "second": "10:45 AM", "third": "11:05 AM", "doctor": "Dr Neha Shah", "clinic": "Ophthalmology",
                  "number": "2 4 1 0 4 0 2", "reference": "APT-956", "name": "रीमा"}
        for line in Path(hindi.__file__).with_name("hindi_replies.txt").read_text(encoding="utf8").splitlines():
            source = line.split(" | ")[0]
            if not source or set(re.findall(r"\{(\w+)\}", source)) - values.keys():
                continue
            formal = hindi.localize(re.sub(r"\{(\w+)\}", lambda m: values[m[1]], source))
            said = spoken(formal)
            with self.subTest(formal=formal):
                self.assertEqual(numbers(said), numbers(formal))
                for fact in (*FACTS, "रीमा", "APT-956", "2 4 1 0 4 0 2", "4 मई", "11 दिसंबर", "1 मार्च",
                             "सोमवार", "शुक्रवार", "रविवार"):
                    self.assertEqual(fact in said, fact in formal, fact)

    def test_urgent_handoff_and_consent_lines_are_left_alone(self):
        for english in ("I hear that you need urgent help. I have requested a staff member. Please stay on the call. "
                        "If it is an emergency, call 112.",
                        "I can't assess symptoms, interpret reports or give medical advice. I have asked staff to help you.",
                        "Say yes confirm to book this slot.", "Say option two for Monday May 04 at 10:30 AM India time.",
                        "Shall I cancel your appointment with Dr Neha Shah on Monday May 04 at 09:30 AM India time?"):
            formal = hindi.localize(english)
            with self.subTest(english=english):
                self.assertEqual(spoken(formal, FACTS), formal)

    def test_a_time_an_appointment_is_moved_to_stays_a_destination(self):
        # "10 बजे बदला जा सकता है" would mean it can be changed at ten o'clock.
        self.assertIn("5:30 बजे पर", spoken(hindi.localize("I can move it to Friday December 11 at 05:30 PM India time.")))

    def test_a_name_that_would_be_reworded_keeps_the_reviewed_sentence(self):
        formal = "पंजीकरण भवन, डॉ नेहा शाह के पास सोमवार, 4 मई, पूर्वाह्न 10:00 बजे भारतीय समय पर स्लॉट है।"
        self.assertEqual(spoken(formal, ("पंजीकरण भवन",)), formal)

    def test_everyday_words(self):
        self.assertEqual(spoken("मरीज का पंजीकरण हो गया है।"), "मरीज़ का रजिस्ट्रेशन हो गया है।")
        self.assertEqual(spoken(""), "")
        self.assertEqual(spoken("हाँ, पार्किंग गेट 2 पर है।"), "हाँ, पार्किंग गेट 2 पर है।")


if __name__ == "__main__":
    unittest.main()
