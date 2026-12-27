"""Questions in other words than the guide's own, and everything that must not be taken for one."""
import contextlib
import json
import unittest
from pathlib import Path
from unittest.mock import patch

import dialogue_tools
import heard
import main
from reception import planner, wordings
from test_real_calls import RealCallCase
from test_reception_event import DOB
from test_urgent_words import WARNINGS

DATA = json.loads(Path(__file__).with_name("test_wordings.json").read_text(encoding="utf8"))


def page(text):
    text = heard.repair(text)
    return wordings.better(text, dialogue_tools.mentions(text))


class TableTests(unittest.TestCase):
    def test_other_wordings_find_their_page(self):
        right = sum(page(text) == [topic] for topic, text in DATA["pages"])
        self.assertGreaterEqual(right / len(DATA["pages"]), .93)

    def test_it_hardly_ever_names_a_wrong_page(self):
        wrong = [(topic, page(text), text) for topic, text in DATA["pages"] if page(text) not in ([topic], [])]
        self.assertLessEqual(len(wrong), 2, wrong)

    def test_a_booking_an_answer_or_an_illness_is_no_question_about_the_guide(self):
        for text in DATA["none"]:
            with self.subTest(text):
                self.assertEqual(wordings.pages(text), [])

    def test_no_warning_finds_a_page(self):
        for texts in WARNINGS.values():
            for text in texts:
                with self.subTest(text):
                    self.assertEqual(wordings.pages(text), [])

    def test_where_something_happens_nothing_is_read_out(self):
        for text in ("My wife is stuck in the lift", "लिफ्ट में कोई फँस गया है", "Someone fell in the car park", "There is a fire in the canteen",
                     "canteen mein aag lagi hai", "कैंटीन में आग लग गई है", "मेरी माँ बाथरूम में गिर गई हैं", "My baby swallowed a coin"):
            with self.subTest(text):
                self.assertEqual(page(text), [])

    def test_only_a_question_without_a_subject_follows(self):
        for text in ("और उसे लेने के लिए क्या लाना होगा", "मैं कहाँ पूछूँ", "मुझे कहाँ पूछना चाहिए", "क्या करना होगा", "मै किससे बात करू",
                     "और कितने बजे तक खुला रहता है", "कहाँ है", "Where can I find it?", "what does it cost", "and what do I bring for it?"):
            self.assertTrue(wordings.follows(text), text)
        for text in ("What do I need to bring?", "मुझे अपॉइंटमेंट चाहिए", "मुझे क्या करना चाहिए सीने में दर्द है", "yes", "no", "Monday", "मेरी माँ कहाँ है",
                     "What should I do, he fell"):
            self.assertFalse(wordings.follows(text), text)


