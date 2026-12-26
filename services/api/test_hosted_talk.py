"""The hosted model in a conversation, with a pretend one: what may be sent, what is believed, and that a call goes on without it."""
import unittest
from datetime import date
from unittest.mock import patch

import hosted
import main
from reception import answer, interpret, outgoing, planner
from test_demo_call import DemoCase
from test_reception_event import DOB
from test_services_guide import PASSAGE

ROWS = [("h-shah", "Ophthalmology", "Dr Neha Shah", "eye", "डॉ नेहा शाह"), ("h-rao", "General Medicine", "Dr Anil Rao", "general", "डॉ अनिल राव")]
SATURDAY = date(2026, 12, 26)


def wish(*changes, visit=True, meaning="none"):
    return {"wants_visit": visit, "meaning": meaning, "changes": [dict(zip(("key", "value", "said"), one)) for one in changes]}


def told(*subjects, meaning="none"):
    return {"subjects": list(subjects), "meaning": meaning}


class InterpretTests(unittest.TestCase):
    def read(self, value, words):
        return interpret.read(value, "start", words, ROWS, SATURDAY)

    def test_only_what_was_said_and_what_the_hospital_has(self):
        words = "my mum's sight is getting worse, whenever Monday is good"
        plan, proposals = self.read(wish(("day", "monday", "Monday")), words)
        self.assertEqual((plan.meaning, proposals), ("none", [{"kind": "start", "goal": "book"}, {"kind": "prefer", "key": "day", "value": "2026-12-28"}]))
        for bad in (wish(("day", "tuesday", "Tuesday")), wish(("department", "cardiology", "sight")), wish(("day", "someday", "Monday")),
                    wish(("doctor", "dr who", "Monday")), wish(("day", "monday", "")), wish(meaning="book it"),
                    wish(("day", "monday", "Monday"), ("day", "today", "good")),
                    wish(("department", "general medicine", "sight"), ("doctor", "dr neha shah", "mum")),
                    wish(*[("day", "monday", "Monday")] * 5)):
            with self.subTest(bad), self.assertRaises((ValueError, KeyError)):
                self.read(bad, words)

    def test_it_has_no_word_for_a_yes_a_cancellation_or_an_emergency(self):
        for question in ("start", "offer"):
            allowed = str(interpret.schema(question)) + str(answer.schema(question))
            for word in ("confirm", "cancel_visit", "urgent", "emergency", "consent", "phone", "birth"):
                self.assertNotIn(f"'{word}'", allowed)


class QuestionTests(unittest.TestCase):
    def test_a_question_or_a_request(self):
        for text in ("Is there a pool", "so where do I leave the car", "I am coming by car, where do I park", "वहाँ खाना मिलता है क्या", "gaadi kahan lagaun",
                     "My mum is slow. Can she sit down somewhere", "That is far, isn't it?"):
            self.assertTrue(answer.asks(text), text)
        for text in ("I would love to see the people who look after sight", "whenever Monday is good", "the one who raised me needs to be seen",
                     "मुझे आँखों वाले डॉक्टर को दिखाना है", "it is for when I am back"):
            self.assertFalse(answer.asks(text), text)


class ProofTests(unittest.TestCase):
    def read(self, change, words):
        return interpret.read(wish(change), "start", words, ROWS, SATURDAY)[1]

    def test_another_family_member_is_not_believed(self):
        words = "my mum needs to come in next week"
        with self.assertRaises(ValueError):
            self.read(("patient", "father", "mum"), words)
        self.assertEqual(self.read(("patient", "mother", "mum"), words)[0], {"kind": "subject", "relation": "mother"})

    def test_a_day_that_was_not_said_is_left_open(self):
        for change, words in ((("day", "monday", "next week"), "my eyes need a look next week"), (("day", "monday", "monday"), "my eyes need a look but not on monday"),
                              (("part_of_day", "morning", "some time"), "my eyes need a look some time")):
            with self.subTest(words):
                self.assertEqual(self.read(change, words), [{"kind": "start", "goal": "book"}])

    def test_a_doctor_must_be_named(self):
        with self.assertRaises(ValueError):
            self.read(("doctor", "dr neha shah", "somebody good"), "I want somebody good")


class SubjectTests(unittest.TestCase):
    def test_no_answer_contradicts_itself(self):
        self.assertNotIn("offtopic", str(answer.schema("start")))
        self.assertEqual(answer.read(told("luggage", meaning="unclear"), "start"), planner.Plan("none", ("luggage",)))
        self.assertLessEqual(set(answer.GLOSS), set(answer.SUBJECTS))

    def test_it_has_no_place_for_words_of_its_own(self):
        self.assertEqual(set(answer.schema("start")["properties"]), {"subjects", "meaning"})


class OutgoingTests(unittest.TestCase):
    DOCTORS = ("Dr Neha Shah", "डॉ नेहा शाह")
    WORDS = frozenset("phone charging points parking wifi lobby desk bags free test मोबाइल चार्ज टेस्ट खून मंदिर".split())

    def leaves(self, text):
        return outgoing.may_leave(text, self.DOCTORS, self.WORDS)

    def test_a_name_stays_here(self):
        for text in ("Can rina plug in somewhere?", "रीना को कहाँ बैठना चाहिए?", "Rina needs somewhere to plug in.", "would Priya manage there", "is priya allowed in",
                     "Can zubaida plug in somewhere?", "Zubaida needs somewhere to sit", "ज़ुबैदा को कहाँ बैठना चाहिए?", "it is for neha", "Mr Fernandez has a bag",
                     "my name is something", "we came with Zubaida yesterday", "98450 12345 is it there", "क्या ज़ुबैदा को बैठना है"):
            with self.subTest(text):
                self.assertEqual(self.leaves(text), "")

    def test_a_question_without_one_may_leave(self):
        for text in ("My battery is dying, can I plug in somewhere while I sit there?", "Would I be able to feed my little one somewhere private?",
                     "Could a nurse come over to our place to take the blood instead?", "Is it all right if I just show up?", "Is there a temple or a mosque inside?",
                     "My son lives abroad, could he get my old scans from you?", "मेरा मोबाइल बंद होने वाला है, वहाँ कहीं लगा सकते हैं क्या?",
                     "क्या मैं बिना आए घर से डॉक्टर से बात कर सकता हूँ?", "क्या कोई घर आकर टेस्ट के लिए खून ले जाएगा?", "Is Dr Neha Shah good with children?",
                     "I would love to see the people who look after sight", "Have you got a landing place for helicopters?"):
            with self.subTest(text):
                self.assertEqual(self.leaves(text), text)


