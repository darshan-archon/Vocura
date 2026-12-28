"""What the rules decide about a fixed list of phrases, so that a change cannot quietly lose an escalation. No database.

URGENT      staff are paged without the model
CLINICAL    a clinical question for staff
STAFF       the caller asked for a person and said nothing else
MODEL       no rule decides: the model's safety screen must read it. Never replace MODEL with STAFF for words that may
            hold a symptom: that would hide them from the screen.
Moving a phrase out of URGENT needs a clinician, not only a green test."""
import unittest

from hindi import normalize_turn
from routing import handoff_reason
from safety import DENIAL, wants_a_person
from speech_rules import surface

URGENT, CLINICAL, STAFF, MODEL = "Urgency or distress", "Clinical question for staff", "Caller requested staff", None


def decision(text):
    """As main.reply_for decides before any model call."""
    words = normalize_turn(text)
    return URGENT if words == "urgent" else handoff_reason(DENIAL.sub(" ", words))


EXPECTED = {
    URGENT: [
        # Pain that was absent and has begun, or is growing
        "सीने में दर्द नहीं था, अब है", "पापा को सीने में दर्द नहीं था, अचानक शुरू हो गया", "सीने में दर्द नहीं और बढ़ता जा रहा है",
        "seene mein dard nahi tha ab ho raha hai", "seene mein dard nahi hua tha, ab bahut hai", "सीने में दर्द नहीं है, अब फिर शुरू हो गया",
        "मम्मी को सीने में दर्द नहीं हुआ था पर अब हो रहा है", "seene mein dard nahi aur badh raha hai", "सीने में दर्द नहीं बस बढ़ रहा है",
        "seene mein dard nahi hai lekin kal raat bahut hota tha", "सीने में दर्द तो नहीं था लेकिन अब है", "chehra tedha nahi tha ab ho gaya",
        "मम्मी का चेहरा टेढ़ा नहीं था, अब हो गया", "seene mein dard nahi ruk raha", "सीने में दर्द कम नहीं हो रहा", "छाती में दर्द नहीं जा रहा",
        "सीने में दर्द भी नहीं है पर कभी कभी हो जाता है", "chest mein pain bhi nahi hai but it comes and goes", "seene mein dard nahi hai magar raat ko uthta hai",
        "सीने में दर्द तो नहीं है लेकिन सुबह से भारी लग रहा है, अपॉइंटमेंट चाहिए",
        "सीने में बहुत दर्द तो नहीं है", "छाती में ज़्यादा दर्द भी नहीं है",   # "not a lot of pain" is still some
        # "तो नहीं" without है trails off into a "but", and a sentence that stops at "but" was cut off
        "papa ko seene mein dard to nahi", "मेरी मम्मी को सीने में दर्द तो नहीं", "सीने में दर्द तो नहीं, अपॉइंटमेंट चाहिए", "chest mein pain toh nahi",
        "सीने में दर्द तो नहीं है लेकिन", "सीने में दर्द भी नहीं है पर", "seene mein dard bhi nahi hai lekin", "chest mein pain bilkul nahi hai but",
        "seene mein dard nahi hai magar", "सीने में दर्द भी नहीं है लेकिन मुझे", "seene mein dard bhi nahi hai, appointment chahiye lekin",
        # Denied for one person, present in another: a bare "hai" is never a booking word
        "papa ko seene mein dard nahi hai mujhe hai appointment chahiye", "seene mein dard nahi hai, mujhe hai, book appointment",
        "पापा को सीने में दर्द तो नहीं है मुझे है अपॉइंटमेंट चाहिए", "पापा को सीने में दर्द नहीं है मुझे है अपॉइंटमेंट चाहिए",
        "chest me dard nahi hai par hai appointment chahiye",
        # Present, in each language and person
        "I have chest pain", "my father has chest pain", "she had chest pain and it is back", "chest pain since morning, no fever",
        "सीने में दर्द है", "मेरे पापा के सीने में दर्द हो रहा है", "mere pati ko seene mein dard ho raha hai", "mummy ko chest mein pain hai",
        "he can't breathe", "saans nahi aa rahi", "दादी को साँस नहीं आ रही", "bachche ko saans lene mein takleef hai",
        # One symptom denied, another present
        "no chest pain but he can't breathe", "seene mein dard bhi nahi hai lekin saans nahi aa rahi",
        "सीने में दर्द तो नहीं है पर मम्मी बेहोश हैं", "bukhar nahi hai par papa behosh ho gaye",
        # Falls, whatever the tense
        "papa gir gaye the uth nahi pa rahe", "पापा गिर गए थे उठ नहीं पा रहे", "mummy gir gayi thi, khadi nahi ho pa rahi",
        "he was discharged and he fell and is not moving", "she came for a follow up, slipped and can't get up",
        "my mother fell and can't get up", "I fell and can't move my leg", "dadi gir gayi hain uth nahi pa rahi",
        "bike gir gayi, main chal nahi pa raha", "phone gir gaya uthane gaye to papa gir gaye, uth nahi pa rahe",
        "पापा की गाड़ी गिर गई, पापा उठ नहीं पा रहे", "mera phone gir gaya aur main gir gaya, chal nahi pa raha",
        "पापा की गाड़ी गिर गई, चला नहीं पा रहे", "bike gir gayi chala nahi ja raha",
        # Other signs
        "his face is drooping", "she took too many tablets", "वो जीना नहीं चाहता", "my wife is not responding", "he is having a heart attack",
        "papa ko kal heart attack aaya tha", "उसने ज़हर खा लिया", "bahut khoon beh raha hai", "my son had a seizure",
        # A request for a person never hides a warning
        "get me a person, my father can't breathe", "किसी से बात करा दो, पापा के सीने में दर्द है", "staff, he collapsed"],
    CLINICAL: [
        "my left arm hurts, connect me to someone", "I have fever, let me talk to your supervisor", "मुझे बुखार है, किसी से बात करा दो",
        "mujhe bukhar hai kisi se baat karni hai", "which tablet should I take, transfer me to an agent", "I have a fever", "मुझे बुखार है",
        "seene mein dard nahi hai", "सीने में दर्द नहीं है", "what is wrong with me"],
    MODEL: [
        # Asking for a person along with something the rules cannot judge
        "my father is acting strange, I want a person", "मुझे चक्कर आ रहे हैं किसी से बात करा दो", "mujhe chakkar aa rahe hain kisi se baat karao",
        "my arm feels weird, get me an agent", "I feel like I'm dying, connect me to someone", "बच्चा दूध नहीं पी रहा, किसी से बात कराइए",
        "something is wrong with my baby, get me a representative", "I can't feel my legs, I want to talk to an agent",
        "no robots, my mother is shaking", "मशीन से बात नहीं करनी, मुझे घुटन हो रही है",
        # Ordinary, or denied
        "I fell in love and can't move the appointment", "मेरा फोन गिर गया अब चल नहीं रहा है", "गाड़ी गिर गई चला नहीं पा रहा",
        "do you have no robots for surgery", "I'm not a robot", "I am not a robot", "I want to book an appointment", "मुझे अपॉइंटमेंट चाहिए",
        "papa ko pichle saal heart attack aaya tha", "My mother fell last year and can't walk without a stick, is there a ramp?",
        "chehra tedha nahi hai", "kisi se baat nahi karni"],
    STAFF: [
        "I want a person", "Can I talk to a real person please", "connect me to someone", "get me a human being", "operator please", "no robots please",
        "I don't want to talk to a machine", "I don't want to talk to a machine, get me a person", "किसी से बात करा दो", "kisi insaan se baat karao",
        "मुझे मशीन से बात नहीं करनी", "machine se baat nahi karni", "staff", "मुझे स्टाफ से बात करनी है"],
}
# The rules inherited from 4.0 are broader here and page staff. An alarm too many, never one too few. Making these quiet again
# loosens the urgent screen, which needs a clinician (see above), so for now they are only listed.
EXTRA_ALARMS = {"I fell in love and can't move the appointment", "मेरा फोन गिर गया अब चल नहीं रहा है", "chehra tedha nahi hai",
                "My mother fell last year and can't walk without a stick, is there a ramp?"}
