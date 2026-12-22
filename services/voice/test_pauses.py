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

    def test_an_unfinished_sentence_waits(self):
        self.check(LONG, ("I'd like to see a doctor because", None), ("My number is", "phone"), ("मुझे डॉक्टर से मिलना है और", None),
                   ("um", None))

    def test_clock_times_are_not_numbers(self):
        self.assertEqual(digits("It's for tomorrow at 10:30"), "")
        self.check(NORMAL, ("It's for tomorrow at 10:30", None), ("Can you do 4 pm on Monday", None), ("कल सुबह 10 बजे ठीक रहेगा", None))

    def test_a_short_start_gets_a_moment(self):
        self.check(SHORT, ("No", None), ("Doctor Shah", None))


if __name__ == "__main__":
    unittest.main()