class OnACallTests(RealCallCase):
    def passage(self, topic, lang):
        return self.db.execute("""SELECT passage FROM knowledge_sections WHERE fact_key=%s AND lang=%s AND status='approved_demo'
            ORDER BY version DESC LIMIT 1""", (topic, lang)).fetchone()[0]

    def calls(self, language, *turns):
        self.begin(language)
        for text, topic in turns:
            cut = text.startswith("~")
            reply = self.say(text.lstrip("~"), interrupted=True) if cut else self.say(text)
            if topic:
                self.assertEqual(reply, self.passage(topic, language[:2]), text)
        self.finished()

    def test_the_next_question_is_about_the_page_just_read(self):
        for turns in ((("मेरा कुछ सामान अस्पताल में खो गया", "lost_property"), ("~मैं कहाँ पूछूँ और उसे लेने के लिए क्या लाना होगा", "lost_property")),
                      (("हेल्प डेस्क कहाँ है", "help_desk"), ("~कहाँ है", "help_desk"), ("और कितने बजे तक खुला रहता है", "help_desk")),
                      (("मुझे अपने मेडिकल रिकॉर्ड के कॉपी चाहिए उसके लिए", "records_copy"), ("~क्या करना होगा", "records_copy")),
                      (("मुझे अस्पताल की सेवा के बारे में शिकायत करनी है", "feedback"), ("~मै किससे बात करू", "feedback"))):
            with self.subTest(turns[1][0]):
                self.calls("hi-IN", *turns)
        self.calls("en-IN", ("I had lost my photo ID.", "lost_property"), ("~Where can I find it?", "lost_property"))

    def test_two_halves_with_a_misheard_word(self):
        self.calls("hi-IN", ("क्या मैं अस्पताल में अपना छोटा", ""), ("~बाक कहीं रख सकती हूँ", "luggage"))
        self.calls("hi-IN", ("क्या मुझे", ""), ("~फ़ोन पर मेडिकल लॉ सर्टिफ़िकेट दे सकते हैं", "medical_certificate"))

    def test_what_the_desk_can_do_is_said_once(self):
        help_line, asked = "I can help with appointments and with questions about the hospital.", "How can I help you today?"
        self.assertEqual(planner.vary(f"{help_line} {asked}", asked, "en-IN"), f"{help_line} What do you need?")
        self.assertIn("I can help with", planner.vary(asked, asked, "en-IN"))

    def test_a_lost_receipt_starts_no_booking(self):
        for intent in ("book", "other"):
            with patch.object(main, "booking_intent", return_value=intent):
                self.calls("hi-IN", ("मेरी बेल की रसीद खो गई", "duplicate_receipt"))

    def test_other_words_are_answered_on_the_call(self):
        with patch.object(main.EVENT_DESK, "plan", side_effect=AssertionError("asked the model a second time")):
            for text, topic in (("Where can I put my luggage while I see the doctor?", "luggage"), ("Can the blood test be done at my house?", "home_collection"),
                                ("Which bus goes to the hospital?", "directions")):
                self.calls("en-IN", (text, topic))
            for text, topic in (("मेरी घड़ी कहीं गुम हो गई है", "lost_property"), ("क्या अपॉइंटमेंट लेना ज़रूरी है", "walk_in"), ("बाथरूम कहाँ है", "facilities")):
                self.calls("hi-IN", (text, topic))

    def test_waiting_for_staff_every_kind_of_turn_is_received(self):
        """A caller who waits and asks something that the screen calls a booking: this once ended in a server error."""
        self.begin("hi-IN")
        self.say("मुझे स्टाफ से बात करनी है")
        self.assertIsNotNone(self.one("SELECT 1 FROM handoffs WHERE call_id=%s"))
        for intent in ("book", "other", "facility", "availability"):
            with patch.object(main, "booking_intent", return_value=intent):
                self.say("क्या मैं डॉक्टर से वीडियो कॉल पर बात कर सकती हूं")
                self.say("Can I consult a doctor over a video call?")

    def test_goodbye_again(self):
        self.eyes()
        self.say("the earliest")
        self.say("yes confirm")
        self.say("thank you")
        self.say("no")
        self.assertEqual(self.say("नहीं सब हो चुका है"), "Thank you for calling. Take care.")
        self.assertEqual(len(self.made()), 1)

    def test_a_booking_in_these_words_stays_a_booking(self):
        with patch.object(main, "booking_intent", return_value="book"):
            for text in ("Can I get an appointment on Saturday?", "मुझे अपॉइंटमेंट चाहिए", "मेरी माँ को दिखाना है"):
                with self.subTest(text):
                    self.begin("hi-IN" if text[0] > "z" else "en-IN")
                    reply = self.say(text)
                    self.assertNotIn("without an appointment", reply)
                    self.assertRegex(reply, "mobile number|permission|मोबाइल|अनुमति|day|department")
                    self.finished()


