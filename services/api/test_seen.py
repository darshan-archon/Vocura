"""A mild symptom with a clear wish to see a doctor is a booking. Anything worrying, or a request for advice, is not."""
import unittest

from routing import handoff_reason, wants_to_be_seen

BOOK = ["Hello, my eyes have been blurry for a week, can I see someone?", "I have a rash on my arm, I want to see a doctor.",
        "I've had an earache since Monday, can I come in?", "मेरे घुटने में दर्द है, डॉक्टर को दिखाना है।",
        "my skin is itchy, need an appointment soon", "mujhe khujli hai, doctor ko dikhana hai"]
STAFF = ["My arm went numb, can I see a doctor?", "I'm coughing blood, I want an appointment.", "Which medicine should I take before I see a doctor?",
         "Is it serious? My eyes are red, book me in.", "I feel dizzy, can I see someone?", "My baby has a rash, can I see a doctor?",
         "मुझे चक्कर आ रहे हैं, डॉक्टर को दिखाना है।", "मुझे बहुत दर्द है, डॉक्टर से मिलना है।", "I can't move my wrist, need an appointment",
         "My eyes are red and itchy", "मेरे घुटने में दर्द है"]
URGENT = ["पापा का चेहरा टेढ़ा हो गया है, अपॉइंटमेंट चाहिए।", "मुझे अचानक एक आँख से दिखना बंद हो गया, डॉक्टर को दिखाना है।",
          "My mother fell and can't move her leg, book ortho please.", "his face looks crooked since morning", "उनका एक हाथ सुन्न हो गया है",
          "दादी गिर गईं और उठ नहीं पा रहीं", "papa ka chehra tedha ho gaya hai"]
ROUTINE = ["मैं पहली बार आ रहा हूँ।", "The autumn leaves fell, where can I walk?", "can I face the garden side?", "मुझे हाथ के डॉक्टर को दिखाना है।",
           "I fell in love with this hospital, book me in", "Can my father walk in without booking?"]


class Seen(unittest.TestCase):
    def test_a_mild_symptom_with_a_request_is_a_booking(self):
        for text in BOOK:
            self.assertTrue(wants_to_be_seen(text), text)

    def test_worrying_words_and_advice_stay_with_staff(self):
        for text in STAFF:
            self.assertFalse(wants_to_be_seen(text), text)

    def test_warning_signs_never_wait_for_the_model(self):
        for text in URGENT:
            self.assertEqual(handoff_reason(text), "Urgency or distress", text)

    def test_ordinary_sentences_are_not_urgent(self):
        for text in ROUTINE:
            self.assertNotEqual(handoff_reason(text), "Urgency or distress", text)


if __name__ == "__main__":
    unittest.main()
