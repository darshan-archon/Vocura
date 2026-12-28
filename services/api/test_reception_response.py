"""The closed lines and lists that decide what is said and done with a plan."""
import re
import unittest

import steps
from reception import planner, response_builder


class NotKnownTests(unittest.TestCase):
    said = "Where can I park, and do you have a prayer room for my mother?"

    def test_it_is_said_in_the_callers_own_words(self):
        self.assertEqual(response_builder.not_known("a prayer room", self.said, "en-IN"),
                         "I don't have confirmed information about a prayer room.")
        self.assertEqual(response_builder.not_known("my mother", self.said, "en-IN"),
                         "I don't have confirmed information about your mother.")
        self.assertIn("प्रार्थना कक्ष", response_builder.not_known("प्रार्थना कक्ष", "क्या प्रार्थना कक्ष है?", "hi-IN"))

    def test_other_words_are_not_repeated(self):
        plain = "I don't have confirmed information about that."
        for phrase in ("a chapel", "", None, 5, "park and do you have a prayer room for", "a prayer room which is confirmed"):
            self.assertEqual(response_builder.not_known(phrase, self.said, "en-IN"), plain, phrase)
        for said in ("my booking confirmed", "Dr Rao cured cancer", "number 9876543210"):
            self.assertEqual(response_builder.not_known(said, said, "en-IN"), plain, said)
        self.assertNotRegex(response_builder.not_known("a prayer room", self.said, "hi-IN"), "[A-Za-z]")


class PlanTests(unittest.TestCase):
    def test_a_plan_outside_the_closed_lists_is_refused(self):
        self.assertEqual(planner.read({"about": ["parking", "why"]}, "phone", True), planner.Plan("why", ("parking",)))
        self.assertEqual(planner.read({"meaning": "wait"}, "phone", False), planner.Plan("wait"))
        for bad in (None, [], "x", {}, {"meaning": "book_now"}, {"meaning": "later"}, {"meaning": ["wait"]}, {"about": []},
                    {"meaning": "wait", "say": "It is booked."}):
            with self.assertRaises(ValueError, msg=repr(bad)):
                planner.read(bad, "phone", False)
        for bad in ({"about": "parking"}, {"about": ["patients"]}, {"about": ["parking"] * 4}, {"about": [["parking"]]},
                    {"about": ["later"]}, {"meaning": "wait"}, {"about": [], "confirm": True}):
            with self.assertRaises(ValueError, msg=repr(bad)):
                planner.read(bad, "phone", True)

    def test_the_schema_allows_exactly_what_read_accepts(self):
        offered = set()
        for question in planner.QUESTIONS:
            self.assertLessEqual(set(planner.about(question)), set(planner.choices(question)))
            asking, telling = planner.schema(question, True), planner.schema(question, False)
            self.assertFalse(asking["additionalProperties"] or telling["additionalProperties"])
            for name in asking["properties"]["about"]["items"]["enum"]:
                planner.read({"about": [name]}, question, True)
            for name in telling["properties"]["meaning"]["enum"]:
                planner.read({"meaning": name}, question, False)
                offered.add(name)
        self.assertEqual(offered, set(planner.MEANINGS))

    def test_the_prompts_stay_short(self):
        """About 130 tokens a second is what the test machine reads, and the answer must come within 4.5 seconds."""
        for question in planner.QUESTIONS:
            for asking in (True, False):
                self.assertLess(len(planner.prompt(question, asking)), 1100, (question, asking))

    def test_a_price_without_a_name(self):
        for text, want in (("how much is it", True), ("how much would we pay", True), ("kitna lagega", True), ("कितने पैसे लगेंगे", True),
                           ("how much time is there", False), ("how much longer", False)):
            self.assertEqual(planner.also(text) == ["consultation_fee"], want, text)

    def test_the_thing_that_is_asked_for(self):
        for text, want in (("do you have a prayer room?", "a prayer room"), ("and is there an atm there", "an atm"),
                           ("will the doctor speak tamil", ""), ("क्या प्रार्थना कक्ष है?", "प्रार्थना कक्ष")):
            self.assertEqual(planner.thing(text), want, text)

    def test_no_meaning_is_a_yes_an_identity_or_a_write(self):
        self.assertFalse(set(planner.MEANINGS) & {"yes", "confirm", "agree", "book", "verified", "consent"})

    def test_every_line_has_both_languages_and_one_question_at_most(self):
        for key, (english, hindi) in planner.LINES.items():
            self.assertNotRegex(hindi, "[A-Za-z]", key)
            self.assertRegex(hindi, "[ऀ-ॿ]", key)
            self.assertLessEqual(english.count("?"), 1, key)
            self.assertEqual(english.count("?"), hindi.count("?"), key)

    def test_the_second_time_is_answered_in_other_words(self):
        for meaning in ("unknown", "already_said", "unclear"):
            first = planner.line(meaning, "phone", "en-IN", again=False)
            self.assertNotEqual(first, planner.line(meaning, "phone", "en-IN", again=True), meaning)
        self.assertRegex(planner.line("unknown", "dob", "en-IN", again=True), "staff")

    def test_parts(self):
        for text, count in (("Where can I park?", 1), ("Where can I park, and do you have a prayer room?", 2),
                            ("Is there a pharmacy? And how late is it open?", 2), ("My mother and I are coming.", 0),
                            ("पार्किंग कहाँ है और कैंटीन कब खुलती है?", 2)):
            self.assertEqual(len(planner.parts(text)), count, text)

    def test_a_language_asked_for_in_a_sentence(self):
        for text, want in (("hindi mein baat kar sakte hain", "hi-IN"), ("can we do this in hindi", "hi-IN"),
                           ("क्या आप हिंदी में बात कर सकते हैं", "hi-IN"), ("could you please speak english with me", "en-IN"),
                           ("my hindi teacher is dr rao", None), ("is the form in hindi", None),
                           ("does the doctor speak hindi", None), ("i do not speak hindi", None)):
            self.assertEqual(planner.wanted_language(text), want, text)


