import os
import httpx
import re
import unittest
from unittest.mock import patch
from datetime import date, datetime, timedelta
from uuid import uuid4

import hindi
import hospital_desk
import hospital_link
import orchestrator
import recognition
from test_hospital_link import SERVICE, ConnectedCase

# These tests run on both conversation engines. Where the two rightly say or keep something differently, the test names
# both; everything about identity, consent, urgency and what gets booked is checked the same way on each.
UNIFIED = os.getenv("VOCURA_CONVERSATION_ENGINE") == "unified"
# the unified engine understands "I'm new here", so it does not teach callers a phrase for it
THANKED = "(?i)welcome|pleasure|glad|no problem|of course"
HINT = "" if UNIFIED else hospital_desk.NEW_HINT


def say_digits(number):
    words = "zero one two three four five six seven eight nine".split()
    return " ".join(words[int(d)] for d in number)


class ParsingTests(unittest.TestCase):
    def test_mobile_numbers_as_people_say_them(self):
        self.assertEqual(hospital_desk.phone_number("nine eight seven six five four three two one zero"), "9876543210")
        self.assertEqual(hospital_desk.phone_number("98765 43210"), "9876543210")
        self.assertEqual(hospital_desk.phone_number("plus 91 98765 43210"), "9876543210")
        self.assertEqual(hospital_desk.phone_number("nine eight double seven six five four three two one"), "9877654321")
        self.assertIsNone(hospital_desk.phone_number("nine eight seven"))
        self.assertIsNone(hospital_desk.phone_number("1234567890"))  # Indian mobiles start with 6 to 9

    def test_dates_of_birth_as_people_say_them(self):
        born = date(1985, 3, 12)
        for said in ("12 march 1985", "12th of march 1985", "march 12th 1985", "12 3 1985", "12031985",
                     "my date of birth is 12 march 1985", "12 मार्च 1985"):
            self.assertEqual(hospital_desk.date_of_birth(said), born, said)
        self.assertIsNone(hospital_desk.date_of_birth("31 february 1985"))
        self.assertIsNone(hospital_desk.date_of_birth("12 march 2090"))
        self.assertIsNone(hospital_desk.date_of_birth("i don't remember"))

    def test_hindi_years_as_the_recogniser_spells_them(self):
        self.assertEqual(hospital_desk.date_of_birth(hindi.normalize_turn("पच्चीस जून उन्नीस सौ छ्यासठ")), date(1966, 6, 25))
        self.assertEqual(hospital_desk.date_of_birth(hindi.normalize_turn("पच्चीस जनवरी दो हज़ार अट्ठारह")), date(2018, 1, 25))
        self.assertEqual(hospital_desk.date_of_birth(hindi.normalize_turn("तीन मई उन्नीस सौ अट्ठानबे")), date(1998, 5, 3))
        # A year word it does not know is asked again, never read as 1900 or 2000.
        self.assertIsNone(hospital_desk.date_of_birth(hindi.normalize_turn("पच्चीस जून उन्नीस सौ गड़बड़")))
        self.assertIsNone(hospital_desk.date_of_birth("25 june nineteen hundred blah"))

    def test_names(self):
        self.assertEqual(hospital_desk.full_name("my name is meera joshi"), "Meera Joshi")
        self.assertEqual(hospital_desk.full_name("call me मीरा जोशी"), "मीरा जोशी")
        self.assertIsNone(hospital_desk.full_name("i want to book an appointment for tomorrow"))
        family = [{"id": 1, "first_name": "Asha"}, {"id": 2, "first_name": "Rohan"}, {"id": 3, "first_name": "Kavita"}]
        self.assertEqual(hospital_desk.match_name("rohan", family), 2)
        self.assertEqual(hospital_desk.match_name("रोहन", family), 2)
        self.assertEqual(hospital_desk.match_name("it is for आशा", family), 1)
        self.assertEqual(hospital_desk.match_name("कविता", family), 3)
        self.assertIsNone(hospital_desk.match_name("vikram", family))

    def test_a_reply_that_is_only_a_name_skips_screening_and_anything_more_does_not(self):
        for heard in ("My name is Vivek Arora.", "Vivek Arora", "It's Priya Sharma.", "No, my name is Meera Joshi.",
                      "मेरा नाम मीरा जोशी है।", "my name is Asha"):
            with self.subTest(heard=heard):
                self.assertTrue(hospital_desk.only_a_name(hindi.normalize_turn(heard), heard))
        for heard in ("Fever.", "Dizzy", "I feel dizzy.", "My name is Ravi, I have fever.", "my name is ravi i have fever",
                      "vivek arora", "मीरा जोशी", "मेरा नाम रवि है मुझे बुखार है", "Where is the eye clinic?",
                      "I want to book an appointment"):
            with self.subTest(heard=heard):
                self.assertFalse(hospital_desk.only_a_name(hindi.normalize_turn(heard), heard))

    def test_yes_and_no_as_people_say_them(self):
        for said in ("yes that's right", "that is correct", "yes it is", "haan sahi hai", "जी हाँ बिल्कुल सही", "yeah that's it",
                     "yes book it", "ok"):
            self.assertTrue(hospital_desk.agreed(said), said)
        # a yes to something else: only the reader of that very question may take it
        for said in ("yes move it", "yes cancel it", "ok leave it", "haan rehne do", "हाँ रद्द कर दो", "yes keep it"):
            self.assertFalse(hospital_desk.agreed(said), said)
        self.assertTrue(hospital_desk.change_consent("move", "yes move it"))
        self.assertFalse(hospital_desk.change_consent("move", "yes cancel it"))
        for said in ("no that's wrong", "no it is not", "नहीं गलत है", "not right", "no keep it as it is"):
            self.assertTrue(hospital_desk.NO.fullmatch(said), said)
            self.assertFalse(hospital_desk.agreed(said), said)
        for said in ("no it's nine eight seven six five", "yes i want to book", "ok tomorrow"):
            self.assertFalse(hospital_desk.agreed(said) or hospital_desk.NO.fullmatch(said), said)
        self.assertEqual(hospital_desk.full_name("no it is meera joshi"), "Meera Joshi")

    def test_approval_is_specific_to_the_requested_change(self):
        for operation, other, explicit in (("cancel","move","yes cancel it"), ("move","cancel","yes move it")):
            for words in ("yes","yes please","yes confirm","जी हाँ सही है",explicit):
                self.assertTrue(hospital_desk.change_consent(operation,words))
            self.assertFalse(hospital_desk.change_consent(other, explicit))
            for unclear in ("yes keep it","yes i think","yes book it","same please","yes do not cancel"):
                self.assertFalse(hospital_desk.change_consent(operation,unclear))

    def test_agreeing_to_a_change_in_ones_own_words(self):
        agreeing = {"cancel": ("please cancel it", "yes go ahead and cancel", "हाँ कैंसल कर दीजिए", "हाँ कैंसिल कर दो", "जी हाँ रद्द कर दीजिए",
                               "haan cancel kar do", "yes that's the one cancel it", "you can cancel it", "yes i want to cancel it",
                               "हाँ मुझे कैंसल करना है", "हाँ कर दीजिए", "कर दीजिए", "yes that one"),
                    "move": ("हाँ बदल दीजिए", "हाँ शिफ्ट कर दीजिए", "yes that works", "please move it", "yes please go ahead", "जी बदल दो", "that's fine")}
        turning_down = {"cancel": ("no don't cancel", "मत करो", "cancel mat karo", "रहने दीजिए", "yes but wait", "कैंसल मत कीजिए", "never mind keep it",
                                   "is it cancelled", "do you cancel", "yes i can", "cancel the other one", "yes cancel both", "yes move it"),
                        "move": ("don't move it", "मत बदलो", "leave it", "रहने दो", "keep the old one", "yes but friday", "yes cancel it", "yes friday")}
        for kind in agreeing:
            for words in agreeing[kind]:
                self.assertTrue(hospital_desk.change_consent(kind, words), (kind, words))
            for words in turning_down[kind]:
                self.assertFalse(hospital_desk.change_consent(kind, words), (kind, words))

    def test_directions_are_not_account_requests(self):
        self.assertIsNone(hospital_desk.purpose_of("where do i pay my bill"))
        self.assertEqual(hospital_desk.purpose_of("bill status"), "bill")
        self.assertEqual(hospital_desk.purpose_of("i want to reschedule my appointment"), "reschedule")


