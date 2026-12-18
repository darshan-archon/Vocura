import unittest

from hospital_desk import ASK_CODE, ASK_DOB, ASK_PHONE
import redact as redaction
from redact import redact
from returning import VERIFY


class RedactTests(unittest.TestCase):
    def test_answers_to_private_questions_are_hidden(self):
        self.assertEqual(redact("12 March 1985", ASK_DOB), "(date of birth)")
        self.assertEqual(redact("four five one two nine nine", ASK_CODE), "(code)")
        self.assertEqual(redact("2410001 then 451299", VERIFY), "(code)")
        self.assertEqual(redact("98450 12345", ASK_PHONE), "••••••2345")
        self.assertEqual(redact("nine eight four", ASK_PHONE), "(phone number)")
        self.assertEqual(redact("९८४५०१२३४५", "Can I have " + ASK_PHONE), "••••••2345")

    def test_numbers_and_dates_are_cleaned_by_shape(self):
        self.assertEqual(redact("call me on +91 98450-12345 please"), "call me on ••••••2345 please")
        self.assertEqual(redact("the code is 451299"), "the code is (code)")
        self.assertEqual(redact("I was born on 3rd of March 1990"), "I was (date)")
        self.assertEqual(redact("dob 12/03/1985"), "dob (date)")
        self.assertEqual(redact("March 12th, 1985 is my birthday"), "(date) is my birthday")
        self.assertEqual(redact("my number is nine eight four five zero one two three four five"),
                         "my number is (number)")

    def test_grouped_digits_and_adjacent_credentials(self):
        for clean in (redact, redaction.spoken_back):
            self.assertEqual(clean("98450, 12345"), "••••••2345")
            self.assertEqual(clean("०९८४५०१२३४५"), "••••••2345")
            self.assertEqual(clean("१२३, ४५६"), "(code)")
            self.assertEqual(clean("9123456789 123456"), "(number)")
            self.assertEqual(clean("2 4 1 0 0 0 7"), "2 4 1 0 0 0 7")

    def test_mixed_spoken_credentials_and_punctuation(self):
        for phrase in ("nine eight seven six five four?", "one two 3 four five 6",
                       "एक दो ३ चार पाँच छह।", "double one triple two three",
                       "12 three 45 six", "one two three four five six!"):
            self.assertEqual(redact("staff " + phrase + " please"), "staff (number) please")

    def test_what_staff_need_stays(self):
        self.assertEqual(redact("my patient number is 2410007"), "my patient number is 2410007")
        self.assertEqual(redact("book cardiology tomorrow at 10 am"), "book cardiology tomorrow at 10 am")
        self.assertEqual(redact("move it to 12 March"), "move it to 12 March")
        self.assertEqual(redact("मुझे कल डॉक्टर से मिलना है"), "मुझे कल डॉक्टर से मिलना है")
        self.assertEqual(redact("one or two days"), "one or two days")
        self.assertEqual(redact("  "), "")


if __name__ == "__main__":
    unittest.main()


class SpokenBackTests(unittest.TestCase):
    def test_a_phone_number_read_back_keeps_only_its_last_four_digits(self):
        self.assertEqual(redaction.spoken_back("I heard 984 512 3412. Is that right?"), "I heard ••••••3412. Is that right?")
        self.assertEqual(redaction.spoken_back("I heard 8 4 8 6 8, 0 5 7 6 1. Is that right?"), "I heard ••••••5761. Is that right?")
        self.assertEqual(redaction.spoken_back("मैंने 9 1 4 1 8, 7 5 9 2 7 सुना।"), "मैंने ••••••5927 सुना।")

    def test_times_patient_numbers_and_references_stay(self):
        for line in ("Your appointment is moved to Friday December 18 at 10:30 AM India time.",
                     "The patient number is 2 4 1 0 3 9 4.", "Your reference is APT-956."):
            self.assertEqual(redaction.spoken_back(line), line)