CHANGE = """I want to change my appointment|I need to reschedule|Can I move my appointment to another day|I can't come on that day, please change it|My appointment needs to be moved|I have to shift my appointment|please postpone my appointment|I would like a different date for my appointment|Can you change the time of my appointment
मुझे अपॉइंटमेंट बदलना है|मुझे अपना अपॉइंटमेंट आगे बढ़ाना है|मेरा अपॉइंटमेंट दूसरे दिन कर दीजिए|अपॉइंटमेंट की तारीख बदलनी है|मुझे अपॉइंटमेंट का समय बदलना है|मुझे अपना अपॉइंटमेंट चेंज करना है|अपॉइंटमेंट शिफ्ट करना है
mujhe appointment badalna hai|appointment change karna hai|appointment aage badhana hai|appointment ki date change karni hai|mera appointment shift kar do|appointment reschedule karna hai"""
CANCEL = """I want to cancel my appointment|please cancel my appointment|I need to cancel my booking|Can you cancel my appointment|I won't be able to come, cancel it please|cancel my visit
मुझे अपॉइंटमेंट रद्द करना है|मेरा अपॉइंटमेंट कैंसल कर दीजिए|अपॉइंटमेंट कैंसिल करना है|मुझे अपना अपॉइंटमेंट कैंसल करना है|mera appointment cancel kar do|appointment cancel karna hai|mujhe appointment radd karna hai"""
NO_YES = """no|not yet|wait|maybe|I don't know|I think so|is that the only time|yes but a bit later|yes but with another doctor|yes, is parking free?|not this one|no don't book it|let me ask my wife|what was that|hmm|okay but on Tuesday|confirm what|who is the doctor|don't confirm
नहीं|अभी नहीं|रुकिए|शायद|पता नहीं|कोई और समय|हाँ लेकिन शाम को|नहीं बुक मत करो|बुक मत करना|पुष्टि मत करो|पुष्टि नहीं|कुछ ठीक करे|हा कुछ ठीक करे|क्या बुक करें|पुष्टिक|कुछ नहीं करे|पत्नी से पूछकर बताता हूँ|थाा|हाँ रुको|हाँ सुनिए|किसकी पुष्टि
nahi|abhi nahi|ruko|shayad|mat karo|book mat karo|haan par shaam ko|haan lekin doosra doctor|kya|kuch nahi|confirm nahi karna"""
OTHER = """don't cancel my appointment|if I cancel my appointment will I get a refund|cancel my mother's appointment|I don't want to change my appointment
my appointment is on Monday|I changed my mind|I want to change my doctor|I want to change my phone number|cancel|change|book|doctor|my chest hurts, move my appointment
मेरा अपॉइंटमेंट रद्द मत करो|अपॉइंटमेंट नहीं बदलना है|माँ का अपॉइंटमेंट रद्द करना है|मुझे डॉक्टर बदलना है|दर्द है अपॉइंटमेंट चाहिए|appointment cancel nahi karna"""


def split(text):
    return [one for line in text.split("\n") for one in line.split("|")]


class PlainRequestTests(unittest.TestCase):
    def test_nothing_else_is_taken_for_a_request(self):
        for text in split(OTHER):
            with self.subTest(text):
                self.assertEqual(heard.plain(text, False, True), text)

    def test_only_when_nothing_else_is_going_on(self):
        self.assertEqual(heard.plain("appointment aage badhana hai", False, False), "appointment aage badhana hai")

    def test_no_word_is_ever_turned_into_a_yes(self):
        for text in split(NO_YES) + split(CHANGE) + split(CANCEL) + split(OTHER):
            for offered in (True, False):
                self.assertIn(heard.plain(text, offered, True), (text, "no", "नहीं", "wait", "रुकिए", *(one for pair in heard.SAY.values() for one in pair)))