class VoiceJourneyTests(ConnectedCase):
    def turn_full(self, text):
        response = self.client.post("/internal/turn", headers=SERVICE,
                                    json={"call_id": self.call, "turn_id": str(uuid4()), "text": text})
        response.raise_for_status()
        return response.json()

    def known_caller(self, phone=None, name="Asha Verma", born="1985-04-02"):
        phone = phone or "98" + str(uuid4().int)[:8]
        return self.hospital.register(name, born, phone), phone

    def identify(self, phone, born="2 april 1985", ask="Book an appointment with Dr Rao"):
        asked = self.turn_full(ask)
        self.assertTrue(asked["reply"].endswith((recognition.ASK, recognition.ASK_HI, hospital_desk.ASK_PHONE)), asked["reply"])
        self.assertTrue(asked["awaiting_digits"])
        heard = self.turn(say_digits(phone))
        if heard.endswith(hospital_desk.ASK_DOB):
            return heard
        self.assertEqual(heard, f"I heard {hospital_desk.grouped(phone)}. Is that right?")
        return self.turn("yes")

    def spoken(self, text, **fields):
        response = self.client.post("/internal/turn", headers=SERVICE, json={
            "call_id": self.call, "turn_id": str(uuid4()), "text": text, "bilingual": True, **fields})
        response.raise_for_status()
        return response.json()

    def names_a_department(self):
        """The last reply said which department sees that, and nothing was booked."""
        said = self.db.execute("SELECT reply FROM turns WHERE call_id=%s ORDER BY at DESC LIMIT 1", (self.call,)).fetchone()[0]
        return "General Medicine" in said and "check when they're free" in said and not self.db.execute(
            "SELECT 1 FROM bookings WHERE call_id=%s", (self.call,)).fetchone()

    def test_language_request_preserves_partial_number_and_does_not_spend_attempts(self):
        _, phone = self.known_caller()
        self.new_call(patient=False)
        self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
        self.turn("book an appointment with Dr Rao")
        self.turn(phone[:5])
        key = str(uuid4())
        changed = self.spoken("Can we speak in Hindi please?", turn_id=key)
        self.assertEqual(changed["language"], "hi-IN")
        self.assertIn("5", changed["reply"])
        self.assertTrue(changed["awaiting_digits"])
        self.assertIn("5", self.spoken("इंग्लिश में बात करो।")["reply"])
        self.assertEqual(self.spoken("Can we speak in Hindi please?", turn_id=key)["language"], "en-IN")
        self.assertIn("last 5 digits", self.spoken("Sorry, I didn't catch that.")["reply"])
        self.assertIn(hospital_desk.grouped(phone), self.turn(phone[5:]))
        self.assertEqual(self.db.execute("SELECT stage,failures FROM hospital_sessions WHERE call_id=%s",
                                         (self.call,)).fetchone(), ("confirm_phone",0))

    def test_asking_for_time_keeps_number_private_and_does_not_consume_attempt(self):
        _, phone = self.known_caller()
        self.new_call(patient=False)
        self.intent.side_effect = httpx.ReadTimeout("model unavailable")  # every turn is screened first; this must still work with the model down
        self.turn("book an appointment with Dr Rao")
        self.turn(phone[:5])
        for words in ("Give me a second please", "एक मिनट रुकिए", "let me check"):
            wait = self.spoken(words)
            self.assertTrue(wait["awaiting_digits"])
            self.assertEqual(wait["reply"], hospital_desk.WAIT_FOR_DIGITS)
        self.assertIn(hospital_desk.grouped(phone), self.turn(phone[5:]))
        self.assertEqual(self.db.execute("SELECT said FROM turns WHERE call_id=%s ORDER BY at DESC LIMIT 1",
                                         (self.call,)).fetchone(), ("(verification response)",))

    def test_switch_with_an_offer_needs_a_new_complete_confirmation(self):
        self.new_call()
        self.turn("Dr Rao")
        slot = self.offered()
        changed = self.spoken("Hindi mein bolo", interrupted=True)
        self.assertTrue(changed["pending_offer"])
        self.assertIn("बुक", changed["reply"])
        self.assertEqual(self.offered(), slot)
        self.assertIn("confirm", self.spoken("English please")["reply"])
        self.assertIn("offered time", self.spoken("Are you there?")["reply"])
        self.spoken("Yes confirm", interrupted=True)
        self.assertEqual(self.offered(), slot)
        self.assertIn("confirmed", self.spoken("Yes confirm")["reply"])

    def test_another_department_while_the_number_is_asked_for_replaces_the_doctor(self):
        """"Eye doctor instead" was read as a doctor called Instead, and the caller would have got the first one."""
        self.new_call(patient=False)
        self.turn("Book an appointment with Dr Rao")
        import natural
        for said in ("eye doctor instead", "eye doctor rather", "an eye doctor then", "eye doctor actually"):
            self.assertFalse(natural.unknown_doctor(said, []), said)
        self.assertTrue(natural.unknown_doctor("doctor smith instead", []))
        self.turn("I want to see an eye doctor instead.")
        self.assertIn(self.db.execute("SELECT clinic FROM calls WHERE id=%s", (self.call,)).fetchone()[0], ("h-shah", "h-mehta"))

    def test_a_language_word_never_hides_an_emergency_or_staff_request(self):
        import conversation
        for phrase in ("hindi", "english", "a doctor who speaks english", "hindi please yes confirm"):
            self.assertIsNone(conversation.language_request(phrase))
        for phrase, wanted in (("hindi mein baat kar sakte hain", "hi-IN"), ("क्या आप हिंदी में बात कर सकते हैं", "hi-IN"), ("kya aap english bol sakte hain", "en-IN"),
                               ("can you talk to me in hindi", "hi-IN"), ("mujhe hindi mein samjhao", "hi-IN")):
            self.assertEqual(conversation.language_request(phrase), wanted, phrase)
        for phrase in ("does the doctor speak hindi", "hindi mein baat nahi", "doctor hindi bolte hain kya", "papa hindi bolte hain", "hindi or english can you speak",
                       "hindi mein bolo saans nahi aa rahi"):
            self.assertIsNone(conversation.language_request(phrase), phrase)
        for phrase, urgent in (("Hindi please I cannot breathe", True), ("English please speak to staff", False)):
            self.new_call(patient=False)
            data = self.spoken(phrase)
            self.assertEqual(data["triage"], urgent)
            self.assertEqual(data["language"], "en-IN")
            self.assertTrue(self.db.execute("SELECT 1 FROM handoffs WHERE call_id=%s", (self.call,)).fetchone())

    def test_fragments_and_corrections_before_consent(self):
        self.new_call(patient=False)
        self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
        self.assertIn("What would you like to do?" if UNIFIED else "Go ahead", self.spoken("I would like to...")["reply"])
        self.spoken("book an appointment with Dr Rao")
        self.assertIn("mobile", self.spoken("My phone number is...")["reply"])
        self.spoken("9876543210")
        repaired = self.spoken("Actually the last two digits are five six",interrupted=True)
        self.assertIn(hospital_desk.grouped("9876543256"),repaired["reply"])
        self.assertEqual(self.db.execute("SELECT stage,failures FROM hospital_sessions WHERE call_id=%s",
                                         (self.call,)).fetchone(),("confirm_phone",0))
        self.assertTrue(self.spoken("Actually the last two digits are five six I cannot breathe")["triage"])

    def test_unfinished_correction_retires_offer_then_new_time_is_read(self):
        self.new_call()
        self.turn("Dr Rao")
        self.assertIn("cleared",self.spoken("Actually...", interrupted=True)["reply"])
        self.assertIsNone(self.offered())
        self.assertIn("confirm",self.spoken("morning no afternoon")["reply"])
        self.assertEqual(self.db.execute("SELECT period FROM calls WHERE id=%s",(self.call,)).fetchone()[0],
                         "afternoon")
        self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s",(self.call,)).fetchone())

    def test_automatic_reply_language_conservative_for_short_and_private_answers(self):
        self.new_call(patient=False)
        self.assertEqual(self.spoken("क्या आप सुन रहे हैं")["language"], "hi-IN")
        self.assertEqual(self.spoken("hello")["language"], "hi-IN")
        self.assertEqual(self.spoken("Can you hear me?")["language"], "en-IN")
        self.assertEqual(self.spoken("मुझे कल जनरल मेडिसिन का अपॉइंटमेंट चाहिए")["language"], "hi-IN")
        self.assertEqual(self.spoken("Can you hear me?")["language"], "hi-IN")
        self.assertEqual(self.spoken("English please")["language"], "en-IN")

    def test_two_groups_do_not_spend_attempts_or_confirm_the_patient(self):
        patient, phone = self.known_caller()
        self.new_call(patient=False)
        self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
        self.turn("Hi, I need an appointment with Dr Rao for tomorrow morning.")
        key = uuid4()
        first = self.turn("My phone number is " + phone[:5], key)
        self.assertIn("last 5 digits", first)
        self.assertEqual(first, self.turn("My phone number is " + phone[:5], key))
        self.assertEqual(first, self.turn("I already gave you my number"))
        self.assertEqual(first, self.turn("please repeat"))
        self.assertIn(hospital_desk.grouped(phone), self.turn(phone[5:]))
        self.assertIn("confirmation", self.turn("You already asked me that"))
        self.assertEqual(self.db.execute("""SELECT stage,failures,his_patient FROM hospital_sessions h
            JOIN calls c ON c.id=h.call_id WHERE c.id=%s""", (self.call,)).fetchone(), ("confirm_phone",0,None))
        stored = [s for s, in self.db.execute("SELECT said FROM turns WHERE call_id=%s", (self.call,))]
        self.assertFalse(any(phone[:5] in s or phone[5:] in s for s in stored))
        self.assertIn("date of birth", self.turn("yes"))
        self.assertIn("Dr Anil Rao", self.turn("2 April 1985"))
        self.assertEqual(self.db.execute("SELECT his_patient,period FROM calls WHERE id=%s",
                                        (self.call,)).fetchone(), (patient,"morning"))

    def test_action_words_cannot_acknowledge_an_identity_readback(self):
        self.new_call(patient=False)
        self.turn("book an appointment with Dr Rao")
        self.turn("96" + str(uuid4().int)[:3])
        self.turn("12345")
        self.spoken("yes book it")
        self.assertEqual(hospital_desk.session(self.db,self.call)[0], "confirm_phone")
        self.assertIn("date of birth",self.turn("yes"))
        self.assertIn("full name",self.turn("new patient"))
        self.turn("Meera Joshi")
        self.spoken("yes move it")
        row = hospital_desk.session(self.db,self.call)
        self.assertEqual((row[0],row[5]), ("confirm_name","Meera Joshi"))
        self.assertIn("date of birth", self.turn("yes that's right"))

    def test_readback_confirmation_is_specific_to_the_pending_field(self):
        self.assertFalse(hospital_desk.readback_yes("confirm_name", "yes that is my number"))
        self.assertFalse(hospital_desk.readback_yes("confirm_phone", "no that is my number"))
        self.assertFalse(hospital_desk.readback_yes("cancel", "yes that is my number"))
        self.assertFalse(hospital_desk.readback_yes("confirm_phone", "yes that is my number but i cannot breathe"))
        self.new_call(patient=False)
        self.turn("book an appointment with Dr Rao")
        self.turn("96" + str(uuid4().int)[:3])
        self.turn("12345")
        self.assertIn("date of birth", self.turn("Yes, that's my mobile number"))
        self.assertIn("full name", self.turn("new patient"))
        self.turn("My name is Meera Joshi")
        self.assertIn("date of birth",self.turn("That's my name"))
        self.assertEqual(self.db.execute("SELECT name FROM hospital_sessions WHERE call_id=%s",
                                         (self.call,)).fetchone()[0],"Meera Joshi")
        self.assertIn("day, month",self.turn("not sure"))
        self.assertIn("day, month",self.turn("not sure"))
        self.assertIn("staff",self.turn("not sure"))
        self.assertIsNone(self.offered())

    def test_repeated_details_are_not_consent_or_new_failures(self):
        self.new_call(patient=False)
        self.turn("book an appointment with Dr Rao")
        self.assertIn("register",self.turn("I am a new patient"))
        phone = "96" + str(uuid4().int)[:8]
        self.assertIn("full name and date of birth", self.turn(phone))
        self.assertIn("full name and date of birth", self.turn(phone))
        self.assertIn("date of birth", self.turn("My name is Mira Verma"))
        self.assertIn("date of birth", self.turn("My name is Mira Verma"))
        self.assertEqual(self.db.execute("SELECT stage, failures FROM hospital_sessions WHERE call_id=%s",
                                         (self.call,)).fetchone(), ("new_dob",0))

    def test_mixed_digits_are_only_for_phone_readback(self):
        for spoken in ("नाइन एट सेवन सिक्स फाइव फ़ोर थ्री टू वन ज़ीरो", "नौ आठ सात छ पाच चार तीन दो एक शून्य"):
            normalized = hindi.normalize_turn(spoken)
            self.assertEqual(hospital_desk.phone_number(normalized), "9876543210")
            self.assertNotEqual(hospital_desk.digits(normalized), "9876543210")
        self.new_call("hi-IN", patient=False)
        self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
        self.assertIn("विभाग",self.turn("मुझे कल डॉक्टर का अपॉइंट्टमेंट चाहिए"))
        self.new_call("hi-IN", patient=False)
        self.assertIn("मोबाइल",self.turn("मुझे जनरल मेडिसिन का अपॉइं्टमेेंट चाहिए"))
        self.assertIn("मोबाइल",self.turn("फिर से बोलो"))
        self.assertTrue(self.turn_full("मुझे कल डॉक्टर का अपॉइंट्टमेंट चाहिए मेरे सीने में दर्द है")["triage"])

    def test_new_number_wins_and_old_or_unrelated_groups_do_not_join(self):
        self.new_call(patient=False)
        self.turn("book an appointment with Dr Rao")
        self.assertIn("last 5", self.turn("98765"))
        self.db.execute("UPDATE hospital_sessions SET updated_at=now()-interval '61 seconds' WHERE call_id=%s", (self.call,))
        self.assertNotIn("Is that right", self.turn("43210"))
        self.assertIn("last 5", self.turn("98765"))
        self.assertNotIn("Is that right", self.turn("my number is 43210"))
        self.assertIn("last 5", self.turn("98765"))
        self.assertIn(hospital_desk.grouped("9123456789"), self.turn("9123456789"))
        self.assertIn("ten digit", self.turn("no"))
        self.assertNotIn("Is that right",self.turn("43210"))

    def test_mixed_language_day_and_digits_and_hindi_doctor_choice(self):
        patient, phone = self.known_caller()
        self.new_call("hi-IN", patient=False)
        self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
        self.assertIn("मोबाइल", self.turn("हेलो मुझे कल मॉर्निंग जनरल मेडिसिन का अपॉइं्टमेंट चाहिए"))
        self.assertEqual(self.db.execute("SELECT period, preferred_date IS NOT NULL FROM calls WHERE id=%s",
                                         (self.call,)).fetchone(), ("morning",True))
        words = "जीरो वन टू थ्री फोर फ़ाइव सिक्स सेवन एट नाइन".split()
        first, last = [" ".join(words[int(d)] for d in part) for part in (phone[:4],phone[4:])]
        asked = self.turn_full(first)
        self.assertTrue(asked["awaiting_digits"])
        self.assertIn("आखिरी 6 अंक", asked["reply"])
        self.assertIn("क्या यह सही", self.turn(last))
        self.assertIn("पुष्टि", self.turn("मैंने अभी बता दिया"))
        self.assertIn("जन्म", self.turn("जी हाँ सही है"))
        self.assertIn("पहला डॉक्टर", self.turn("दो अप्रैल उन्नीस सौ पचासी"))
        offer = self.turn("पहला डॉक्टर")
        self.assertIn("बुक", offer)
        self.assertNotIn("पुष्टि नहीं हो सकी", offer)
        slot = self.offered()[1]
        self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (self.call,)).fetchone())
        self.assertIn("पुष्टि हो गई", self.turn("हाँ पुष्टि करें"))
        self.assertEqual(self.db.execute("SELECT starts FROM bookings WHERE call_id=%s",
                                         (self.call,)).fetchall(), [(slot,)])

    def test_first_offer_speaks_one_time_but_page_can_choose_another(self):
        self.new_call()
        reply = self.turn("Dr Rao")
        choices = self.db.execute("SELECT slot_choices FROM calls WHERE id=%s",(self.call,)).fetchone()[0]
        self.assertGreater(len(choices), 1)
        self.assertEqual(reply.count("India time"), 1 if choices[0].date()==choices[-1].date() else len(choices))
        self.assertNotIn("option two", reply.lower())
        self.assertNotIn(choices[1].strftime("%I:%M %p"), reply)
        self.turn("option two")
        self.assertEqual(self.offered()[1], choices[1])
        self.assertIn("confirmed",self.turn("yes confirm"))

    def test_fragment_never_overrides_staff_or_emergency(self):
        for answer in ("43210 but I cannot breathe", "staff please", "मेरे सीने में दर्द है"):
            self.new_call(patient=False)
            self.turn("book an appointment with Dr Rao")
            self.turn("98765")
            result = self.turn_full(answer)
            self.assertTrue(result["triage"] if "staff" not in answer else "staff" in result["reply"])
            self.assertIsNone(self.offered())

    def test_registration_repairs_and_bounded_retries(self):
        self.new_call(patient=False)
        self.identify("97" + str(uuid4().int)[:8])
        self.assertIn("full name", self.turn("new patient"))
        self.assertIn("name first", self.turn("my date of birth is 14 April 1985"))
        self.assertIn("first and last", self.turn("yes"))
        self.assertIn("staff", self.turn("yes"))
        self.assertIsNone(self.db.execute("SELECT name FROM hospital_sessions WHERE call_id=%s",
                                         (self.call,)).fetchone()[0])

    def test_direct_followups_keep_verification_and_preferences(self):
        patient, phone = self.known_caller()
        self.new_call(patient=False)
        self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
        self.assertIn("I am here", self.turn("Can you hear me?"))
        self.assertIn("help", self.turn("I am fine."))
        self.assertIn(recognition.ASK, self.turn("book an appointment with Dr Rao"))
        for text in ("Could you please repeat that?", "tomorrow please", "morning please",
                     "General Medicine", "which doctors are available", "phir se bolo", "why do you need that"):
            answer = self.turn_full(text)
            self.assertTrue(answer["awaiting_digits"], text)
            if text == "why do you need that":
                self.assertIn("hospital record", answer["reply"])
                self.assertIn("comfortable", answer["reply"])
                self.assertNotIn(hospital_desk.ASK_PHONE_AGAIN, answer["reply"])
            elif not (UNIFIED and text.startswith("which")):    # answered, without chasing them for the number
                self.assertTrue(answer["reply"].endswith(hospital_desk.ASK_PHONE_AGAIN), text)
            if text.startswith("which"):
                self.assertIn("Dr Anil Rao", answer["reply"])
        self.assertEqual(self.db.execute("""SELECT failures,his_patient,offered,period,preferred_date IS NOT NULL
            FROM hospital_sessions h JOIN calls c ON c.id=h.call_id WHERE c.id=%s""",
            (self.call,)).fetchone(), (0,None,None,"morning",True))
        self.assertIn("date of birth", self.turn(phone))
        self.assertNotIn(hospital_desk.grouped(phone), self.turn("repeat"))
        self.assertEqual(self.turn("say that again"), hospital_desk.ASK_DOB_AGAIN)
        self.assertIn("Dr Anil Rao", self.turn("2 April 1985"))
        self.assertIn("confirm to book", self.turn("Dr Anil Rao"))
        self.assertFalse(any(a["patient_id"] == patient for a in self.hospital.appointments.values()))
        key = uuid4()
        self.assertIn("confirmed", self.turn("yes confirm", key))
        self.assertIn("confirmed", self.turn("yes confirm", key))
        self.assertRegex(self.turn("Thank you"), THANKED)
        self.assertEqual(sum(a["patient_id"] == patient for a in self.hospital.appointments.values()), 1)

    def test_mixed_requests_keep_existing_visit_separate_from_new_booking(self):
        self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
        for phrase, purpose in (
                ("हेलो मेरी अपॉइंटमेंट कब है", "check"),
                ("hello meri appointment कब है", "check"),
                ("मेरी appointment kab hai", "check"),
                ("मेरी appointment kab है", "check"),
                ("मेरा अपॉइंटमेंट kitne baje hai", "check"),
                ("प्लीज़ मेरा अपॉइंटमेंट री शेड्यूल कर दीजिए", "reschedule"),
                ("प्लीज़ मेरा अपॉइंटमेेंट रिशेड्यूल कर दीजिए", "reschedule"),
                ("प्लीज़ मेरा अपॉंटमेेंट रिशेड्यूल कर दीजिए", "reschedule"),
                ("मुझे क्या डॉक्टर का अपॉं्टमेंट चाहिए", "book"),
                ("hello meri appointment reschedule karni hai", "reschedule"),
                ("mujhe kal general medicine ki appointment book karni hai", "book")):
            with self.subTest(phrase=phrase):
                self.new_call("en-IN", patient=False)
                result = self.spoken(phrase)
                if phrase.startswith("मुझे क्या डॉक्टर"):
                    self.assertIn("विभाग", result["reply"])
                    self.assertFalse(result["awaiting_digits"])
                    result = self.spoken("जनरल मेडिसिन")
                self.assertIn("मोबाइल", result["reply"])
                self.assertTrue(result["awaiting_digits"])
                self.assertEqual(self.db.execute("SELECT stage,purpose FROM hospital_sessions WHERE call_id=%s",
                                                 (self.call,)).fetchone(), ("phone", purpose))
                self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (self.call,)).fetchone())

    def test_unrecognized_visit_with_move_word_never_defaults_to_booking(self):
        self.new_call("hi-IN", patient=False)
        self.intent.return_value = "book"
        reply = self.spoken("मेरा अपॉइ रिशेड्यूल कर दीजिए")
        if UNIFIED:     # understood as moving a visit, which starts with finding it; never as a new booking
            self.assertTrue(reply["awaiting_digits"])
            self.assertNotEqual(self.db.execute("SELECT purpose FROM hospital_sessions WHERE call_id=%s",
                                                (self.call,)).fetchone()[0], "book")
        else:
            self.assertIn("पुराने का समय बदलना", reply["reply"])
            self.assertFalse(self.db.execute("SELECT 1 FROM hospital_sessions WHERE call_id=%s", (self.call,)).fetchone())
        self.assertTrue(self.spoken("मेरा अपॉइ रिशेड्यूल कर दीजिए मुझे सांस नहीं आ रही")["triage"])

    def test_mixed_move_rechecks_identity_code_and_confirmation(self):
        patient, phone = self.known_caller()
        slot = next(s for s in self.hospital.slots.values() if s["status"] == "open" and s["doctor_id"] == 3)
        key = self.hospital.make(slot["id"], patient, "new", "front desk", None)
        hospital_link_step()
        self.new_call(patient=False)
        self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
        self.identify(phone, ask="प्लीज़ मेरा अपॉंटमेेंट रिशेड्यूल कर दीजिए")
        self.assertIn("six digit code", self.turn("2 april 1985"))
        self.assertEqual(self.hospital.appointments[key]["slot_id"], slot["id"])
        code = re.search(r"\d{6}", self.hospital.messages[-1]["body"])[0]
        self.assertIn("Dr Neha Shah can see you on", self.turn(code))
        self.assertEqual(self.hospital.appointments[key]["slot_id"], slot["id"])
        self.assertIn("Your appointment is moved to", self.turn("yes"))
        self.assertNotEqual(self.hospital.appointments[key]["slot_id"], slot["id"])
        self.assertEqual(len([a for a in self.hospital.appointments.values() if a["patient_id"] == patient]), 1)

    def test_fused_move_fragment_must_not_start_a_second_booking(self):
        self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
        phrase = "प्लीज़ मेरा अपॉइं्टमेट्र शेड्यूल कर दीजिए"
        for fragment in (phrase, "मेरा अपॉइंटमेंटर शेड्युल कर दो"):
            self.new_call("hi-IN", patient=False)
            reply = self.spoken(fragment)
            self.assertIn("जानना चाहते हैं या बदलना", reply["reply"])
            self.assertFalse(reply["awaiting_digits"])
            self.assertIsNone(hospital_desk.session(self.db,self.call))
            self.assertIn("मोबाइल",self.spoken("मेरा अपॉइंटमेंट बदलना है")["reply"])
            self.assertEqual(hospital_desk.session(self.db,self.call)[1],"reschedule")
            self.assertTrue(self.spoken(fragment + " मेरे सीने में दर्द है")["triage"])
        self.new_call("hi-IN",patient=False)
        self.assertIn("मोबाइल",self.spoken("हेलो बेरी अपॉइंटमेंट कब है")["reply"])
        self.assertEqual(hospital_desk.session(self.db,self.call)[1],"check")

    def test_clipped_move_prompts_before_verification_and_never_masks_warning(self):
        self.intent.side_effect = httpx.ReadTimeout("model unavailable")  # every turn is screened first; this must still work with the model down
        self.new_call("hi-IN", patient=False)
        phrase = "प्लीज़ मेरा अपॉइंट्टमेट र शेड्यूल कर दीजिए"
        reply = self.spoken(phrase)
        self.assertIn("जानना चाहते हैं या बदलना", reply["reply"])
        self.assertFalse(reply["awaiting_digits"])
        self.assertFalse(self.db.execute("SELECT 1 FROM hospital_sessions WHERE call_id=%s", (self.call,)).fetchone())
        self.assertIn("मोबाइल", self.spoken("मेरी बुकिंग बताएं")["reply"])
        self.assertTrue(self.spoken(phrase + " मेरे सीने में दर्द है")["triage"])

    def test_spoken_mixed_weekday_and_time_repair_during_verification(self):
        self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
        self.new_call("hi-IN", patient=False)
        self.assertIn("मोबाइल", self.spoken("मुझे फ्राइडे मॉर्निंग जनरल मेडिसिन का अपॉइंटमेंट चाहिए")["reply"])
        def preference():
            return self.db.execute("SELECT extract(isodow FROM preferred_date),period,clinic FROM calls WHERE id=%s",
                                   (self.call,)).fetchone()
        day, period, clinic = preference()
        self.assertEqual((day,period), (5, "morning"))
        self.assertIn("मोबाइल", self.spoken("मॉर्निंग नहीं आफ्टरनून में")["reply"])
        self.assertEqual(preference(), (5, "afternoon", clinic))
        self.assertIn("मोबाइल", self.spoken("actually मंडे morning please")["reply"])
        self.assertEqual(preference(), (1, "morning", clinic))

    def test_local_department_variant_still_screens_the_full_request(self):
        self.new_call(language="hi-IN", patient=False)
        self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
        words = "मुझे जनरल मेडिसम का अपॉं्टमेंट चाहिए"
        self.assertIn("मोबाइल", self.spoken(words)["reply"])
        self.assertEqual(self.db.execute("""SELECT purpose,stage FROM hospital_sessions
            WHERE call_id=%s""", (self.call,)).fetchone(), ("book","phone"))
        self.assertTrue(self.spoken(words + " मेरे सीने में दर्द है")["triage"])

    def test_plain_spoken_hindi_request_needs_no_model(self):
        for phrase in ("मुझे कल डॉक्टर का अपॉंटमेंट चाहिए", "मुझे कल डॉक्टर का अपॉं्टमेेंट चाह दे",
                       "मुझे कल डॉपटर का अपॉइं्टमेंट चाहिए", "Hello, mujhe kal doctor ka appointment chahiye"):
            self.new_call(language="hi-IN", patient=False)
            self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
            self.assertIn("विभाग", self.turn(phrase))
            self.assertTrue(self.turn_full("फिर से बोलो मेरे सीने में दर्द है")["triage"])

    def test_neutral_turn_does_not_override_distress(self):
        self.new_call(patient=False)
        self.turn("book an appointment with Dr Rao")
        self.assertTrue(self.turn_full("I am fine but I cannot breathe")["triage"])
        self.assertTrue(self.turn_full("I am fine")["triage"])
        self.assertEqual(self.turn("tomorrow please"), "")

    def test_polite_repeats_explain_the_pause_without_spending_attempts(self):
        self.new_call(language="hi-IN", patient=False)
        self.turn("book an appointment with Dr Rao")
        self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
        for phrase in ("एक बार फिर बताइए", "ज़रा फिर से बताइए", "प्लीज़ रिपीट कीजिए", "वापस बोलिए",
                       "ek baar fir se boliye", "sorry what was that", "could you say that more slowly"):
            result = self.turn_full(phrase)
            self.assertIn("पाँच अंक", result["reply"])
            self.assertTrue(result["awaiting_digits"])
        self.assertEqual(self.db.execute("SELECT failures FROM hospital_sessions WHERE call_id=%s",
                                        (self.call,)).fetchone()[0],0)
        self.assertTrue(self.turn_full("एक बार फिर बताइए मेरे सीने में दर्द है")["triage"])

    def test_local_repeat_variant_does_not_spend_a_phone_attempt(self):
        self.new_call(language="hi-IN", patient=False)
        self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
        self.spoken("मुझे कल जनरल मेडिसिन का अपॉइंटमेंट चाहिए")
        for phrase in ("फिर से बोला", "दोबारा बोलिये", "एक बार फिर बोलें"):
            result = self.spoken(phrase)
            self.assertIn("मोबाइल",result["reply"])
            self.assertTrue(result["awaiting_digits"])
        row = hospital_desk.session(self.db,self.call)
        self.assertEqual((row[0],row[8]),("phone",0))
        self.assertTrue(self.spoken("फिर से बोला मेरे सीने में दर्द है")["triage"])

    def test_quiet_hinglish_booking_repairs_across_script_and_private_fields(self):
        self.new_call("hi-IN",patient=False)
        self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
        self.assertIn("मदद",self.spoken("हैलो हैलो")["reply"])
        self.assertIn("मोबाइल",self.spoken("नमस्ते मुझे कल जनरल मेडिसिन में अपॉइंटमेंट बुक करनी है")["reply"])
        for words in ("I'll go over tomorrow afternoon", "आल गो ओवर टूमारो आफ्टरनून",
                      "आई विल गो ओवर टू मारो आफ्टरनून", "आई विल गोओवर टू मारो आफ्टरनून",
                      "एल गो ओवर टूमारो आफ्टरनून", "आई विल गो ओवर टोमोरो आफ्टरनून",
                      "अल गो टुमार आफ्टरनून", "आई विल गोओवर टुमारो आफ्टरनून", "mujhe kal ko afternoon mein chahiye"):
            self.assertIn("दोपहर की उपलब्धता", self.spoken(words)["reply"])
            self.assertEqual(self.db.execute("""SELECT period,preferred_date=
                (clock_timestamp() AT TIME ZONE 'Asia/Kolkata')::date+1 FROM calls WHERE id=%s""",
                (self.call,)).fetchone(), ("afternoon",True))
        for text in ("एक सेकेनड प्लीज़","एक सेकेंंड प्लीज़","एक सेकंड प्लीज"):
            self.assertIn("आराम", self.spoken(text)["reply"])
        self.assertIn("मोबाइल",self.spoken("प्लीज़ एक बार रिपीट कर दीजिए")["reply"])
        answer = self.spoken("एक्चुअली मुझे फ़्राइडे मॉर्निंग में चाहिए")
        self.assertIn("शुक्रवार",answer["reply"])
        self.assertIn("सुबह की उपलब्धता",answer["reply"])
        self.assertTrue(answer["awaiting_digits"])
        self.assertEqual(self.db.execute("SELECT period,extract(isodow FROM preferred_date) FROM calls WHERE id=%s",
                                        (self.call,)).fetchone(),("morning",5))
        row = hospital_desk.session(self.db,self.call)
        self.assertEqual((row[0],row[8]),("phone",0))
        self.assertTrue(self.spoken("एक सेकंड प्लीज़ मुझे सांस नहीं आ रही")["triage"])

    def test_two_part_time_correction_cannot_drop_urgent_words_or_select_a_slot(self):
        self.new_call("hi-IN",patient=False)
        self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
        self.spoken("मुझे जनरल मेडिसिन का अपॉइंटमेंट चाहिए")
        for text in ("kal morning nahi friday afternoon chahiye",
                     "कल मॉर्निंग नहीं फ़्राइडे को आफ्टरनून में चाहिए"):
            result = self.spoken(text)
            self.assertIn("शुक्रवार", result["reply"])
            self.assertIn("दोपहर की उपलब्धता", result["reply"])
            self.assertTrue(result["awaiting_digits"])
            self.assertFalse(self.offered())
        self.assertTrue(self.spoken("कल मॉर्निंग नहीं फ़्राइडे को आफ्टरनून में चाहिए मुझे सांस नहीं आ रही")["triage"])

    def test_injury_report_survives_lost_pain_word_and_preserves_emergency_priority(self):
        self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
        for text in ("The plane from my hurt knee was agonizing", "I hurt my ankle", "my knee hurts"):
            self.new_call(patient=False)
            self.spoken(text)
            row = self.db.execute("SELECT reason FROM handoffs WHERE call_id=%s", (self.call,)).fetchone()
            # the unified engine names the department for an everyday complaint and offers staff in the same breath
            self.assertTrue(row and row[0] == "Clinical question for staff" or UNIFIED and self.names_a_department(),
                            (text, row, self.db.execute("SELECT reply FROM turns WHERE call_id=%s", (self.call,)).fetchall()))
        self.new_call(patient=False)
        self.assertTrue(self.spoken("I hurt my ankle and I cannot breathe")["triage"])

    def test_mixed_ordinal_requires_the_exact_menu_and_separate_consent(self):
        self.new_call("hi-IN")
        self.assertIn("पहला डॉक्टर",self.spoken("जनरल मेडिसिन")["reply"])
        self.assertIn("पहला डॉक्टर",self.spoken("फ़र्स्ट वाले डॉक्टर प्लीज़",interrupted=True)["reply"])
        self.assertFalse(self.offered())
        self.assertIn("बुक",self.spoken("फ़र्स्ट वाले डॉक्टर प्लीज़")["reply"])
        self.assertTrue(self.offered())
        self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s",(self.call,)).fetchone())
        self.assertTrue(self.spoken("हैलो हैलो मेरे सीने में दर्द है")["triage"])

    def test_short_doctor_selection_after_contact_check_uses_current_menu(self):
        import doctor_choice
        self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
        for text, clinic in (("फ़र्स्ट वाले एक डॉक्टर प्लीज़", "h-rao"), ("सेकंड वाले", "h-iyer"),
                             ("फ़र्सस्ट वाले डॉक्टर प्लीज़", "h-rao")):
            self.new_call("hi-IN")
            self.assertIn("पहला डॉक्टर", self.spoken("जनरल मेडिसिन")["reply"])
            self.assertIn("पहला डॉक्टर", self.spoken("हैलो")["reply"])
            self.assertIn("पहला डॉक्टर", self.spoken("फिर से बताइए")["reply"])
            self.assertIn("बुक", self.spoken(text)["reply"])
            self.assertEqual(self.db.execute("SELECT clinic FROM calls WHERE id=%s",
                                             (self.call,)).fetchone()[0], clinic)
            self.assertTrue(self.offered())
            self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (self.call,)).fetchone())
        for extra in ("सेकंड वाले एक डॉक्टर", "फ़र्स्ट वाले डॉक्टर नहीं", "पहले वाले सांस नहीं आ रही"):
            self.assertIsNone(doctor_choice.position(extra))

    def test_hindi_repeats_do_not_become_registration_answers(self):
        self.new_call(language="hi-IN", patient=False)
        self.turn("book an appointment with Dr Rao")
        self.assertIn("मोबाइल", self.turn("फिर से बोलो"))
        self.assertIn("मोबाइल", self.turn("कल सुबह"))
        self.turn("96" + str(uuid4().int)[:8])
        self.assertIn("जन्म तिथि", self.turn("yes"))
        self.turn("new patient")
        self.assertIn("नाम", self.turn("say that again"))
        self.assertEqual(self.db.execute("SELECT stage,name FROM hospital_sessions WHERE call_id=%s",
                                        (self.call,)).fetchone(), ("name",None))

    def test_reasons_for_booking_bypass_neither_identity_nor_confirmation(self):
        self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
        patient, phone = self.known_caller()
        self.new_call(patient=False)
        self.assertEqual(self.identify(phone, ask="Hi, I'm having a headache and need an appointment tomorrow"),
                         HINT + hospital_desk.ASK_DOB)
        offer = self.turn("2nd April 1985")
        if UNIFIED:
            self.assertIn("General Medicine with", offer)
        else:
            self.assertIn("Dr Kavita Iyer", offer)
            self.assertIn("Dr Anil Rao", self.turn("first doctor"))
        self.assertTrue(self.offered())
        self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (self.call,)).fetchone())
        self.assertIn("confirmed", self.turn("yes please"))
        self.assertEqual(len([a for a in self.hospital.appointments.values() if a["patient_id"] == patient]), 1)

    def test_scheduling_reasons_include_mixed_speech_and_preserve_dates(self):
        self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
        for phrase in ("book an appointment for physical pain tomorrow morning",
                       "im having physcial pain I want an appointment tomorrow morning",
                       "mujhe sir dard hai kal subah appointment chahiye",
                       "मुझे सिर में दर्द है कल सुबह appointment चाहिए",
                       "मुझे कल सुबह सिर दर्द के लिए अपॉइंटमेंट बुक करनी है"):
            with self.subTest(phrase=phrase):
                self.new_call(patient=False)
                self.assertTrue(self.spoken(phrase)["awaiting_digits"])
                self.assertEqual(self.db.execute("""SELECT doctor_choice,period,preferred_date IS NOT NULL
                    FROM calls WHERE id=%s""", (self.call,)).fetchone(), ("any" if UNIFIED else "doctor","morning",True))
                self.assertIsNone(self.offered())    # preference only, identity is still pending
                self.assertFalse(self.db.execute("SELECT 1 FROM handoffs WHERE call_id=%s", (self.call,)).fetchone())

    def test_split_filler_in_time_correction_cannot_spend_phone_attempt(self):
        self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
        self.new_call("hi-IN", patient=False)
        self.spoken("मुझे जनरल मेडिसिन का अपॉइंटमेंट चाहिए")
        self.spoken("एक सेकंड प्लीज़")
        text = "एक चोली मुझे फ़्राइडे मॉर्निंग में चाहिए"
        data = self.spoken(text)
        self.assertIn("शुक्रवार", data["reply"])
        self.assertIn("सुबह", data["reply"])
        self.assertEqual(self.db.execute("""SELECT stage,failures,period FROM hospital_sessions h
            JOIN calls c ON c.id=h.call_id WHERE c.id=%s""", (self.call,)).fetchone(), ("phone",0,"morning"))
        self.assertTrue(self.spoken(text + " और मुझे सांस नहीं आ रही")["triage"])

    def test_directory_reply_and_preference_survive_registration_asides(self):
        self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
        for reason, yes, who, change, department, weekday in (
                ("I have a headache", "yes please, can you book it for tomorrow morning",
                 "any doctor is fine", "actually no I meant Friday afternoon", "General Medicine", 5),
                ("मुझे सिर में दर्द है", "जी हाँ कल सुबह का अपॉइंटमेंट चाहिए",
                 "किसी भी डॉक्टर से दिखा दीजिए", "नहीं कल नहीं शुक्रवार सुबह", "General Medicine", 5),
                ("mujhe sir dard hai", "haan ji kal subah ka appointment de dijiye",
                 "koi bhi doctor chalega", "kal nahi parso subah", "General Medicine", None)):
            with self.subTest(reason):
                self.new_call(patient=False)
                self.spoken(reason)
                for words in (yes, "I don't remember the doctor's name", who, change):
                    result = self.spoken(words)
                    self.assertTrue(result["awaiting_digits"], result)
                row = self.db.execute("""SELECT k.department,c.doctor_choice,h.failures,h.stage,
                    extract(isodow from preferred_date),preferred_date=(now() AT TIME ZONE 'Asia/Kolkata')::date+2
                    FROM calls c JOIN clinics k ON k.id=c.clinic JOIN hospital_sessions h ON h.call_id=c.id
                    WHERE c.id=%s""", (self.call,)).fetchone()
                self.assertEqual(row[:4],(department,"any",0,"phone"))
                if weekday:
                    self.assertEqual(row[4], weekday)
                else:
                    self.assertTrue(row[5])
                self.assertFalse(self.offered())

    def test_time_doctor_and_split_digits_in_one_exchange(self):
        self.new_call(patient=False)
        self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
        for text in ("I've been having a headache, can I get an appointment please",
                     "tomorrow around the morning if possible", "actually no I meant Friday afternoon",
                     "can we do the same day but morning instead", "who's the doctor",
                     "I'd like Dr Rao", "my phone number is 98765", "one second please",
                     "what do you need again", "I've already given you that"):
            self.assertTrue(self.spoken(text)["awaiting_digits"], text)
        self.assertIn(hospital_desk.grouped("9876543210"), self.spoken("the rest is 43210")["reply"])
        self.assertEqual(self.db.execute("""SELECT c.clinic,c.doctor_choice,h.stage,h.failures,period,
            extract(isodow from preferred_date),his_patient FROM calls c JOIN hospital_sessions h ON h.call_id=c.id
            WHERE c.id=%s""",(self.call,)).fetchone(),("h-rao","named","confirm_phone",0,"morning",5,None))
        self.assertFalse(self.offered())

    def test_doctor_list_and_selected_doctor_are_distinct_during_verification(self):
        self.new_call(patient=False)
        self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
        self.spoken("book an appointment for a headache")
        self.assertIn("do not have a day", self.spoken("same day morning")["reply"])
        self.assertIn("Dr Kavita Iyer", self.spoken("the list please")["reply"])
        self.spoken("I'd like Dr Rao")
        question = self.spoken("who's the doctor")
        self.assertIn("Dr Anil Rao", question["reply"])
        self.assertNotIn("Iyer", question["reply"])
        self.assertTrue(question["awaiting_digits"])
        self.assertFalse(self.offered())

    def test_qualifiers_and_ambiguous_doctors_cannot_skip_safety_or_choose_a_patient(self):
        import doctor_choice
        import department_guide
        for text in ("I've been having a severe headache and need an appointment",
                     "I've been having a headache after a fall, can I get an appointment"):
            self.assertIsNone(department_guide.visit_reason(text))
        rows = [("a","Medicine","Dr Anil Rao","general",None), ("b","Medicine","Dr Priya Rao","general",None)]
        self.assertEqual(doctor_choice.titled_matches(rows, "dr rao"), rows)
        self.assertEqual(doctor_choice.titled_matches(rows, "dr rao right now"), [])
        self.new_call(patient=False)
        self.spoken("book an appointment with Dr Rao")
        self.spoken("98765")
        self.assertTrue(self.spoken("the rest is 43210 but I can't breathe")["triage"])
        self.assertFalse(self.offered())

    def test_invitation_time_does_not_drop_denials_or_instructions(self):
        import conversation
        for text in ("टू मारो आफ्टरनून", "आई विल गो ओवर टू मारो आफ्टरनून सांस नहीं आ रही",
                     "yes tomorrow but cancel my visit", "no actually tomorrow",
                     "yes no actually tomorrow", "not tomorrow", "हाँ कल सुबह सांस नहीं आ रही"):
            self.assertIsNone(conversation.booking_time(text), text)

    def test_department_time_answer_keeps_context_and_starts_verification_only(self):
        self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
        for reason, answer, language in [
                ("I have a headache", "yes tomorrow morning", "en-IN"),
                ("I have a headache", "yes please book it for tomorrow morning", "en-IN"),
                ("I have a headache", "tomorrow morning", "en-IN"),
                ("मुझे सिर दर्द है", "हाँ कल सुबह", "hi-IN"),
                ("मुझे सिर दर्द है", "हा कल सुबह है", "hi-IN"),
                ("mujhe sir dard hai", "haan kal subah", "hi-IN")]:
            with self.subTest(answer):
                self.new_call(language, patient=False)
                self.spoken(reason)
                self.spoken("hello")
                data = self.spoken(answer)
                self.assertTrue(data["awaiting_digits"], data)
                self.assertIn("morning" if language=="en-IN" else "सुबह", data["reply"])
                self.assertEqual(self.db.execute("""SELECT stage,failures,doctor_choice,period,
                    preferred_date IS NOT NULL, offered,his_patient FROM hospital_sessions h
                    JOIN calls c ON c.id=h.call_id WHERE c.id=%s""", (self.call,)).fetchone(),
                    ("phone",0,"doctor","morning",True,None,None))

    def test_restating_first_group_and_booking_never_consumes_attempts(self):
        self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
        self.new_call(patient=False)
        self.spoken("book an appointment with Dr Rao")
        self.assertIn("General Medicine", self.spoken("i have a headache")["reply"])
        self.assertIn("first five", self.spoken("i already told you")["reply"])
        repair = self.spoken("yes")
        self.assertEqual(repair["reply"], hospital_desk.TYPE_PHONE)
        self.assertTrue(repair["awaiting_digits"])
        self.spoken("98765")
        self.assertEqual(self.db.execute("""SELECT said FROM turns WHERE call_id=%s ORDER BY at DESC LIMIT 1""",
                                         (self.call,)).fetchone()[0], "(phone number)")
        for text in ("yes", "I said 98765", "I need an appointment", "can you hear me",
                     "I said I need an appointment for Friday"):
            self.assertIn("last 5 digits", self.spoken(text)["reply"], text)
        self.assertIn(hospital_desk.grouped("9876543210"), self.spoken("43210")["reply"])
        self.assertEqual(self.db.execute("""SELECT stage,failures,his_patient FROM hospital_sessions h
            JOIN calls c ON c.id=h.call_id WHERE c.id=%s""", (self.call,)).fetchone(), ("confirm_phone",0,None))

    def test_repeated_acknowledgement_offers_speech_help_on_phone(self):
        self.new_call("hi-IN", patient=False)
        self.db.execute("UPDATE calls SET channel='phone' WHERE id=%s", (self.call,))
        self.spoken("मुझे जनरल मेडिसिन का अपॉइंटमेंट चाहिए")
        self.spoken("जी हाँ")
        repair = self.spoken("जी हाँ")
        self.assertTrue(repair["awaiting_digits"], repair)
        self.assertIn("धीरे", repair["reply"])
        self.assertNotIn("लिख", repair["reply"])
        self.assertTrue(self.spoken("मुझे सांस नहीं आ रही है")["triage"])

    def test_warning_with_department_followup_still_preempts_booking(self):
        self.new_call(patient=False)
        self.spoken("I have a headache")
        self.intent.side_effect = AssertionError("urgent warning must not wait")
        self.assertTrue(self.spoken("yes tomorrow morning but I cannot breathe")["triage"])
        self.assertFalse(self.db.execute("SELECT 1 FROM hospital_sessions WHERE call_id=%s",
                                         (self.call,)).fetchone())

    def test_reason_alone_asks_and_never_spends_an_identity_attempt(self):
        self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
        self.new_call(patient=False)
        self.assertIn("General Medicine", self.turn("I'm having headache"))
        self.assertIn("General Medicine", self.turn("please repeat"))
        self.assertIn("mobile", self.turn("yes please"))
        self.turn("98654")
        self.assertIn("last 5 digits", self.turn("it's for body pain"))
        self.assertEqual(self.db.execute("SELECT stage,failures FROM hospital_sessions WHERE call_id=%s",
                                         (self.call,)).fetchone(), ("phone",0))
        self.assertFalse(self.offered())
        self.new_call("hi-IN", patient=False)
        self.assertIn("जनरल मेडिसिन", self.turn("मेरे सिर में दर्द है"))
        self.assertIn("मोबाइल", self.turn("जी हाँ"))
        self.new_call(patient=False)
        self.assertIn("General Medicine", self.turn("body ache"))
        self.assertIn("staff", self.turn("no"))
        self.assertFalse(self.offered())

    def test_booking_reason_does_not_dismiss_red_flags_or_treatment_questions(self):
        self.intent.side_effect = httpx.ReadTimeout("model unavailable")  # every turn is screened first; this must still work with the model down
        for words in ("I need an appointment for a sudden severe headache",
                      "book for a skin allergy my throat is swelling", "I have the worst headache of my life",
                      "मुझे अचानक बहुत तेज सिर दर्द है अपॉइंटमेंट चाहिए",
                      "mujhe skin allergy hai saans nahi aa rahi", "book for body pain and chest pain"):
            with self.subTest(words=words):
                self.new_call(patient=False)
                self.assertTrue(self.spoken(words)["triage"])
                self.assertFalse(self.offered())
        for words in ("book for my headache what medicine should I take", "skin allergy can I get treatment",
                      "I need a nurse for a headache", "book an appointment for severe body pain"):
            self.new_call(patient=False)
            self.spoken(words)
            self.assertTrue(self.db.execute("SELECT 1 FROM handoffs WHERE call_id=%s", (self.call,)).fetchone())
            self.assertFalse(self.offered())

    def test_reason_keeps_named_doctor_and_does_not_confirm_a_stale_offer(self):
        self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
        self.new_call(patient=False)
        self.turn("book an appointment with Dr Iyer")
        self.assertTrue(self.spoken("I have a headache")["awaiting_digits"])
        self.assertEqual(self.db.execute("SELECT clinic,doctor_choice FROM calls WHERE id=%s",
                                         (self.call,)).fetchone(), ("h-iyer", "named"))
        self.new_call()
        self.turn("Dr Rao")
        self.assertTrue(self.offered())
        self.assertIn("General Medicine", self.turn("I have body pain"))
        self.assertFalse(self.offered())
        self.assertIn("Dr Kavita Iyer", self.turn("yes"))
        self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (self.call,)).fetchone())

    def test_do_not_launder_advice_or_unknown_qualifiers_into_an_appointment(self):
        import department_guide
        for phrase in ("मुझे इसकीनेलर्जी है और सांस नहीं आ रही", "मुझे इसकीनेलर्जी नहीं है",
                       "i need medicine for headache", "headache after a fall", "book for rash and fainting",
                       "appointment with dr rao for headache", "headache appointment today or tomorrow",
                       "dont book for body pain", "book for my child with body pain", "skin allergy and chest pain"):
            self.assertIsNone(department_guide.visit_reason(phrase), phrase)
        for phrase in ("i want an appointment for a skin allergy", "मुझे स्किन एलर्जी है appointment चाहिए",
                       "mujhe skin allergy hai appointment chahiye"):
            self.assertEqual(department_guide.visit_reason(phrase), ("skin", True))

    def test_reason_and_exact_named_doctor_preserve_the_caller_choice(self):
        self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
        self.new_call(patient=False)
        self.assertTrue(self.spoken("I have a headache, I'd like an appointment with Dr Iyer tomorrow")["awaiting_digits"])
        self.assertEqual(self.db.execute("""SELECT clinic,doctor_choice,preferred_date IS NOT NULL
            FROM calls WHERE id=%s""", (self.call,)).fetchone(), ("h-iyer","named",True))
        self.assertFalse(self.offered())

    def test_ambiguous_skin_phrase_cannot_initiate_verification_or_hide_a_warning(self):
        self.intent.side_effect = httpx.ReadTimeout("model unavailable")  # every turn is screened first; this must still work with the model down
        self.new_call("hi-IN", patient=False)
        with patch("doctor_choice.catalogue", return_value=[("h-kapoor", "Dermatology", "Dr Meera Kapoor", "skin", None)]), \
                patch("orchestrator.catalogue", return_value=[("h-kapoor", "Dermatology", "Dr Meera Kapoor", "skin",
                                                              "डॉ मीरा कपूर", "त्वचा रोग विभाग", "", "", "female")]):
            for phrase in ("मुझे इसकी नलर्जी है", "मुझे इसकीनलर्जी है", "मुझे इसकीनेलर्जी है",
                           "मुझे इसकिन एलर्जी है", "स्किनलर्जी"):
                reply = self.spoken(phrase)
                self.assertIn("त्वचा रोग विभाग", reply["reply"])
                self.assertFalse(reply["triage"] or reply["awaiting_digits"])
            self.assertFalse(self.db.execute("SELECT 1 FROM hospital_sessions WHERE call_id=%s",
                                             (self.call,)).fetchone())
            self.assertTrue(self.spoken("मुझे इसकी नलर्जी है और सांस नहीं आ रही")["triage"])
            self.new_call("hi-IN", patient=False)
            self.assertTrue(self.spoken("मुझे इसकीनलर्जी है और सांस नहीं आ रही")["triage"])
            self.assertFalse(self.offered())
        self.new_call(patient=False)
        self.turn("book an appointment")
        self.assertFalse(self.spoken("मुझे इसकी नलर्जी है")["awaiting_digits"])
        self.assertEqual(self.db.execute("SELECT doctor_choice FROM calls WHERE id=%s",
                                         (self.call,)).fetchone()[0], "department")

    def test_skin_directory_is_checked_and_booking_switch_still_applies(self):
        self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
        self.new_call(patient=False)
        self.assertIn("could not find", self.turn("I need an appointment for a skin allergy"))
        self.assertFalse(self.offered())
        self.hospital.enabled = False
        hospital_link.step()
        self.new_call(patient=False)
        self.turn("book an appointment for a headache")
        self.assertEqual(self.db.execute("SELECT reason FROM handoffs WHERE call_id=%s",
                                         (self.call,)).fetchone()[0], "Voice booking switched off")

    def test_a_known_caller_books_with_mobile_and_date_of_birth(self):
        patient, phone = self.known_caller()
        self.new_call(patient=False)
        self.assertEqual(self.identify(phone), HINT + hospital_desk.ASK_DOB)
        offer = self.turn("2nd April 1985")
        self.assertIn("Thank you, Asha.", offer)
        self.assertIn("General Medicine with Dr Anil Rao has an appointment on", offer)
        self.assertIn("Your General Medicine appointment is confirmed.", self.turn("yes please"))
        self.assertEqual([a["source"] for a in self.hospital.appointments.values() if a["patient_id"] == patient],
                         ["voice reception"])

    def test_spoken_appointment_spelling_with_headache(self):
        import department_guide
        words = "मुझे सिर में दर्द है कल अपॉइं्टमेंट बुक करनी है"
        self.new_call("hi-IN", patient=False)
        self.assertIn("मोबाइल", self.spoken(words)["reply"])
        self.assertEqual(self.db.execute("""SELECT s.stage, s.failures, c.preferred_date IS NOT NULL
            FROM hospital_sessions s JOIN calls c ON s.call_id=c.id
            WHERE c.id=%s""", (self.call,)).fetchone(), ("phone", 0, True))
        self.assertFalse(self.offered())
        for extra in (" नहीं", " सांस नहीं आ रही", " दवा बताओ"):
            self.assertIsNone(department_guide.visit_reason(words + extra))

    def test_recover_a_short_number_in_two_groups_without_registering(self):
        self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
        self.new_call("hi-IN", patient=False)
        self.spoken("मुझे सिर में दर्द है कल अपॉइंटमेंट बुक करनी है")
        self.assertIn("आखिरी तीन", self.spoken("9987766")["reply"])       # kept; the number said again replaces it
        self.assertIn("आखिरी 5", self.spoken("99887")["reply"])
        heard = self.spoken("76655")
        self.assertIn("क्या यह सही", heard["reply"])
        self.assertEqual("".join(w for w in heard["reply"] if w.isdigit()), "9988776655")
        self.assertEqual(self.db.execute("""SELECT stage,failures,patient FROM hospital_sessions
            WHERE call_id=%s""", (self.call,)).fetchone(), ("confirm_phone",0,None))
        self.assertFalse(self.offered())

    def test_a_number_with_a_digit_missing_is_read_back_and_asked_again(self):
        _, phone = self.known_caller()
        self.new_call(patient=False)
        self.turn_full("Book an appointment with Dr Rao")
        asked = self.turn_full(phone[:4] + phone[5:])
        self.assertEqual(asked["reply"], f"I heard {' '.join(phone[:4] + phone[5:])}. "
                                         "I got 9 digits. Please say the last digit.")
        self.assertTrue(asked["awaiting_digits"])
        self.assertEqual(self.turn(say_digits(phone)), f"I heard {hospital_desk.grouped(phone)}. Is that right?")

    def test_a_wrong_date_of_birth_three_times_goes_to_staff(self):
        _, phone = self.known_caller()
        self.new_call(patient=False)
        self.identify(phone)
        self.assertEqual(self.turn("5 may 1990"), hospital_desk.NEW_OR_NOT)
        self.assertEqual(self.turn("6 may 1990"), hospital_desk.NEW_OR_NOT)
        self.assertIn("I could not verify the patient.", self.turn("7 may 1990"))
        self.assertEqual(self.db.execute("SELECT reason FROM handoffs WHERE call_id=%s", (self.call,)).fetchone()[0],
                         "Patient verification failed")
        self.assertIsNone(self.db.execute("SELECT his_patient FROM calls WHERE id=%s", (self.call,)).fetchone()[0])

    def test_a_date_of_birth_tells_a_family_on_one_number_apart(self):
        _, phone = self.known_caller()
        rohan = self.hospital.register("Rohan Verma", "2012-09-30", phone)
        self.new_call(patient=False)
        self.assertEqual(self.identify(phone), HINT + hospital_desk.ASK_DOB)     # not even that there is more than one
        self.assertEqual(self.turn("30 september 2012"), "Thank you. And who is the patient to you?")      # a child
        self.assertIn("Dr Anil Rao", self.turn("I'm his father"))
        self.assertIn("has an appointment on", self.turn("Dr Iyer"))
        self.assertEqual(self.db.execute("SELECT his_patient FROM calls WHERE id=%s", (self.call,)).fetchone()[0], rohan)

    def test_twins_on_one_number_are_told_apart_by_name_after_the_date_matched(self):
        _, phone = self.known_caller()
        twin = self.hospital.register("Meera Verma", "1985-04-02", phone)
        self.new_call(patient=False)
        self.identify(phone)
        who = self.turn("2 April 1985")
        self.assertEqual(who, "Thank you. " + hospital_desk.ASK_WHO)
        self.assertIsNone(self.db.execute("SELECT his_patient FROM calls WHERE id=%s", (self.call,)).fetchone()[0])
        self.assertIn("Dr Anil Rao", self.turn("Meera"))
        self.assertEqual(self.db.execute("SELECT his_patient FROM calls WHERE id=%s", (self.call,)).fetchone()[0], twin)

    def test_a_number_on_file_and_one_that_is_not_sound_the_same(self):
        """Everything a caller can hear or see before a date of birth matches, for a taken number and a free one."""
        paths = {"book": ["5 may 1990", "no", "6 may 1990", "no", "7 may 1990"],
                 "book it new": ["5 may 1990", "yes", "Kabir Sethi", "yes"],
                 "new patient": ["new patient", "Kabir Sethi", "yes", "5 may 1990"],
                 "cancel": ["5 may 1990", "5 may 1990", "no"],
                 "move": ["5 may 1990", "6 may 1990", "OTHER", "yes", "7 may 1990"],
                 "check": ["new patient"]}
        for name, answers in paths.items():
            ask = {"cancel": "cancel my appointment", "move": "reschedule my appointment", "check": "when is my appointment"}.get(
                name, "Book an appointment with Dr Rao")
            heard = []
            for known in (True, False):
                self.hospital.failures.clear()
                # Compare both callers against identical availability after registration.
                self.everyone_hung_up()
                self.db.execute("DELETE FROM slot_holds")
                phone = "98" + str(uuid4().int)[:8]
                if known:
                    self.hospital.register("Asha Verma", "1985-04-02", phone)
                    self.hospital.register("Rohan Verma", "2012-09-30", phone)
                self.new_call(patient=False)
                said = [self.identify(phone, ask=ask)]
                for answer in answers:
                    full = self.turn_full("97" + str(uuid4().int)[:8] if answer == "OTHER" else answer)
                    said.append((sorted(full), full.get("awaiting_digits"), full.get("handoff"),
                                 re.sub(r"\d", "#", full["reply"])))
                said.append(self.db.execute("SELECT reason FROM handoffs WHERE call_id=%s", (self.call,)).fetchone())
                heard.append(said)
            self.assertEqual(heard[0], heard[1], name)

    def test_a_visit_that_is_not_found_is_looked_for_under_another_number(self):
        """The call of 25 December: a number nobody has, and the caller was sent to staff at once."""
        patient, phone = self.known_caller()
        slot = next(s for s in self.hospital.slots.values() if s["status"] == "open" and s["starts"] > datetime.now() + timedelta(days=1))
        self.hospital.desk_book(slot["id"], patient)
        self.new_call(patient=False)
        self.identify("97" + str(uuid4().int)[:8], ask="cancel my appointment")
        self.assertEqual(self.turn("2 april 1985"), hospital_desk.NO_MATCH + hospital_desk.ASK_DOB_AGAIN)
        self.assertEqual(self.turn("2 april 1985"), hospital_desk.OTHER_PHONE)
        self.assertIsNone(self.db.execute("SELECT 1 FROM handoffs WHERE call_id=%s", (self.call,)).fetchone())
        self.assertIn("Is that right", self.turn(phone))
        self.turn("yes")
        self.assertIn("six digit code", self.turn("2 april 1985"))
        self.assertEqual(self.db.execute("SELECT his_patient FROM calls WHERE id=%s", (self.call,)).fetchone()[0], patient)

    def test_a_wrong_date_does_not_open_a_record_by_name(self):
        _, phone = self.known_caller()
        self.new_call(patient=False)
        self.identify(phone)
        self.turn("5 may 1990")
        self.turn("yes")
        self.turn("Asha Verma")
        self.assertIn("staff", self.turn("yes"))
        self.assertIsNone(self.db.execute("SELECT his_patient FROM calls WHERE id=%s", (self.call,)).fetchone()[0])
        self.assertEqual(len([p for p in self.hospital.patients.values() if p["phone"] == phone]), 1)

    def test_a_new_patient_is_registered_by_voice(self):
        self.new_call(patient=False)
        phone = "97" + str(uuid4().int)[:8]
        found = self.identify(phone, ask="Book an appointment with Dr Mehta")
        self.assertEqual(found, HINT + hospital_desk.ASK_DOB)
        self.assertEqual(self.turn("14 august 1992"), hospital_desk.NEW_OR_NOT)
        self.assertEqual(self.turn("yes"), "I can register the patient now. What is the patient's full name?")
        self.assertEqual(self.turn("my name is meera joshi"), "I have the name as Meera Joshi. Is that right?")
        offer = self.turn("yes")
        registered = next(p for p in self.hospital.patients.values() if p["phone"] == phone)
        self.assertEqual((registered["full_name"], registered["registered_via"]), ("Meera Joshi", "voice reception"))
        self.assertTrue(offer.startswith(f"The patient is now registered. The patient number is {' '.join(registered['mrn'])}. "
                                         "Please keep this number."), offer)
        self.assertIn("Ophthalmology with Dr Arjun Mehta", offer)
        self.assertEqual(self.offered()[0], "h-mehta")
        self.assertIn("confirmed", self.turn("yes"))

    def test_new_family_member_and_registration_retry(self):
        existing, phone = self.known_caller()
        self.new_call(patient=False)
        self.assertEqual(self.identify(phone, ask="main naya patient hoon"), HINT + hospital_desk.ASK_DOB)
        self.assertEqual(self.turn("नया मरीज"), hospital_desk.ASK_NAME)
        self.turn("my name is meera joshi")
        self.turn("yes")
        key = str(uuid4())
        reply = self.turn("14 august 1992", key)
        self.assertIn("now registered", reply)
        self.assertEqual(self.turn("14 august 1992", key), reply)
        self.assertEqual(len([p for p in self.hospital.patients.values() if p["phone"] == phone]), 2)
        self.assertNotEqual(self.db.execute("SELECT his_patient FROM calls WHERE id=%s", (self.call,)).fetchone()[0], existing)

    def test_unmatched_lookup_never_starts_registration(self):
        self.new_call(patient=False)
        self.identify("97" + str(uuid4().int)[:8], ask="when is my appointment")
        self.turn("2 april 1985")
        self.turn("2 april 1985")
        self.assertIn("staff", self.turn("no"))
        self.assertEqual(self.db.execute("SELECT stage FROM hospital_sessions WHERE call_id=%s",
                                        (self.call,)).fetchone()[0], "failed")

    def test_first_contact_does_not_gate_human_help(self):
        self.new_call(patient=False)
        self.turn("I am not registered")
        self.assertIn("staff", self.turn("I do not have a phone"))
        self.new_call(patient=False)
        self.identify("97" + str(uuid4().int)[:8])
        self.assertTrue(self.turn_full("मुझे सांस नहीं आ रही")["triage"])

    def test_earliest_with_no_department_never_implies_general_medicine(self):
        self.new_call()
        self.assertIn("Which department", self.turn("book the next available appointment"))
        self.assertIsNone(self.offered())
        offer = self.turn("eye clinic")
        if not UNIFIED:
            self.assertIn("Which doctor", offer)
            offer = self.turn("earliest")
        self.assertIn("Ophthalmology with", offer)

    def test_hindi_booking_suggests_a_doctor_only_once_the_department_is_known(self):
        from main import call_progress
        self.new_call("hi-IN")
        self.turn("मुझे अपॉइंटमेंट बुक करना है")
        progress = call_progress(self.db, self.call)
        self.assertEqual(progress["selection"]["kind"], "department")
        self.assertIsNone(progress["clinic"])
        self.turn("नेत्र क्लिनिक में अपॉइंटमेंट बुक करें")
        progress = call_progress(self.db, self.call)
        self.assertIsNone(progress["selection"])
        self.assertTrue(progress["offer"])
        self.assertIn(self.offered()[0], {"h-shah", "h-mehta"})
        self.assertIsNone(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (self.call,)).fetchone())
        self.turn("डॉ अर्जुन मेहता")
        self.assertEqual(self.offered()[0], "h-mehta")
        self.assertIsNone(call_progress(self.db, self.call)["selection"])

    def test_named_doctor_before_identification_and_stale_yes(self):
        _, phone = self.known_caller()
        self.new_call(patient=False)
        self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
        self.identify(phone, ask="book with Dr Kavita Iyer tomorrow morning")
        self.assertIn("Dr Kavita Iyer", self.turn("2 April 1985"))
        self.assertEqual(self.offered()[0], "h-iyer")
        self.assertIn("Dr Anil Rao", self.turn("another doctor"))
        self.assertIsNone(self.offered())
        self.turn("yes")
        self.assertIsNone(self.offered())
        self.assertIn("Dr Arjun Mehta", self.turn("Dr Arjun Mehta"))
        self.assertEqual(self.offered()[0], "h-mehta")
        self.assertIn("Which doctor", self.turn("general medicine"))
        self.assertIsNone(self.offered())
        self.turn("Dr Rao")
        clinic, day, period = self.db.execute("SELECT clinic,preferred_date,period FROM calls WHERE id=%s",
                                              (self.call,)).fetchone()
        self.assertEqual((clinic, period), ("h-rao", "morning"))
        self.assertIsNotNone(day)
        self.assertIn("confirmed", self.turn("yes"))
        self.assertEqual(self.db.execute("SELECT clinic FROM bookings WHERE call_id=%s", (self.call,)).fetchall(),
                         [("h-rao",)])

    def test_time_change_keeps_named_doctor_and_emergency_supersedes_selection(self):
        self.new_call()
        self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
        self.turn("Dr Mehta")
        self.turn("tomorrow afternoon")
        self.assertEqual(self.offered()[0], "h-mehta")
        self.assertEqual(self.db.execute("SELECT period FROM calls WHERE id=%s", (self.call,)).fetchone()[0],
                         "afternoon")
        self.assertIn("Dr Neha Shah", self.turn("doctor badal do"))
        self.assertIsNone(self.offered())
        self.assertTrue(self.turn_full("Dr Shah but I can't breathe")["triage"])
        self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (self.call,)).fetchone())

    def test_spoken_doctor_recovery_is_bound_to_current_menu(self):
        self.new_call()
        self.intent.return_value = "other"
        self.assertIn("first doctor", self.turn("General Medicine"))
        self.assertIn("Dr Anil Rao", self.turn("Dr. L. Rowe"))
        self.assertIsNone(self.offered())
        self.assertIn("first doctor", self.turn("third doctor"))
        self.assertIn("Dr Anil Rao", self.turn("the first doctor please"))
        self.assertIsNotNone(self.offered())
        self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (self.call,)).fetchone())

    def test_second_doctor_in_hindi_and_changed_menu(self):
        self.new_call("hi-IN")
        self.assertIn("दूसरा डॉक्टर", self.turn("general medicine"))
        self.assertIn("कविता", self.turn("दूसरा डॉक्टर"))
        self.new_call()
        self.turn("general medicine")
        import doctor_choice
        rows = doctor_choice.catalogue(self.db)
        with patch("doctor_choice.catalogue", return_value=list(reversed(rows))):
            self.assertIn("Which doctor", self.turn("first doctor"))
        self.assertIsNone(self.offered())

    def test_doctor_correction_and_wrong_department_clear_offer(self):
        self.new_call()
        self.turn("Dr Iyer")
        self.intent.return_value = "other"
        for phrase in ("Dr Smith", "eye clinic with Dr Rao", "Dr Rao or Dr Iyer", "not Dr Rao"):
            self.assertIn("Which", self.turn(phrase))
            self.assertIsNone(self.offered())
            self.turn("yes confirm")
            self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (self.call,)).fetchone())
            self.turn("Dr Iyer")
        self.assertIn("Dr Anil Rao", self.turn("dusra doctor"))
        self.assertIsNone(self.offered())

    def test_verified_move_to_another_doctor_preserves_one_visit(self):
        self.new_call()
        self.turn("Dr Shah")
        self.turn("yes")
        booked = self.db.execute("SELECT his_appointment FROM bookings WHERE call_id=%s", (self.call,)).fetchone()[0]
        current = self.hospital.appointments[booked]["slot_id"]
        self.assertIn("six digit code", self.turn("change my doctor"))
        code = re.search(r"\d{6}", self.hospital.messages[-1]["body"])[0]
        self.assertIn("Dr Arjun Mehta", self.turn(code))
        self.assertIn("change departments", self.turn("Dr Rao"))
        self.turn("yes")
        self.assertEqual(self.hospital.appointments[booked]["slot_id"], current)
        self.assertIn("Dr Arjun Mehta can see you", self.turn("Dr Arjun Mehta"))
        self.assertEqual(self.hospital.appointments[booked]["slot_id"], current)
        self.assertIn("moved to", self.turn("yes"))
        new = self.hospital.appointments[booked]["slot_id"]
        self.assertEqual(self.hospital.slots[new]["doctor_id"], 4)
        self.assertEqual(self.db.execute("SELECT clinic,his_appointment FROM bookings WHERE call_id=%s",
                                         (self.call,)).fetchall(), [("h-mehta", booked)])

    def test_confirmed_change_with_lost_reply_uses_receipt_without_second_write(self):
        for action, kind in (("cancel","cancelled"),("reschedule","rescheduled")):
            with self.subTest(action=action):
                patient, phone = self.known_caller()
                slot = next(s for s in self.hospital.slots.values() if s["status"]=="open" and s["doctor_id"]==1)
                visit = self.hospital.make(slot["id"],patient,"new","front desk",None)
                hospital_link_step()
                self.new_call(patient=False)
                self.identify(phone,ask=action+" my appointment")
                self.assertIn("six digit code", self.turn("2 april 1985"))
                self.turn(re.search(r"\d{6}",self.hospital.messages[-1]["body"])[0])
                self.hospital.timeout_after_write = True
                key = uuid4()
                try:
                    reply = self.turn("yes",key)
                    self.assertIn("cancelled" if action=="cancel" else "moved to",reply)
                    self.assertEqual(reply,self.turn("yes",key))
                finally:
                    self.hospital.timeout_after_write = False
                self.assertEqual(sum(m["kind"]==kind and m["patient_id"]==patient
                                     for m in self.hospital.messages),1)
                self.assertEqual(sum(method=="POST" and path==f"/appointments/{visit}/{action}"
                                     for method,path,_ in self.hospital.sources),1)

    def test_no_receipt_after_cancel_pauses_without_repeating_the_change(self):
        patient, phone = self.known_caller()
        slot = next(s for s in self.hospital.slots.values() if s["status"]=="open" and s["doctor_id"]==1)
        visit = self.hospital.make(slot["id"],patient,"new","front desk",None)
        hospital_link_step()
        self.new_call(patient=False)
        self.identify(phone,ask="cancel my appointment")
        self.turn("2 april 1985")
        self.turn(re.search(r"\d{6}",self.hospital.messages[-1]["body"])[0])
        link = hospital_desk.hospital_link
        request = link.request

        def no_receipt(method, path, **params):
            if "/receipt/" in path:
                raise link.Refused("missing")
            return request(method, path, **params)

        self.hospital.timeout_after_write = True
        try:
            with patch.object(link,"request",side_effect=no_receipt):
                key = uuid4()
                answer = self.turn("yes",key)
                self.assertIn("could not confirm", answer)
                self.assertEqual(answer,self.turn("yes",key))
                self.turn("yes")
        finally:
            self.hospital.timeout_after_write = False
        self.assertTrue(self.db.execute("SELECT paused FROM calls WHERE id=%s",(self.call,)).fetchone()[0])
        self.assertEqual(sum(method=="POST" and path==f"/appointments/{visit}/cancel"
                             for method,path,_ in self.hospital.sources),1)

    def test_visit_followups_use_rechecked_appointment_instead_of_default_clinic(self):
        patient, phone = self.known_caller()
        slot = next(s for s in self.hospital.slots.values() if s["status"] == "open" and s["doctor_id"] == 3)
        self.hospital.make(slot["id"], patient, "new", "front desk", None)
        hospital_link_step()
        self.new_call(patient=False)
        self.identify(phone, ask="when is my appointment")
        self.assertIn("Dr Neha Shah", self.turn("2 april 1985"))
        self.intent.configure_mock(side_effect=None, return_value="other")  # only the safety screen asks
        self.assertIn("Dr Neha Shah",self.turn("which doctor was that"))
        self.assertRegex(self.turn("Where do I go?"), "(?i)first floor(?:,| of) Block B")
        self.assertRegex(self.turn("Thanks"), THANKED)
        self.assertIn("Dr Neha Shah",self.turn("check my appointment"))
        self.assertIn("glasses", self.turn("what do I bring"))
        self.turn("check my appointment")
        with patch("hospital_desk.upcoming", return_value=[]):
            self.assertIn("ask reception", self.turn("where do I go"))
        self.turn("check my appointment")
        changed = dict(hospital_desk.upcoming(patient)[0], starts="2098-04-20T12:00:00")
        with patch("hospital_desk.upcoming",return_value=[changed]):
            self.assertIn("details have changed", self.turn("repeat"))
        self.assertIsNone(self.offered())

    def test_checking_and_moving_an_appointment(self):
        patient, phone = self.known_caller()
        slot = next(s for s in self.hospital.slots.values() if s["status"] == "open" and s["doctor_id"] == 3)
        appointment = self.hospital.make(slot["id"], patient, "new", "front desk", None)
        hospital_link_step()
        self.new_call(patient=False)
        self.identify(phone, ask="when is my appointment")
        told = self.turn("2 april 1985")
        self.assertTrue(told.startswith("Thank you, Asha. Your next appointment is with Dr Neha Shah, Ophthalmology, on"), told)
        self.assertIn("six digit code", self.turn("I want to reschedule my appointment"))
        offer = self.turn(re.search(r"\d{6}", self.hospital.messages[-1]["body"])[0])
        self.assertIn("Dr Neha Shah can see you on", offer)
        moved = self.turn("yes")
        self.assertTrue(moved.startswith("Your appointment is moved to"), moved)
        self.assertNotEqual(self.hospital.appointments[appointment]["slot_id"], slot["id"])
        self.assertEqual(self.hospital.slots[slot["id"]]["status"], "open")

    def test_change_purpose_preserves_verification_and_replaces_request(self):
        _, phone = self.known_caller()
        self.new_call(patient=False)
        sent = len(self.hospital.messages)
        self.turn("book an appointment with Dr Rao")
        self.turn(phone)
        self.turn("move my appointment to friday")
        row = self.db.execute("SELECT purpose, stage, request, phone, failures FROM hospital_sessions WHERE call_id=%s",
                              (self.call,)).fetchone()
        self.assertEqual(row, ("reschedule","dob","move my appointment to friday",phone,0))
        self.assertIn("date of birth", self.turn("check my appointment"))
        self.assertIn("no upcoming appointments", self.turn("2 april 1985"))
        self.assertEqual(len(self.hospital.messages),sent)

    def test_failed_dob_response_retains_digit_mode_and_transcript_privacy(self):
        _, phone = self.known_caller()
        self.new_call(patient=False)
        self.identify(phone)
        miss = self.spoken("1 january 1980")
        self.assertIn("could not match", miss["reply"])
        self.assertTrue(miss["awaiting_digits"])
        self.spoken("april second nineteen eighty five")
        self.assertEqual(self.db.execute("SELECT said FROM turns WHERE call_id=%s ORDER BY at DESC LIMIT 1",
                                        (self.call,)).fetchone()[0], "(date of birth)")

    def test_worker_recovery_and_interrupted_readback_cannot_accept_unheard_number(self):
        _, phone = self.known_caller()
        self.new_call(patient=False)
        self.spoken("book an appointment with Dr Rao")
        key = str(uuid4())
        self.spoken(phone[:5])
        body = {"call_id": self.call, "turn_id": key, "text": phone[5:], "bilingual": True}
        readback = self.client.post("/internal/turn", headers=SERVICE, json=body).json()
        self.assertTrue(readback["pending_offer"])
        params = {"turn_id": key, "voice": "true"}
        path = f"/internal/calls/{self.call}/outcome"
        recovered = self.client.get(path, headers=SERVICE, params=params).json()
        for field in ("language","pending_offer","awaiting_digits","reply","triage"):
            self.assertEqual(recovered[field],readback[field])
        self.spoken("that's my number", interrupted=True)
        self.assertEqual(self.db.execute("SELECT stage FROM hospital_sessions WHERE call_id=%s",
                                         (self.call,)).fetchone()[0], "confirm_phone")
        self.assertIn("date of birth",self.turn("yes"))
        stale = self.client.get(path, headers=SERVICE, params=params).json()
        self.assertFalse(stale["reply"])
        self.assertTrue(stale["awaiting_digits"])

    def test_conflicting_assent_never_changes_an_existing_appointment(self):
        for command, reply in (
            ("cancel my appointment","yes keep it as it is"),
            ("cancel my appointment","yes move it"),
            ("cancel my appointment","yes book it"),
            ("cancel my appointment","haan rehne do"),
            ("reschedule","yes cancel it"),
            ("reschedule","yes keep it"),
            ("reschedule","हाँ रद्द कर दो"),
        ):
            with self.subTest(command=command, reply=reply):
                patient, phone = self.known_caller()
                slot = next(s for s in self.hospital.slots.values() if s["status"] == "open" and s["doctor_id"] == 1)
                key = self.hospital.make(slot["id"], patient, "new", "front desk", None)
                hospital_link_step()
                self.new_call(patient=False)
                self.identify(phone, ask=command)
                self.turn("2 april 1985")
                code = re.search(r"\d{6}", self.hospital.messages[-1]["body"])[0]
                self.assertTrue(self.spoken(code)["pending_offer"])
                self.spoken(reply)
                self.assertEqual(self.hospital.appointments[key]["status"], "booked")
                self.assertEqual(self.hospital.appointments[key]["slot_id"],slot["id"])
                self.assertFalse(self.db.execute("""SELECT 1 FROM hospital_sessions
                    WHERE call_id=%s AND stage IN ('move','cancel')""",(self.call,)).fetchone())

    def test_language_switch_and_staff_request_retire_cancellation_safely(self):
        patient, phone = self.known_caller()
        slot = next(s for s in self.hospital.slots.values() if s["status"] == "open" and s["doctor_id"] == 1)
        key = self.hospital.make(slot["id"], patient, "new", "front desk", None)
        hospital_link_step()
        self.new_call(patient=False)
        self.identify(phone, ask="cancel my appointment")
        self.turn("2 april 1985")
        code = re.search(r"\d{6}", self.hospital.messages[-1]["body"])[0]
        self.assertTrue(self.spoken(code)["pending_offer"])
        self.assertIn("रद्द कर दूँ", self.spoken("Can we speak in Hindi please")["reply"])
        self.assertIn("रद्द कर दूँ", self.spoken("yes cancel my appointment", interrupted=True)["reply"])
        self.assertTrue(self.spoken("I cannot breathe")["triage"])
        self.assertEqual(self.db.execute("""SELECT stage,target,code_digest,new_slot FROM hospital_sessions
            WHERE call_id=%s""",(self.call,)).fetchone(), ("done",None,None,None))
        self.assertEqual(self.hospital.appointments[key]["status"], "booked")

    def test_repeat_during_a_change_keeps_exact_choice_and_does_not_consent(self):
        for command in ("cancel my appointment","reschedule"):
            with self.subTest(command=command):
                patient, phone = self.known_caller()
                slot = next(s for s in self.hospital.slots.values() if s["status"] == "open" and s["doctor_id"] == 1)
                key = self.hospital.make(slot["id"], patient, "new", "front desk", None)
                hospital_link_step()
                self.new_call(patient=False)
                self.identify(phone, ask=command)
                before = len(self.hospital.messages)
                sent = self.turn_full("2 april 1985")
                self.assertIn("I requested a six digit code", sent["reply"])
                self.assertTrue(sent["awaiting_digits"])
                verification = [m for m in self.hospital.messages[before:]
                                if m["patient_id"] == patient and m["kind"] == "verification"]
                self.assertEqual(len(verification), 1)
                code = re.search(r"\d{6}", verification[0]["body"])[0]
                prompt = self.spoken(code)
                self.assertTrue(prompt["pending_offer"])
                self.assertEqual(self.spoken("could you please repeat that")["reply"],prompt["reply"])
                self.assertIn("at the same time", self.spoken("yes",interrupted=True)["reply"])
                self.assertEqual(self.spoken("please repeat")["reply"],prompt["reply"])
                self.assertEqual(self.hospital.appointments[key]["status"],"booked")
                self.assertEqual(self.hospital.appointments[key]["slot_id"],slot["id"])
                self.db.execute("UPDATE hospital_sessions SET code_until=now()-interval '1 second' WHERE call_id=%s",
                                (self.call,))
                self.assertIn("no longer be changed",self.spoken("please repeat")["reply"])
                self.turn("yes")
                self.assertEqual(self.hospital.appointments[key]["status"],"booked")
                self.assertEqual(self.hospital.appointments[key]["slot_id"],slot["id"])

    def test_cancelling_needs_the_code_sent_to_the_phone_on_record(self):
        patient, phone = self.known_caller()
        slot = next(s for s in self.hospital.slots.values() if s["status"] == "open" and s["doctor_id"] == 1)
        appointment = self.hospital.make(slot["id"], patient, "new", "front desk", None)
        hospital_link_step()
        self.new_call(patient=False)
        self.identify(phone, ask="cancel my appointment")
        sent = self.turn_full("2 april 1985")
        self.assertIn("I requested a six digit code", sent["reply"])
        self.assertTrue(sent["awaiting_digits"])
        code = re.search(r"\d{6}", self.hospital.messages[-1]["body"])[0]
        self.assertIn("That code does not match.", self.turn("one two three"))
        self.assertTrue(self.turn(say_digits(code)).startswith("Shall I cancel your appointment with Dr Anil Rao on"))
        # "Yes" during an interrupted prompt is not sufficient for a hospital write.
        response = self.client.post("/internal/turn", headers=SERVICE, json={
            "call_id":self.call, "turn_id":str(uuid4()), "text":"yes", "interrupted":True})
        self.assertIn("at the same time", response.json()["reply"])
        self.assertNotEqual(self.hospital.appointments[appointment]["status"], "cancelled")
        self.assertEqual(self.turn("yes"), "Your appointment is cancelled.")
        self.assertEqual(self.hospital.appointments[appointment]["status"], "cancelled")

    def several_visits(self, ask, *doctors):
        """A caller with one visit per doctor id, verified by the texted code. Returns (what they are then asked, appointment ids)."""
        patient, phone = self.known_caller()
        visits, after = [], datetime.min
        for doctor in doctors:
            slot = min((s for s in self.hospital.slots.values() if s["status"] == "open" and s["doctor_id"] == doctor and s["starts"] > after),
                       key=lambda s: s["starts"])
            after = slot["starts"]
            visits.append(self.hospital.make(slot["id"], patient, "new", "front desk", None))
        hospital_link_step()
        self.new_call(patient=False)
        self.identify(phone, ask=ask)
        self.turn("2 april 1985")
        return self.turn(re.search(r"\d{6}", self.hospital.messages[-1]["body"])[0]), visits

    def state_of(self, visits):
        return [self.hospital.appointments[v]["status"] for v in visits]

    def test_several_visits_are_asked_about_and_only_the_one_named_changes(self):
        self.intent.return_value = "other"
        for answer, at in (("the second one", 1), ("the one with Dr Shah", 1), ("दूसरा वाला", 1), ("the last one", 1), ("Dr Anil Rao's", 0)):
            asked, visits = self.several_visits("cancel my appointment", 1, 3)
            self.assertTrue(asked.startswith("You have 2 visits coming up. The first is with Dr Anil Rao on"), asked)
            self.assertIn("The second is with Dr Neha Shah on", asked)
            self.assertIn(("Dr Anil Rao", "Dr Neha Shah")[at], self.turn(answer), answer)
            self.assertEqual(self.state_of(visits), ["booked"] * 2)
            self.assertEqual(self.turn("yes"), "Your appointment is cancelled.")
            self.assertEqual(self.state_of(visits)[at], "cancelled")
            self.assertEqual(self.state_of(visits)[1 - at], "booked")

    def test_the_visit_named_in_the_request_needs_no_question(self):
        self.intent.return_value = "other"
        asked, visits = self.several_visits("cancel my appointment with Dr Neha Shah", 1, 3)
        self.assertTrue(asked.startswith("Shall I cancel your appointment with Dr Neha Shah on"), asked)
        asked, visits = self.several_visits("move my appointment with Dr Anil Rao to the afternoon", 1, 3)
        self.assertTrue(asked.startswith("Your appointment with Dr Anil Rao is on"), asked)
        self.assertIn("moved to", self.turn("yes"))
        self.assertEqual(self.state_of(visits), ["booked"] * 2)
        now = self.hospital.slots[self.hospital.appointments[visits[0]]["slot_id"]]["starts"]
        # the older engine reads out the patient's next visit instead, which is another one here
        expected = f"You will see Dr Anil Rao on {now:%A %B %d}" if orchestrator.enabled() else "Your next appointment is with"
        self.assertIn(expected, self.turn("what time is my appointment now?"))

    def test_a_cancellation_asked_for_over_the_greeting(self):
        """A real call, 29 December 2026: four things went wrong in it, and the visit was never cancelled."""
        self.intent.return_value = "book"
        for said in ("Cancel my appointment.", "Cancel में appoint।"):
            with self.subTest(said):
                self.new_call(patient=False)
                reply = self.spoken(said, interrupted=True)["reply"]
                self.assertNotIn("same time", reply)
                self.assertNotIn("department", reply)
                self.assertEqual(self.db.execute("SELECT purpose FROM hospital_sessions WHERE call_id=%s", (self.call,)).fetchone(), ("cancel",))

    def test_a_misheard_yes_does_not_drop_the_cancellation(self):
        self.intent.return_value = "other"
        asked, visits = self.several_visits("cancel my appointment", 1)
        with patch("listen.ask", return_value={"meaning": "no", "say": ""}):
            self.assertIn("Shall I cancel", self.turn("केस।"))
        self.assertEqual(self.state_of(visits), ["booked"])
        self.assertIn("Shall I cancel", self.spoken("Yes.", interrupted=True)["reply"])      # cut in: asked again, not done
        self.assertEqual(self.state_of(visits), ["booked"])
        self.assertEqual(self.turn("yes"), "Your appointment is cancelled.")

    def test_the_cancel_question_is_short_enough_to_wait_for(self):
        self.intent.return_value = "other"
        self.several_visits("cancel my appointment", 1)
        self.spoken("Yes.", interrupted=True)       # read out in the desk's exact words, like the question after a patient ID
        said = self.db.execute("SELECT dialogue->>'spoken' FROM turns WHERE call_id=%s ORDER BY at DESC LIMIT 1", (self.call,)).fetchone()[0]
        self.assertIn("Shall I cancel", said or "")
        self.assertNotIn("India time", said)

    def test_words_at_the_code_question_use_up_no_try(self):
        self.intent.return_value = "other"
        patient, phone = self.known_caller()
        slot = next(s for s in self.hospital.slots.values() if s["status"] == "open")
        visit = self.hospital.make(slot["id"], patient, "new", "front desk", None)
        hospital_link_step()
        self.new_call(patient=False)
        self.identify(phone, ask="cancel my appointment")
        self.turn("2 april 1985")
        code = re.search(r"\d{6}", self.hospital.messages[-1]["body"])[0]
        for said in ("it is on the other phone", "let me look for it", "my son has it", "it did not come"):
            self.assertNotIn("does not match", self.turn(said), said)
        self.assertIn("Shall I cancel", self.turn(code))
        self.assertEqual(self.state_of([visit]), ["booked"])

    def test_an_unclear_answer_to_a_cancellation_is_asked_about_once(self):
        self.intent.return_value = "other"
        for answers, end in ((("हाँ, कैंसल कर दीजिए",), "Your appointment is cancelled."), (("the blue folder", "yes"), "Your appointment is cancelled."),
                             (("no",), "Your appointment is not cancelled."), (("the blue folder", "green one"), "Your appointment is not cancelled.")):
            asked, visits = self.several_visits("cancel my appointment", 1)
            self.assertTrue(asked.startswith("Shall I cancel your appointment with Dr Anil Rao on"), asked)
            for answer in answers[:-1]:
                self.assertIn("Shall I cancel", self.turn(answer))
            self.assertEqual(self.turn(answers[-1]), end, answers)
            self.assertEqual(self.state_of(visits), ["cancelled" if end.endswith("is cancelled.") else "booked"], answers)

    def test_not_saying_which_visit_changes_nothing(self):
        self.intent.return_value = "other"
        for answers, end in ((("no, leave it",), "Nothing is changed."), (("yes", "yes"), "staff member"), (("both of them",), "staff member")):
            asked, visits = self.several_visits("cancel my appointment", 1, 3)
            for answer in answers:
                reply = self.turn(answer)
            self.assertIn(end, reply, answers)
            self.assertEqual(self.state_of(visits), ["booked"] * 2)

    def test_change_expiry_is_checked_inside_the_open_transaction(self):
        patient, phone = self.known_caller()
        slot = next(s for s in self.hospital.slots.values() if s["status"] == "open" and s["doctor_id"] == 1)
        key = self.hospital.make(slot["id"], patient, "new", "front desk", None)
        hospital_link_step()
        self.new_call(patient=False)
        self.identify(phone, ask="cancel my appointment")
        self.turn("2 april 1985")
        code = re.search(r"\d{6}", self.hospital.messages[-1]["body"])[0]
        body = {"call_id":self.call, "turn_id":str(uuid4()), "text":code, "bilingual":True}
        self.assertTrue(self.client.post("/internal/turn", headers=SERVICE, json=body).json()["pending_offer"])
        with self.db.transaction():
            self.assertTrue(hospital_desk.verified_visit(self.db,self.call,patient,key))
            self.db.execute("UPDATE hospital_sessions SET code_until=now()+interval '10 ms' WHERE call_id=%s",
                            (self.call,))
            self.db.execute("SELECT pg_sleep(0.02)")
            self.assertIsNone(hospital_desk.verified_visit(self.db,self.call,patient,key))
        replay = self.client.post("/internal/turn", headers=SERVICE, json=body).json()
        recovered = self.client.get(f"/internal/calls/{self.call}/outcome", headers=SERVICE,
                                    params={"turn_id":body["turn_id"],"voice":"true"}).json()
        for result in (replay, recovered):
            self.assertIn("requires current verification",result["reply"])
            self.assertFalse(result["pending_offer"])
        self.assertIn("no longer be changed",self.turn("yes"))
        self.assertEqual(self.hospital.appointments[key]["status"],"booked")

    def test_expired_verification_code_cannot_authorize_a_change(self):
        patient, phone = self.known_caller()
        self.new_call(patient=False)
        self.identify(phone, ask="cancel my appointment")
        before = len(self.hospital.messages)
        self.assertIn("six digit code", self.turn("2 april 1985"))
        verification = [m for m in self.hospital.messages[before:]
                        if m["kind"] == "verification" and m["patient_id"] == patient]
        self.assertEqual(len(verification), 1)
        code = re.search(r"\d{6}", verification[0]["body"])[0]
        self.db.execute("UPDATE hospital_sessions SET code_until=now()-interval '1 second' WHERE call_id=%s",(self.call,))
        self.turn(code)
        self.assertEqual(self.db.execute("SELECT reason FROM handoffs WHERE call_id=%s",(self.call,)).fetchone()[0],
                         "Patient verification failed")

    def test_bill_status_needs_the_code_too(self):
        _, phone = self.known_caller()
        self.new_call(patient=False)
        self.identify(phone, ask="bill status")
        self.assertIn("six digit code", self.turn("2 april 1985"))
        code = re.search(r"\d{6}", self.hospital.messages[-1]["body"])[0]
        self.assertEqual(self.turn(code), "I could not find a visit in the last 60 days.")

    def test_place_in_the_queue_after_identification(self):
        for text in ("How many people are ahead of me?", "when is my turn", "mera number kab aayega", "मेरा नंबर कब आएगा", "my token number",
                     "मेरे आगे कितने लोग हैं"):
            with self.subTest(text=text):
                self.assertEqual(hospital_desk.purpose_of(text.lower().rstrip("?")), "queue")
        for text in ("my number is 98765", "what is the queue like on Mondays", "how many people work here"):
            with self.subTest(text=text):
                self.assertNotEqual(hospital_desk.purpose_of(text), "queue")
        patient, phone = self.known_caller()
        slot = next(s for s in self.hospital.slots.values() if s["status"] == "open" and s["doctor_id"] == 1)
        made = self.hospital.make(slot["id"], patient, "new", "front desk", None)
        visit = {**self.hospital.view(made), "token": 97, "status": "arrived"}
        self.addCleanup(setattr, self.hospital, "queue", {})
        for ahead, language, expected in ((2, "en-IN", "2 patients are ahead of you for Dr Anil Rao."), (1, "en-IN", "1 patient is ahead of you"),
                                          (0, "en-IN", "You are next to see Dr Anil Rao."), (None, "en-IN", "you have not checked in yet"),
                                          (3, "hi-IN", "आपसे आगे 3 मरीज़ हैं")):
            with self.subTest(ahead=ahead, language=language):
                self.hospital.queue = {patient: [{"appointment": visit, "ahead": ahead}]}
                self.new_call(language, patient=False)
                if language == "en-IN":
                    self.identify(phone, ask="how many people are ahead of me")
                else:
                    for said in ("मेरे आगे कितने लोग हैं", phone, "हाँ"):
                        self.turn(said)
                reply = self.turn("2 april 1985")
                self.assertIn(expected, reply)
                self.assertEqual("97" in reply, ahead is not None)      # not a number that can be a day of the month
        self.hospital.queue = {}
        self.new_call(patient=False)
        self.identify(phone, ask="how many people are ahead of me")
        self.assertIn("I can't see a visit for you today.", self.turn("2 april 1985"))

    def test_a_day_named_before_identification_is_kept_for_the_move(self):
        patient, phone = self.known_caller()
        slot = next(s for s in sorted(self.hospital.slots.values(), key=lambda s: s["starts"])
                    if s["status"] == "open" and s["doctor_id"] == 1)
        self.hospital.make(slot["id"], patient, "new", "front desk", None)
        hospital_link_step()
        later = max(s["starts"].date() for s in self.hospital.slots.values())
        self.new_call(patient=False)
        self.identify(phone, ask=f"I need to move my appointment to {later:%A}")
        self.assertIn("six digit code", self.turn("2 april 1985"))
        offer = self.turn(re.search(r"\d{6}", self.hospital.messages[-1]["body"])[0])
        self.assertIn(f"Dr Anil Rao can see you on {later:%A %B %d}", offer)
        moved = self.turn("yes that's right")
        self.assertIn("On the day, please come to Ground floor, Block A. Bring a list of the medicines you take.", moved)

    def test_a_department_named_while_registering_is_booked(self):
        self.new_call(patient=False)
        phone = "96" + str(uuid4().int)[:8]
        self.identify(phone, ask="I am a new patient and I want an eye appointment")
        self.assertIn("full name", self.turn("1 january 1990"))      # they said that they are new: not asked again
        self.turn("Kabir Sethi")
        offer = self.turn("yes")
        self.assertIn("Ophthalmology with", offer)
        self.assertIn(self.offered()[0], {"h-shah", "h-mehta"})
        self.assertIsNone(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (self.call,)).fetchone())

    def test_a_hindi_caller_is_identified_and_booked_in_hindi(self):
        patient, phone = self.known_caller()
        self.new_call("hi-IN", patient=False)
        asked = self.turn("मुझे कल आँखों के डॉक्टर को दिखाना है")
        self.assertTrue(asked.endswith(recognition.ASK_HI), asked)
        heard = self.turn(" ".join("शून्य एक दो तीन चार पांच छह सात आठ नौ".split()[int(d)] for d in phone))
        self.assertEqual(heard, ("" if UNIFIED else "अगर मरीज अस्पताल में नए हैं, तो कहें, नया मरीज। ")
                         + "मरीज की जन्म तिथि क्या है?")
        offer = self.turn("2 अप्रैल 1985")
        self.assertTrue(offer.startswith("धन्यवाद, Asha।"), offer)
        self.assertIn("नेत्र रोग विभाग", offer)
        self.assertNotIn("पुष्टि नहीं हो सकी", offer)