class HostedCallTests(DemoCase):
    def setUp(self):
        super().setUp()
        self.sent, self.value = [], None
        self.intent.return_value = "other"
        self.enterContext(patch.object(main.EVENT_DESK, "hosted_ready", staticmethod(lambda: True)))
        self.enterContext(patch.object(hosted, "ask", side_effect=self.model))
        self.enterContext(patch.dict("os.environ", V2S_HOSTED_SYNTHETIC="1"))
        self.local = self.enterContext(patch.object(main.EVENT_DESK, "plan", return_value=planner.Plan("unclear")))

    def model(self, role, system, user, schema, *, call_id, policy):
        self.sent.append((role, system, user, policy()))
        if self.value is None:
            raise hosted.Unavailable("timeout")
        if not hosted._fits(self.value, schema):
            raise hosted.Unavailable("invalid")
        return self.value

    def test_a_request_that_no_rule_could_read_goes_on_as_a_booking(self):
        self.begin()
        self.value = wish(("department", "ophthalmology", "the people who look after sight"))
        self.assertIn("mobile number", self.say("I would love to see the people who look after sight"))
        self.assertEqual([one[0] for one in self.sent], ["interpret"])
        self.assertEqual((self.sent[0][3].engine, self.sent[0][3].stage, self.sent[0][3].synthetic), ("event", "public", True))
        self.assertEqual(self.made(), [])
        self.local.assert_not_called()

    def test_identity_answers_are_never_sent(self):
        self.begin()
        self.say("I need an eye appointment")
        self.value = told("wifi")
        for words in ("well it is the one my cousin gave me", " ".join(self.phone), "that should be it I suppose", "yes", "in the spring some time ago", DOB):
            self.say(words)
        self.assertEqual(self.sent, [])

    def test_names_and_numbers_stay_here(self):
        self.begin()
        self.value = told("wifi")
        for words in ("Would Priya manage to find something nice there?", "My name is something else, is that fine there?",
                      "Is 98450 12345 somewhere in there?", "मेरा नाम कहीं वहाँ है क्या?",
                      "Can rina find something nice there?", "Rina would like somewhere nice there"):
            self.say(words)
        self.assertEqual(self.sent, [])

    def test_a_question_is_answered_from_approved_text(self):
        self.begin()
        self.value = told("phone_charging")
        self.assertIn(PASSAGE["en", "phone_charging"], self.say("Could my dead mobile get some power somewhere there?"))
        self.assertEqual({one[0] for one in self.sent}, {"answer"})

    def test_what_we_do_not_know_is_said(self):
        self.begin()
        self.value = told()
        self.assertIn("I don't have confirmed information", self.say("Is there a swimming pool there?"))
        self.assertIn("I don't have confirmed information", self.say("Have you got a landing place for helicopters?"))

    def test_without_it_the_call_goes_on_as_before(self):
        self.begin()
        self.value = None
        self.say("I would love to see the people who look after sight")
        self.assertEqual(len(self.sent), 1)
        self.local.assert_called()
        self.assertTrue(self.last)

    def test_an_answer_that_was_not_said_is_not_believed(self):
        self.begin()
        self.value = wish(("department", "ophthalmology", "an eye doctor"))
        self.say("I would love to see somebody nice about it")
        self.local.assert_called()
        self.assertNotIn("mobile number", self.last)

    def test_it_cannot_say_yes_to_an_offer(self):
        self.begin()
        self.say("I need an eye appointment")
        self.identify(day=None)
        self.say("the earliest")
        self.value = wish(visit=True)
        self.say("that would suit all of us rather nicely I would imagine")
        self.assertEqual(self.made(), [])
        self.assertIsNotNone(self.one("SELECT offered FROM calls WHERE id=%s")[0])

    def test_an_offer_waits_while_the_caller_thinks(self):
        self.begin()
        self.say("I need an eye appointment")
        self.identify(day=None)
        self.say("the earliest")
        self.value = wish(visit=True)
        self.local.return_value = planner.Plan("wait")
        self.assertRegex(self.say("I had better check with the better half on this"), "(?i)take your time|Say yes confirm")
        self.local.assert_called()
        self.assertEqual(self.made(), [])

    def test_not_for_somebody_else_in_the_middle_of_a_visit(self):
        self.begin()
        self.say("I need an eye appointment")
        self.identify(day=None)
        self.say("the earliest")
        self.value = wish(("patient", "mother", "the one who raised me"))
        self.say("this ought to be for the one who raised me")
        self.assertEqual(self.made(), [])
        self.assertEqual(self.memory()[0], "s1")

    def test_staff_or_an_emergency_never_wait_for_it(self):
        self.begin()
        self.value = told("wifi")
        self.say("I have chest pain")
        self.say("is there somewhere to sit?")
        self.assertEqual(self.sent, [])
        self.assertIsNone(main.hosted_policy(self.call).stage)
