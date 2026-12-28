"""The everyday questions of test_services_guide.py, asked of the engine that answers calls."""
from speech_rules import surface
from test_hospital_link import ConnectedCase
from test_services_guide import ASKED, PASSAGE


class GuideOnACall(ConnectedCase):
    maxDiff = None

    def wrong(self, language, which):
        """The questions that were not answered with their own page."""
        found = []
        for number, (key, questions) in enumerate(ASKED.items()):
            if number % 8 == 0:
                self.new_call(language, patient=False)
            reply = self.turn(questions[which])
            if PASSAGE[language[:2], key] not in reply:
                found.append((questions[which], reply))
        return found

    def test_every_topic_in_english(self):
        self.assertEqual(self.wrong("en-IN", 0), [])

    def test_every_topic_in_hindi(self):
        self.assertEqual(self.wrong("hi-IN", 2), [])

    def test_every_topic_in_romanized_hindi(self):
        """A Hindi caller, as the recognizer may write the words. Whichever language it is answered in, the page is right."""
        found = []
        for number, (key, questions) in enumerate(ASKED.items()):
            if number % 8 == 0:
                self.new_call("hi-IN", patient=False)
            reply = self.turn(questions[1])
            if PASSAGE["hi", key] not in reply and PASSAGE["en", key] not in reply:
                found.append((questions[1], reply))
        self.assertEqual(found, [])

    def test_every_topic_in_hindi_as_the_recognizer_writes_it(self):
        """English words in English letters: "blood bank कहाँ है?"."""
        from dialogue_tools import LOAN
        back = {}
        for english, hindi in LOAN.items():
            back.setdefault(surface(hindi), english)
        back |= {"वाई फ़ाई": "wifi", "सर्टिफिकेट": "certificate", "अपॉइंटमेंट": "appointment", "कमरा": "room"}
        found = []
        for number, (key, questions) in enumerate(ASKED.items()):
            if number % 8 == 0:
                self.new_call("hi-IN", patient=False)
            text = " " + surface(questions[2]) + " "
            for hindi, english in back.items():
                text = text.replace(f" {hindi} ", f" {english} ")
            reply = self.turn(text.strip() + "?")
            if PASSAGE["hi", key] not in reply and PASSAGE["en", key] not in reply:
                found.append((text, reply))
        self.assertEqual(found, [])

    def test_a_question_in_the_middle_of_an_offer_books_nothing(self):
        self.new_call()
        self.turn("eye clinic earliest")
        for key in ("wifi", "refunds", "walk_in", "late_arrival"):
            with self.subTest(key):
                self.assertIn(PASSAGE["en", key], self.turn(ASKED[key][0]))
                self.assertFalse(self.hospital.appointments and self.db.execute(
                    "SELECT 1 FROM bookings WHERE call_id=%s", (self.call,)).fetchone())

    def test_a_clinic_on_a_holiday_is_answered_from_the_holiday_page(self):
        self.new_call(patient=False)
        for text in ("Is the OPD open on a public holiday?", "Is the eye clinic open on national holidays?"):
            with self.subTest(text):
                reply = self.turn(text)
                self.assertIn(PASSAGE["en", "public_holidays"], reply)
                self.assertNotIn("couldn't confirm", reply)