class HospitalInformationTests(ConnectedCase):
    """Questions about the hospital itself are answered from the hospital system's records."""

    def ask(self, text, language="en-IN"):
        self.db.execute("UPDATE calls SET closed_at=now() WHERE closed_at IS NULL")  # the last caller hung up
        self.new_call(language, patient=False)
        return self.turn(text)

    def test_departments_doctors_and_locations(self):
        self.assertEqual(self.ask("Which departments do you have?"),
                         "The hospital has General Medicine and Ophthalmology. Which one would you like?")
        reply = self.ask("Do you have a cardiology department?")
        self.assertRegex(reply, r"does not have that department|no cardiology department")
        self.assertIn("General Medicine", reply)
        self.assertIn("Ophthalmology", reply)
        self.assertRegex(self.ask("Where is the eye clinic?"), r"^Ophthalmology is on the [Ff]irst floor,? (?:of )?Block B\.")
        doctors = self.ask("Which doctors are in the eye clinic?")
        self.assertIn("Dr Neha Shah", doctors)
        self.assertIn("Dr Arjun Mehta", doctors)
        self.assertRegex(self.ask("Where does Dr Mehta sit?"), r"Dr Arjun Mehta.*Ophthalmology.*[Ff]irst floor,? (?:of )?Block B")
        self.assertTrue(self.ask("What should I bring for the eye clinic?").startswith(
            "Here is how to prepare for Ophthalmology. Bring your current glasses."))
        self.assertTrue(self.ask("आँखों का विभाग कहाँ है?", "hi-IN").startswith("नेत्र रोग विभाग पहली मंजिल, ब्लॉक बी पर है।"))
        self.assertIn("डॉ नेहा शाह और डॉ अर्जुन मेहता", self.ask("आँखों के विभाग में कौन से डॉक्टर हैं?", "hi-IN"))

    def test_directory_before_identification_can_lead_to_a_specific_booking(self):
        from main import call_progress
        self.intent.side_effect = httpx.ReadTimeout("model unavailable")  # every turn is screened first; this must still work with the model down
        self.assertIn("describe the problem", self.ask("Which doctor should I see?"))
        self.assertIn("Dr Neha Shah", self.turn("eyes"))
        self.assertIn("describe the problem", self.turn("I don't know any doctors"))
        reply = self.turn("routine eye checkup")
        self.assertIn("Dr Neha Shah or Dr Arjun Mehta in Ophthalmology", reply)
        self.assertIn("Dr Arjun Mehta", call_progress(self.db, self.call)["selection"]["names"])
        self.assertIsNone(self.offered())
        self.assertIn(recognition.ASK, self.turn("Dr Mehta"))
        self.assertIsNone(call_progress(self.db, self.call)["selection"])
        self.assertIsNone(self.offered())
        self.assertEqual(self.db.execute("SELECT clinic FROM calls WHERE id=%s", (self.call,)).fetchone()[0], "h-mehta")

    def test_help_finding_the_right_service(self):
        self.intent.side_effect = httpx.ReadTimeout("model unavailable")  # every turn is screened first; this must still work with the model down
        self.assertIn("डॉ अर्जुन मेहता", self.ask("आँखों की जांच के लिए किस डॉक्टर को दिखाऊँ", "hi-IN"))
        self.assertIn("डॉ अर्जुन मेहता", self.ask("आँखों की जाच के लिए किस डॉक्टर को दिखाऊं", "hi-IN"))
        self.assertIn("Dr Neha Shah", self.ask("aankhon ke liye kaun sa doctor"))
        self.assertIn("Dr Kavita Iyer", self.ask("which doctor for a general checkup"))
        self.assertRegex(self.ask("which doctor for a hearing test"), r"could(?: no|n')t find|no ENT department")
        self.assertIsNone(self.offered())
        self.assertIn("Dr Neha Shah", self.ask("I have eye pain which doctor should I see"))
        self.assertEqual(self.db.execute("SELECT reason FROM handoffs WHERE call_id=%s", (self.call,)).fetchone()[0],
                         "Clinical question for staff")
        self.assertIsNone(self.offered())
        self.assertNotIn("Dr ", self.ask("I have knee pain and eye pain"))
        for phrase in ("which doctor for eyes I suddenly cannot see", "achanak dikh nahi raha",
                       "अचानक दिखाई नहीं दे रहा", "which doctor for my knee and chest pain"):
            self.assertIn("112", self.ask(phrase))
            self.assertIsNone(self.offered())

    def test_public_availability_precedes_explicit_booking(self):
        reply = self.ask("Which doctor is free tomorrow in the eye clinic?")
        self.assertIn("Dr Neha Shah", reply)
        self.assertIn("Nothing is reserved", reply)
        self.assertNotIn(hospital_desk.ASK_PHONE, reply)
        self.assertIsNone(self.db.execute("SELECT 1 FROM hospital_sessions WHERE call_id=%s", (self.call,)).fetchone())
        selected = self.turn("Book the second one")
        self.assertIn(recognition.ASK, selected)
        self.assertNotIn("is free", selected)
        self.assertEqual(self.db.execute("SELECT clinic,offered FROM calls WHERE id=%s",
                                         (self.call,)).fetchone(), ("h-mehta", None))
        self.assertIsNone(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (self.call,)).fetchone())

    def test_asked_directly_it_says_it_is_automated(self):
        reply = self.ask("Am I talking to a real person?")
        self.assertEqual(reply, "I'm the hospital's virtual receptionist, an automated assistant. "
                                "You can ask to speak to staff at any time.")
        self.assertIsNone(self.db.execute("SELECT reason FROM handoffs WHERE call_id=%s", (self.call,)).fetchone())
        self.assertIn("वर्चुअल रिसेप्शनिस्ट", self.ask("क्या आप इंसान हैं?", "hi-IN"))
        self.ask("I want to speak to a real person")
        self.assertEqual(self.db.execute("SELECT reason FROM handoffs WHERE call_id=%s", (self.call,)).fetchone()[0],
                         "Caller requested staff")

    def test_a_dose_question_gets_no_advice_and_is_not_an_emergency(self):
        reply = self.ask("How much paracetamol should I give my son?")
        self.assertTrue(reply.startswith("I can't give medical advice over the phone"), reply)
        self.assertEqual(self.db.execute("SELECT reason FROM handoffs WHERE call_id=%s", (self.call,)).fetchone()[0],
                         "Clinical question for staff")


def hospital_link_step():
    import hospital_link
    hospital_link.step()


if __name__ == "__main__":
    unittest.main()