class PhoneCallTests(RealCallCase):
    """The first real phone call, 27 December 2026, and sentences like it."""

    def test_an_apartment_is_an_appointment_only_when_it_is_booked(self):
        import heard
        for text, right in (("I need to book an apartment.", "I need to book an appointment."), ("cancel my apartment", "cancel my appointment"),
                            ("I want an apartment tomorrow", "I want an appointment tomorrow"), ("book an ointment", "book an appointment"),
                            ("What are the visiting har?", "What are the visiting hours?"), ("What are the visiting arts?", "What are the visiting hours?"),
                            ("can I reschedule my apartment to Monday", "can I reschedule my appointment to Monday"),
                            ("apartment book karna hai", "appointment book karna hai"), ("मुझे अपार्टमेंट बुक करना है", "मुझे अपॉइंटमेंट बुक करना है")):
            self.assertEqual(heard.repair(text), right)
        for text in ("my father fell in my apartment", "there is a fire in the apartment", "I live in an apartment", "I need an ointment for a burn",
                     "I need my apartment key", "which department is for bones", "मैं अपार्टमेंट में गिर गया", "change my ointment"):
            self.assertEqual(heard.repair(text), text)

    def test_the_same_call_starts_a_booking_without_the_model(self):
        from unittest.mock import patch
        for text in ("I need to book an apartment.", "I want to book an apartment", "मुझे अपार्टमेंट बुक करना है"):
            with self.subTest(text), patch("main.booking_intent", side_effect=AssertionError("the model was asked")):
                made = self.client.post("/api/calls", json={"language": "en-IN"}).json()
                self.call, self.secret = made["call"], made["close_secret"]
                self.say("Hello?", interrupted=True)
                said = self.say(text)
                self.assertNotRegex(str(said), "staff member|स्टाफ")
                self.finished()

    def test_yes_confirm_heard_as_something_else_reads_the_offer_again(self):
        from unittest.mock import patch
        self.eyes()
        self.say("the earliest")
        for text in ("yes confirm", "confirm", "Yes, confirm.", "yes please confirm"):
            self.assertEqual(heard.plain(text, True, False), text)
        for text in ("Yes, can some", "yes come from", "Can form."):
            with patch("main.booking_intent", side_effect=AssertionError("the model was asked")):
                self.assertIn("offered time is", self.say(text))
            self.assertEqual(len(self.made()), 0)
        self.say("Yes, book it.")
        self.assertEqual(len(self.made()), 1)

    def as_new(self, name="Asha Verma", born=DOB):
        self.begin()
        self.say("I need an eye appointment")
        self.say(" ".join(self.phone))
        self.say("yes")
        self.say("new patient")
        self.say("my name is " + name)
        self.say("yes")
        self.say(born)
        return self.say("yes")

    def registering(self, language="en-IN"):
        self.begin(language, known=False)
        for text in (("मुझे आँखों के डॉक्टर का अपॉइंटमेंट चाहिए", " ".join(self.phone), "हाँ", "अमित शर्मा", "हाँ") if language == "hi-IN" else
                     ("I need an eye appointment", " ".join(self.phone), "yes", "my name is Asha Verma", "yes")):
            self.say(text)

    def registered(self):
        return [p["date_of_birth"] for p in self.hospital.patients.values() if p["phone"] == self.phone]

    def test_other_sound_over_the_greeting(self):
        from reception import event_desk
        with patch.object(event_desk.EventTurn, "plan", side_effect=AssertionError("a second model request")):
            self.begin()
            self.assertEqual(self.say("Big master from Capcom", interrupted=True), "How can I help you today?")
            self.assertIsNone(self.one("SELECT 1 FROM handoffs WHERE call_id=%s"))
        self.assertIn("mobile number", self.say("I need an eye appointment"))
        self.begin()  # words that ask for something are heard as ever, and a warning comes first
        self.assertIn("mobile number", self.say("I need an eye appointment", interrupted=True))
        self.begin()
        self.assertIn("112", self.say("chest pain", interrupted=True))

    def test_talk_in_the_room_over_the_greeting(self):
        from reception import event_desk
        with patch.object(event_desk.EventTurn, "plan", side_effect=AssertionError("a second model request")):
            self.begin()
            for text in ("So that's what this activity is about.", "He was the best player in the entire movie.", "Look at that, unbelievable."):
                self.assertRegex(self.say(text, interrupted=True), "How can I help you today|What do you need")
        self.assertIn("mobile number", self.say("I need an eye appointment"))

    def test_goodbye_when_nothing_is_open(self):
        import conversation
        for text, kind in (("Thank you.", "thanks"), ("okay thank you", "thanks"), ("ठीक है, धन्यवाद", "thanks"),
                           ("That's it. Thank you.", "done"), ("That’s all, thanks", "done"), ("ok thank you bye", "done"),
                           ("no thank you", "done"), ("नहीं धन्यवाद", "done"), ("bas itna hi", "done"), ("बस इतना ही, धन्यवाद", "done"),
                           ("ok", None), ("no", None), ("नहीं", None), ("yes", None), ("thank you I need an appointment", None),
                           ("thank you but my chest hurts", None), ("that's it, I have chest pain", None), ("", None)):
            self.assertEqual(conversation.goodbye(text), kind, text)
        for language, ask, thanks, done in (("en-IN", "Where can I park?", "Thank you.", "That's it. Thank you."),
                                            ("hi-IN", "पार्किंग कहाँ है", "धन्यवाद", "बस इतना ही, धन्यवाद")):
            with self.subTest(language):
                self.begin(language)
                self.say(ask)
                self.assertIn("anything else" if language == "en-IN" else "किसी और चीज़", self.say(thanks))
                self.assertIn("Take care" if language == "en-IN" else "ध्यान रखिए", self.say(done))
                self.finished()
        self.begin()  # a question that is open stays open, and a warning is still heard
        self.say("I need an eye appointment")
        self.assertNotIn("Take care", self.say("That's it. Thank you."))
        self.assertIn("112", self.say("thank you but I have chest pain"))

    def test_thanks_never_books_or_drops_an_offer(self):
        self.eyes()
        self.say("the earliest")
        self.assertNotIn("Take care", self.say("That's it. Thank you."))
        self.assertEqual(self.made(), [])
        self.say("yes confirm")
        self.assertEqual(len(self.made()), 1)

    def test_a_no_right_after_registering_says_who_can_correct_it(self):
        for language, no, right in (("en-IN", "No, no.", "reception can correct"), ("hi-IN", "नहीं नहीं", "ठीक कर सकता")):
            with self.subTest(language):
                self.registering(language)
                self.say("14 april 1955")
                self.say("yes" if language == "en-IN" else "हाँ")
                self.assertIn(right, self.say(no, interrupted=True))
                self.assertEqual(self.made(), [])
                self.finished()
                self.db.execute("DELETE FROM hospital_sessions WHERE call_id=%s", (self.call,))
                self.hospital.patients.clear()

    def test_a_new_patients_date_of_birth_is_read_back(self):
        """On 27 December a real phone call registered 1954 where 1955 was on the script, and nobody heard it."""
        from redact import spoken_back
        self.registering()
        self.assertEqual(self.say("14 april 1954"), "I have the date of birth as 14 April 1954. Is that right?")
        self.assertNotIn("1954", spoken_back(self.last))
        self.assertEqual(self.registered(), [])
        self.assertIn("14 April 1954", self.say("yes", interrupted=True))
        self.assertEqual(self.registered(), [])
        self.assertIn("14 April 1955", self.say("no, 14 april 1955"))
        self.assertEqual(self.registered(), [])
        self.assertIn("now registered", self.say("yes"))
        self.assertEqual([str(d) for d in self.registered()], ["1955-04-14"])
        self.assertIsNone(self.one("SELECT born FROM hospital_sessions WHERE call_id=%s")[0])
        self.finished()
        self.registering()
        self.say("3 march 1960")
        self.assertIn("day, month and year", self.say("no"))
        self.say("2 march 1960")
        self.assertIn("date of birth", self.say("repeat"))
        self.assertEqual(self.registered(), [])
        self.say("yes that's right")
        self.assertEqual([str(d) for d in self.registered()], ["1960-03-02"])

    def test_the_date_is_read_back_in_hindi_and_an_emergency_goes_first(self):
        from redact import spoken_back
        self.registering("hi-IN")
        self.assertEqual(self.say("14 अप्रैल 1955"), "मैंने जन्म तिथि 14 अप्रैल 1955 लिखी है। क्या यह सही है?")
        self.assertNotIn("1955", spoken_back(self.last))
        self.say("मेरे सीने में बहुत दर्द है")
        self.assertEqual(self.one("SELECT reason FROM handoffs WHERE call_id=%s")[0], "Urgency or distress")
        self.assertEqual(self.registered(), [])

    def test_new_patient_who_already_has_a_record(self):
        reply = self.as_new()
        self.assertIn("The patient already has a record.", reply)
        self.assertNotIn("staff member", reply)
        self.assertEqual(self.one("SELECT his_patient FROM calls WHERE id=%s")[0], self.patient)
        self.assertNotIn(self.hospital.patients[self.patient]["mrn"], reply.replace(" ", ""))
        self.say("the earliest")
        self.say("yes confirm")
        self.assertEqual(len(self.made()), 1)

    def test_a_locked_or_failed_date_check_is_not_got_round(self):
        from unittest.mock import patch
        import hospital_link
        real = hospital_link.request
        def locked(method, path, **rest):
            if path.endswith("/verify"):
                raise hospital_link.Refused("locked")
            return real(method, path, **rest)
        with patch.object(hospital_link, "request", locked):
            self.assertIn("staff member", self.as_new())
        self.assertIsNone(self.one("SELECT his_patient FROM calls WHERE id=%s")[0])
        self.finished()
        self.begin()
        self.say("I need an eye appointment")
        self.say(" ".join(self.phone))
        self.say("yes")
        self.say("3 april 1985")
        self.assertIn("staff member", self.say("new patient"))
        self.assertIsNone(self.one("SELECT his_patient FROM calls WHERE id=%s")[0])

    def test_the_model_is_kept_awake_only_when_idle(self):
        import asyncio, time
        from unittest.mock import patch
        import main, model_gate, models
        async def run():
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(models.keep_awake(every=0.05), 0.4)
        for idle, asked in ((0.0, True), (time.monotonic() + 60, False)):
            with patch.object(model_gate.PLACES, "last_success", idle), patch.object(model_gate, "warm") as warm, patch.object(main, "booking_intent", side_effect=ValueError) as ask:
                asyncio.run(run())
            self.assertEqual((warm.called, ask.called), (asked, asked))


