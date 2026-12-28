"""The wait after a caller stops: short after a whole answer, long in the middle of a number or a sentence."""
import unittest

from pauses import DIGITS, LONG, NORMAL, QUICK, SHORT, digits, quiet_after


class QuietAfterTests(unittest.TestCase):
    def check(self, expected, *cases):
        for text, field in cases:
            with self.subTest(text=text, field=field):
                self.assertEqual(quiet_after(text, field), expected)

    def test_whole_answers_are_quick(self):
        self.check(QUICK, ("Yes.", None), ("Yes, please.", None), ("जी हाँ।", None), ("ठीक है", None), ("haan ji", None),
                   ("What time does the pharmacy open?", None), ("9876543210.", "phone"), ("98765 43210", None),
                   ("+91 98765 43210", "phone"), ("14th March 1985", "dob"), ("14/03/1985", "new_dob"), ("482913", "code"))

    def test_the_middle_of_a_number_is_never_cut(self):
        self.check(DIGITS, ("My number is 98765", None), ("98765", "phone"), ("987 65", "phone"), ("14th March", "dob"),
                   ("4829", "code"), ("९८७६५", "phone"))

    def test_spoken_digits_are_not_ordinary_phrases(self):
        self.check(DIGITS, ("nine eight seven six five", "phone"), ("नौ नौ आठ आठ सात",None))
        self.check(QUICK, ("nine eight seven six five four three two one zero","phone"))

    def test_an_unfinished_sentence_waits(self):
        self.check(LONG, ("I'd like to see a doctor because", None), ("My number is", "phone"), ("मुझे डॉक्टर से मिलना है और", None),
                   ("um", None))

    def test_recognizer_punctuated_fragment(self):
        self.check(LONG,("Which doctor should I see for my?",None),
                   ("kya aap meri?",None),("कौन सा डॉक्टर मेरी?",None))
        self.check(QUICK,("Can I type my number?", "phone"))

    def test_clock_times_are_not_numbers(self):
        self.assertEqual(digits("It's for tomorrow at 10:30"), "")
        self.check(NORMAL, ("It's for tomorrow at 10:30", None), ("Can you do 4 pm on Monday", None), ("कल सुबह 10 बजे ठीक रहेगा", None))

    def test_a_short_start_gets_a_moment(self):
        self.check(SHORT, ("No", None), ("Doctor Shah", None))

    def test_a_finished_question_is_quick_even_after_an_unfinished_ending(self):
        self.check(QUICK, ("Which doctor is that for?", None), ("Which doctor is that for?", "dob"),
                   ("आप किस डॉक्टर के लिए आए हैं?", None))

    def test_a_two_word_question_still_waits(self):
        self.check(LONG, ("And the?", None))

    def test_a_full_stop_after_an_unfinished_ending_still_waits(self):
        self.check(LONG, ("Which doctor is that for.", None), ("I'd like to see a doctor because.", None))

    def test_a_number_dictated_with_a_question_mark_keeps_the_long_pause(self):
        self.check(DIGITS, ("My number is 98765?", None), ("My number is 98765?", "phone"))


if __name__ == "__main__":
    unittest.main()