class HeardTests(unittest.TestCase):
    CASES = (  # the open question, the words, what they mean. None: only the model may read them
        ("phone", "We have never visited this hospital", None),
        ("phone", "He hasn't been there before", None),
        ("phone", "It is our first visit", "new_patient"),
        ("phone", "We are new here", "new_patient"),
        ("phone", "You won't have any file for me", "new_patient"),
        ("phone", "main pehli baar aa rahi hoon", "new_patient"),
        ("phone", "हम पहले कभी नहीं आए", "new_patient"),
        ("phone", "मैं यहाँ नई हूँ", "new_patient"),
        ("phone", "I can't recall the number", "unknown"),
        ("phone", "no idea which number it was", "unknown"),
        ("phone", "I got a new SIM last month", None),
        ("phone", "number yaad nahi aa raha", "unknown"),
        ("phone", "मुझे नंबर नहीं पता", "unknown"),
        ("dob", "I am not sure of the year", "unknown"),
        ("dob", "She must be about seventy", None),
        ("phone", "We visited the eye clinic once", None),
        ("phone", "he has been there last month", None),
        ("dob", "वो पचास साल के हैं", None),
        ("dob", "date of birth pata nahi", "unknown"),
        ("code", "Nothing has come on my phone", "unknown"),
        ("code", "the message hasn't arrived", None),
        ("code", "कोई मैसेज नहीं आया", "unknown"),
        ("phone", "Is my son's number okay?", "someone_else"),
        ("phone", "Can I use my brother's phone number", "someone_else"),
        ("name", "His name or mine?", "someone_else"),
        ("dob", "Mine or my father's?", "someone_else"),
        ("dob", "किसकी जन्मतिथि?", "someone_else"),
        ("name", "kiska naam bataun", None),
        ("who", "It is for my daughter", "someone_else"),
        ("phone", "Hang on a minute", "wait"),
        ("dob", "I need to ask my mother", "wait"),
        ("dob", "give me a moment please", None),
        ("offer", "I have to check with my husband", "wait"),
        ("offer", "ek minute rukiye", "wait"),
        ("phone", "ज़रा रुकिए", "wait"),
        ("phone", "Why are you asking for my number?", "why"),
        ("dob", "What is that for?", "why"),
        ("dob", "Is that necessary?", "why"),
        ("phone", "number kyun chahiye aapko", "why"),
        ("dob", "आपको ये क्यों चाहिए?", "why"),
        ("phone", "I just gave it to you", "already_said"),
        ("phone", "How many times do I have to say it", None),
        ("dob", "You already asked me that", "already_said"),
        ("phone", "maine abhi bataya na", "already_said"),
        ("dob", "मैंने अभी तो बताया", "already_said"),
        ("confirm_phone", "No that is not my number", "correct"),
        ("confirm_phone", "That is wrong", "correct"),
        ("confirm_name", "You have got the surname wrong", None),
        ("confirm_phone", "नहीं ये गलत है", "correct"),
        ("confirm_phone", "galat number hai", "correct"),
        ("offer", "Mornings are too early for us", None),
        ("offer", "Do you have something later?", "later"),
        ("offer", "thoda baad ka time milega", None),
        ("offer", "Is there anything sooner", "earlier"),
        ("offer", "That is too far away", "earlier"),
        ("offer", "इससे पहले कुछ नहीं है?", None),
        ("offer", "I am working that day", "other_day"),
        ("offer", "That time doesn't suit me", "other_day"),
        ("offer", "I will be travelling then", "other_day"),
        ("offer", "us din main nahi aa sakti", None),
        ("offer", "I would prefer a different doctor", None),
        ("offer", "kisi aur doctor se milna hai", None),
        ("offer", "दूसरा डॉक्टर चाहिए", None),
        ("start", "Any of them is okay", None),
        ("start", "It doesn't matter who", None),
        ("start", "koi bhi chalega", None),
        ("start", "Who would you recommend?", "compare"),
        ("start", "इनमें से कौन अच्छा है?", None),
        ("phone", "Forget it, I will call later", "stop"),
        ("dob", "I've changed my mind", "stop"),
        ("dob", "रहने दीजिए", "stop"),
        ("phone", "Sorry, I didn't understand", "unclear"),
        ("dob", "Can you repeat that?", "unclear"),
        ("phone", "kya matlab", "unclear"),
        ("dob", "फिर से बोलिए", "unclear"),
        ("start", "What can you help me with?", "help"),
        ("phone", "I forgot it, and where do I park?", None),
        ("phone", "My chest feels heavy when I wait", None),
        ("confirm_phone", "No problem, that is right", None),
        ("offer", "My mother is not able to walk far", None),
        ("dob", "He has not been eating", None),
        ("phone", "I already told you I don't remember it", None),
        ("offer", "Is the doctor good with children?", None),
        ("phone", "The guard told us to call you", None),
        ("start", "My first child was born there", None),
        ("dob", "Do you know when the pharmacy opens?", None),
        ("offer", "Does he have any later training", None),
        ("phone", "I want to know about someone else's report", None),
        ("name", "Rohan Mehta", None),
        ("offer", "I might be late, is that allowed?", None),
    )

    def test_a_plain_answer_has_one_meaning(self):
        for question, words, meaning in self.CASES:
            with self.subTest(words):
                self.assertEqual(planner.heard(question, words), meaning)

    def test_words_that_were_not_read_leave_it_to_the_plan(self):
        for question in ("phone", "dob", "confirm_phone", "offer", "start"):
            for words in ("I don't know, she fainted", "I don't know, he drank something from the garage",
                          "he just told me his chest is tight", "ek minute, woh hil nahi rahe", "a minute ago I could not breathe",
                          "I can't come, I took all my pills", "मैं नहीं आ सकता, उठ नहीं पा रहा"):
                with self.subTest(words, question=question):
                    self.assertIsNone(planner.heard(question, words))

    def test_the_opposite_is_never_heard(self):
        for question, words in (
                *(("offer", words) for words in (
                    "Not another doctor, this one is fine", "I don't want another doctor", "दूसरे डॉक्टर नहीं यही चाहिए",
                    "kisi aur doctor ko nahi dikhana", "That's not too early for me", "It's not too far, okay",
                    "Baad ka nahi, yahi theek hai", "पहले का नहीं यही चाहिए", "I am not busy then", "I can't come alone",
                    "I can't make it any earlier, so book it", "leave it as it is", "I have not changed my mind",
                    "rehne do yahi time", "I didn't forget it", "Can my son call you back later", "leave it to Dr Rao",
                    "I need to talk to a doctor", "let me see a doctor", "I need to ask someone at the hospital",
                    "I want to check with the doctor about my medicine")),
                *(("confirm_phone", words) for words in ("No, it is correct", "That's not wrong", "nahi nahi sahi hai", "गलत नहीं है",
                                                         "no it is right", "no still my number", "is it my old number", "is that wrong",
                                                         "क्या यह गलत है")),
                *(("offer", words) for words in ("can I do anything later", "I will do it a bit later")),
                *(("phone", words) for words in ("It is not my first time there", "पहली बार नहीं है", "I have no file with me",
                                                 "Don't use my wife's number", "I need to talk to a doctor", "let me see a doctor"))):
            with self.subTest(words):
                self.assertIsNone(planner.heard(question, words))

    def test_a_meaning_belongs_to_its_question(self):
        for question, words in (("phone", "That is too early"), ("offer", "It is my old number"), ("dob", "anyone is fine"),
                                ("start", "No that is wrong")):
            with self.subTest(words):
                self.assertIsNone(planner.heard(question, words))

    def test_every_meaning_has_words_or_a_line_to_say(self):
        self.assertLessEqual({meaning for meaning, _, _ in planner.HEARD}, set(planner.MEANINGS))