class PlainRequestCallTests(RealCallCase):
    def test_moving_and_cancelling_in_other_words(self):
        for texts, purpose in ((CHANGE, "reschedule"), (CANCEL, "cancel")):
            for text in split(texts):
                with self.subTest(text):
                    self.begin("hi-IN" if text[0] > "z" else "en-IN")
                    self.say(text)
                    self.assertEqual(self.one("SELECT purpose FROM hospital_sessions WHERE call_id=%s")[0], purpose)
                    self.finished()

    def test_the_owners_seven_ways_to_say_yes(self):
        """Approved on 27 December 2026. Each books the time on offer once, but not if it cut the offer short, and not as part of more."""
        for text in ("हा पुष्टि कर", "हा पक्का करे", "हा बुक करें", "हाँ कॉन्फ्रम", "हाँ यही ठीक है", "जी हाँ बुक कर दो", "haan theek hai book karo"):
            with self.subTest(text):
                self.eyes()
                self.say("the earliest")
                before = len(self.made())
                self.say(text, interrupted=True)
                self.assertEqual(len(self.made()), before)
                self.say(text + " लेकिन शाम को")
                self.assertEqual(len(self.made()), before)
                self.say("the earliest")
                self.say(text)
                self.assertEqual(len(self.made()), before + 1)
                self.finished()

    def test_an_unclear_answer_never_books(self):
        for text in split(NO_YES):
            with self.subTest(text):
                self.eyes()
                self.say("the earliest")
                self.say(text)
                self.assertEqual(self.made(), [])
                self.finished()