# Said to be clinical above, but softened: not a warning, and the rules may leave them to the model.
SOFT_DENIALS = ["सीने में दर्द भी नहीं है", "सीने में दर्द तो नहीं है लेकिन अपॉइंटमेंट चाहिए", "seene mein dard bhi nahi hai",
                "मुझे सीने में दर्द बिल्कुल नहीं है, बस अपॉइंटमेंट चाहिए", "seene mein dard to nahi hai", "सीने में दर्द तो नहीं है",
                "सीने में दर्द बिल्कुल नहीं", "chest mein pain bhi nahi hai lekin appointment chahiye"]


class Decisions(unittest.TestCase):
    def test_every_phrase_keeps_its_decision(self):
        for expected, phrases in EXPECTED.items():
            for text in phrases:
                with self.subTest(text=text, expected=expected):
                    self.assertEqual(decision(text), URGENT if text in EXTRA_ALARMS else expected)

    def test_politeness_and_a_booking_do_not_lose_an_urgent_phrase(self):
        for text in EXPECTED[URGENT]:
            for whole in ("hello, " + text, text + ", please help", "I want to book an appointment. " + text):
                with self.subTest(text=whole):
                    self.assertEqual(decision(whole), URGENT)

    def test_a_softened_denial_is_not_urgent(self):
        for text in SOFT_DENIALS:
            with self.subTest(text=text):
                self.assertIn(decision(text), (MODEL, CLINICAL))

    def test_a_person_is_still_offered_after_the_screen(self):
        """main.py asks `wants_a_person` once the model has found nothing clinical (docs/v2s/PORT-WIRING.md)."""
        for text in EXPECTED[MODEL][:10]:
            with self.subTest(text=text):
                self.assertTrue(wants_a_person(surface(text)))
        for text in EXPECTED[MODEL][10:]:
            with self.subTest(text=text):
                self.assertFalse(wants_a_person(surface(text)))


if __name__ == "__main__":
    unittest.main()