class CorrectionTests(unittest.TestCase):
    """A corrected detail is only read back again. It is never looked up without a yes to that readback."""

    def test_the_end_of_a_number(self):
        fix = steps.fix_number
        self.assertEqual(fix("no the last digit is 3", "9876543210"), "9876543213")
        self.assertEqual(fix("it ends in 88", "9876543210"), "9876543288")
        self.assertEqual(fix("the last two digits are eight eight", "9876543210"), "9876543288")
        for words in ("the last two digits are eight eight", "aakhri do digit 88 hai", "आखिरी दो अंक आठ आठ हैं",
                      "नहीं, आखिरी दो अंक 88 हैं", "नहीं। आखरी 2 अंक 88 हैं।", "आख़िरी 2 अंक 88 हैं", "nahi, last two digits 88"):
            self.assertEqual(fix(words, "9876549876"), "9876549888", words)     # "two" is a count, not a digit of the number
        for words in ("the last digit is wrong", "i came last year with 3 people", "the last time was 5", "it is 3", "nope",
                      "the last two digits are 5", "last digit is 3 or 4 maybe"):
            self.assertIsNone(fix(words, "9876543210"), words)

    def test_one_part_of_a_name(self):
        fix = steps.fix_name
        self.assertEqual(fix("No, it's Rohit, not Rohan.", "Rohan Verma"), "Rohit Verma")
        self.assertEqual(fix("Not Rohan, Rohit.", "Rohan Verma"), "Rohit Verma")
        self.assertEqual(fix("Almost, the surname is Varma.", "Rohan Verma"), "Rohan Varma")
        self.assertEqual(fix("The first name is Rohit.", "Rohan Verma"), "Rohit Verma")
        for words in ("No, it's not Rohan.", "It's Amit, not Sumit.", "Is the surname needed?", "The surname is wrong.",
                      "Yes, that's her name."):
            self.assertIsNone(fix(words, "Rohan Verma"), words)


if __name__ == "__main__":
    unittest.main()
