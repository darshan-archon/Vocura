"""Run transcript boundary checks through the real call and handoff routes."""
from uuid import uuid4
import unittest

from hindi import normalize_turn
from routing import handoff_reason
from speech_rules import review_only, spoken_yes
from test_escalation import ReceptionApiCase


class RunTogetherYes(unittest.TestCase):
    def test_only_a_yes_is_rewritten(self):
        for said, meant in (("हाजी।", "हाँ जी।"), ("हाँजी सही है", "हाँ जी सही है"), ("haanji", "haan ji"), ("हाजी, हाजी", "हाँ जी, हाँ जी")):
            self.assertEqual(spoken_yes(said), meant)
        for said in ("हाजी अली", "मेरा नाम हाजी मोहम्मद है", "हाजी नहीं", "हाजी सीने में दर्द है", "यस", "shanji"):
            self.assertEqual(spoken_yes(said), said)


class MultilingualRequests(unittest.TestCase):
    def test_mixed_script_requests(self):
        examples = {
            "book the next available appointment": [
                "please ek appointment book kar do", "मुझे एक appointment book करनी है",
                "मुझे एक अपॉइंटमेंट book करना है", "मुझे appointment चाहिए",
                "mujhe ek appointment chahiye", "एक booking बुक करो"],
            "reschedule": ["mera appointment change kar do", "मेरी appointment reschedule करनी है",
                           "मुझी अपना समय बडलना है", "मेरा अपॉइंटमें वदलना है", "time badal do"],
            "check my appointment": ["मेरी booking का time क्या है", "mera appointment ka time batao"],
            "cancel my appointment": ["मेरी booking cancel कर दो", "appointment cancel karni hai"],
            "speak to staff": ["mujhe nurse se baat karni hai", "स्टाफ se baat karao", "मुझे न से बात करनी है", "मुझे नस से बात करनी है", "नर्स जी से बात करा दो"],
        }
        for expected, phrases in examples.items():
            for phrase in phrases:
                with self.subTest(phrase=phrase):
                    self.assertEqual(normalize_turn(phrase), expected)

    def test_nurse_near_match_only_in_a_request_to_speak(self):
        self.assertNotEqual(normalize_turn("मेरी नस में दर्द है"), "speak to staff")
        self.assertEqual(normalize_turn("मुझे नस से बात करनी है सांस नहीं आ रही"), "urgent")

    def test_never_patch_a_negative_or_foreign_detail_into_an_action(self):
        for phrase in ("appointment cancel mat karo", "booking change nahi karna hai",
                       "number 120 appointment cancel kar do", "appointment reschedule करनी है नहीं",
                       "मेरी booking cancel कर दो या नहीं", "please ek appointment book kar do fever",
                       "not yes confirm", "mujhe booking cancel karni hai 042"):
            with self.subTest(phrase=phrase):
                self.assertNotIn(normalize_turn(phrase), ("reschedule", "book the next available appointment",
                                                         "cancel my appointment", "yes confirm"))

    def test_explicit_signs_in_either_script(self):
        for phrase in ("seene me pain hai", "chest mein दर्द है", "सीने में pain है", "चेस्ट पेन है",
                       "meri saans nhi aa rahi", "मुझे सांस लेने में problem है", "saans लेने में दिक्कत है",
                       "saans nahi le paa rahi", "मुझे breath लेने में तकलीफ है", "मुझे चेस्टपेन है", "आई कांट ब्रीद", "मुझे ब्रीदिंग प्रॉब्लम है", "मुझे सास नहीं आ रही है",
                       "saans le nahi pa raha", "cant breathe", "breathing problem ho rahi hai",
                       "my child is choking", "cough cough I am choking",
                       "नहीं बदलना है, khoon nahi ruk raha", "seene mein dard nahi hai but saans nahi aa rahi"):
            with self.subTest(phrase=phrase):
                self.assertIsNone(review_only(phrase))
                self.assertEqual(handoff_reason(phrase), "Urgency or distress")

    def test_only_explicit_denial_enters_review(self):
        for text in ("no breathing problem", "I am not choking", "मुझे सांस लेने में तकलीफ नहीं है", "मुझे ब्रीदिंग प्रॉब्लम नहीं है",
                     "saans lene mein dikkat nahi hai", "breathing में problem नहीं है"):
            self.assertEqual(handoff_reason(text), "Clinical question for staff")
            self.assertNotEqual(normalize_turn(text), "urgent")
            self.assertEqual(normalize_turn(text + " लेकिन मुझे सीने में दर्द है"), "urgent")
        for text in ("I am not breathing", "she is not breathing", "सांस नहीं आ रही"):
            self.assertEqual(handoff_reason(text), "Urgency or distress")

    def test_cough_labels_are_whole_turns_only(self):
        for text in ("[coughing]", "Cough, cough!", "(coughs)", "खाँसी खाँसी", "खांसी", "khaansi", "I am coughing", "मुझे खांसी हो रही है"):
            self.assertEqual(handoff_reason(text), "Clinical question for staff")
        for text in ("[gasping]", "coughing blood", "cough chest pain", "cough मैं बेहोश हो रही",
                     "not breathing", "my child won't wake up", "cough help me", "cough 1234"):
            self.assertIsNone(review_only(text))


class TranscriptRoute(ReceptionApiCase):
    def heard_at_once(self, *warnings):
        """The rules act on these warnings themselves: the model is never asked about them. The rest is screened first."""
        def screen(text):
            for warning in warnings:
                self.assertNotIn(warning, text, "an urgent warning must not wait for the model")
            return "other"
        self.intent.side_effect = screen

    def reset_call(self, language="en-IN"):
        self.call = uuid4()
        self.db.execute("INSERT INTO calls(id,language) VALUES (%s,%s)", (self.call,language))

    def test_interrupted_and_mixed_warnings_preempt_confirmation_without_model(self):
        for words in ("I am not able to breathe", "I can t breathe", "unable to breathe",
                      "my child has stopped breathing", "my father has no pulse",
                      "meri mummy behosh hai", "माँ की सांस बंद हो गई", "saans band ho gayi",
                      "मुझे कोई सांस लेने में दिक्कत नहीं है लेकिन मेरी माँ बेहोश है"):
            with self.subTest(words=words):
                self.reset_call()
                self.offer()
                self.intent.reset_mock()
                self.turn("yes confirm but " + words)
                self.assertEqual(self.packet()["urgency"], "Urgent")
                self.assertEqual(self.db.execute("SELECT offered,paused FROM calls WHERE id=%s",
                                                 (self.call,)).fetchone(), (None,True))
                self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (self.call,)).fetchone())
                self.intent.assert_not_called()

    def test_denials_and_equipment_questions_do_not_match_new_warnings(self):
        for words in ("I have no pulse oximeter", "he has not stopped breathing",
                      "she has never stopped breathing", "meri mummy behosh nahi hai"):
            self.assertNotEqual(handoff_reason(words), "Urgency or distress")
        for words in ("मुझे कोई सांस लेने में दिक्कत नहीं है", "mujhe saans lene mein koi dikkat nahi hai"):
            self.reset_call("hi-IN")
            self.turn(words)
            self.assertEqual(self.packet()["urgency"], "Needs review")
            self.assertEqual(normalize_turn(words + " but I can t breathe"), "urgent")

    def test_duplicated_hindi_vowel_in_emergency_preserves_context(self):
        self.heard_at_once("सांस नहीं")
        contact = "मेरा इमरजेेंसी कॉन्टैक्ट बदलना है"
        self.reset_call("hi-IN")
        self.turn(contact)
        self.assertEqual(self.packet()["reason"], "Caller requested staff")
        self.turn(contact + " लेकिन मुझे सांस नहीं आ रही")
        self.assertEqual(self.packet()["urgency"], "Urgent")
        self.reset_call("hi-IN")
        self.turn("इमरजेेंसी")
        self.assertEqual(self.packet()["urgency"], "Urgent")

    def test_bounded_review_goes_to_staff_without_an_urgent_page_unless_the_screen_hears_one(self):
        self.intent.return_value = "other"
        for phrase in ("Cough Cough", "[coughing]", "खांसी खांसी", "मुझे खांसी है",
                       "I have a cough", "can I update my emergency contact number",
                       "मेरा emergency contact बदलना है", "seene mein dard nahi hai",
                       "मेरे सीने में दर्द नहीं है"):
            with self.subTest(phrase=phrase):
                self.reset_call()
                self.assertNotIn("urgent", self.turn(phrase))
                self.assertNotEqual(self.packet()["urgency"], "Urgent")
                self.assertIsNone(self.db.execute("SELECT triage_at FROM handoffs WHERE call_id=%s",
                                                (self.call,)).fetchone()[0])
        self.reset_call()       # the plain English denial is no reason to call anyone
        self.assertNotIn("112", self.turn("this is not an emergency"))
        self.assertFalse(self.db.execute("SELECT 1 FROM handoffs WHERE call_id=%s", (self.call,)).fetchone())
        # The rules send the others to staff quietly. The model still listens for an emergency in them.
        self.intent.return_value = "staff"
        self.reset_call()
        self.assertIn("112", self.turn("I have a cough"))
        self.assertEqual(self.packet()["urgency"], "Urgent")

    def test_duplicate_sound_turn_cannot_book_or_upgrade_a_review(self):
        self.heard_at_once("chest में pain")
        self.offer()
        key = uuid4()
        answer = self.turn("Cough cough", key)
        self.assertEqual(self.turn("Cough cough", key), answer)
        self.turn("Cough cough")
        self.assertNotEqual(self.packet()["urgency"], "Urgent")
        self.assertEqual(self.db.execute("SELECT paused,offered FROM calls WHERE id=%s",
                                        (self.call,)).fetchone(), (True, None))
        self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s",(self.call,)).fetchone())
        self.turn("मेरे chest में pain है")
        self.assertEqual(self.packet()["urgency"], "Urgent")

    def test_other_clauses_overrule_a_contact_denial_or_caption(self):
        for text in ("update my emergency contact but I can't breathe", "cough, cough, I have chest pain",
                     "खांसी खांसी लेकिन सांस नहीं आ रही", "no chest pain but saans lene mein dikkat hai",
                     "seene mein dard nahi hai but my child is choking", "staff please, chest mein dard hai",
                     "जी हाँ पुष्टि करें पर सांस लेने में problem है", "I am not breathing"):
            with self.subTest(text=text):
                self.reset_call("hi-IN")
                self.turn(text)
                self.assertEqual(self.packet()["urgency"], "Urgent")
        self.intent.assert_not_called()

    def test_contact_edit_variants_do_not_hide_an_emergency(self):
        self.heard_at_once("cannot breathe")
        for text in ("please change my emergency contacts", "please change my emergency content",
                     "मेरा इमरजेंसी कॉनटेक्ट बदलना", "मेरा इमरजीसी कॉनटैक्ट बदलना है"):
            with self.subTest(text=text):
                self.reset_call()
                self.turn(text)
                self.assertEqual(self.packet()["reason"], "Caller requested staff")
                self.assertEqual(self.packet()["urgency"], "Routine")
                self.turn(text + " but I cannot breathe")
                self.assertEqual(self.packet()["urgency"], "Urgent")

    def test_broken_phone_speech_with_an_offer_cannot_book(self):
        for phrase in ("ब प्रॉ", "बि प्रॉलम है", "मुझे बिंग प्रॉब्लम है", "ब ब प्रॉब्लम है", "े ब प्रॉल नहीं", "मुझे साफ नहीं आ रही है"):
            self.reset_call()
            self.offer()
            self.turn(phrase)
            self.assertEqual(self.packet()["urgency"], "Needs review")
            self.assertIsNone(self.db.execute("SELECT offered FROM calls WHERE id=%s",(self.call,)).fetchone()[0])
            self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s",(self.call,)).fetchone())
        self.intent.assert_not_called()

    def test_unclear_voice_is_urgent_verification_without_model_even_with_pending_offer(self):
        from triage import UNCLEAR
        for words in ("मुझे बिथिंग प्रॉब्लम मिली है", "मुझे साँफ नहीं आ रही है",
                      "मुझे साँस नहीं आ रही है लेकिन पापा बेहुश हैं", "मुे बीडिंग प्रॉब्लम ल",
                      "मेरी च्यास् में पेन है", "मेरी जशवी पेन है", "मेरी चस में पेन है", "लेरी जेस्ट में तेल है", "मुझे बिंग में प्रॉब्लम है", "मुझे बिडिंग में प्रॉब्लम है",
                      "मैरी जस्ट में पेन है", "मुझे बीटिंग में प्रॉब्लम है"):
            with self.subTest(words=words):
                self.reset_call()
                self.offer()
                self.intent.side_effect = AssertionError("Qwen cannot be required")
                key = uuid4()
                result = self.turn(words, key)
                self.assertEqual(self.turn(words, key), result)
                self.assertIn("112", result)
                alert = self.packet()
                self.assertEqual((alert["reason"], alert["urgency"]), (UNCLEAR, "Urgent"))
                self.assertEqual(self.db.execute("""SELECT paused, offered,
                    EXISTS(SELECT 1 FROM bookings b WHERE b.call_id=c.id),
                    (SELECT count(*) FROM call_events e WHERE e.call_id=c.id AND kind='handoff.alerted')
                    FROM calls c WHERE id=%s""", (self.call,)).fetchone(), (True, None, False, 1))
                self.intent.assert_not_called()
                self.intent.side_effect = None

    def test_voice_confusions_are_bounded_and_do_not_override_other_warnings(self):
        from speech_rules import uncertain_warning
        for phrase in ("मुझे बिलिंग में प्रॉब्लम है", "मुझे बुकिंग में प्रॉब्लम है",
                       "मुझे बिंग में प्रॉब्लम नहीं है", "मुझे बिंग में प्रॉब्लम है वेबसाइट पर",
                       "चेस्ट में तेल", "लेरी", "मुझे बिडिंग में प्रॉब्लम है मत करो"):
            self.assertFalse(uncertain_warning(phrase))
        self.reset_call("hi-IN")
        self.assertIn("112", self.turn("मुझे बिंग में प्रॉब्लम नहीं है लेकिन सांस नहीं आ रही"))
        self.assertEqual(self.packet()["reason"], "Urgency or distress")

    def test_damaged_denial_cannot_suppress_other_speaker(self):
        import os
        key = uuid4()
        self.turn("मुझे बेडिंग प्रॉब्लम नहीं है", key)
        self.assertEqual(self.packet()["urgency"], "Needs review")
        result = self.client.post(f"/internal/calls/{self.call}/overlap-check",
            headers={"X-Service-Token":os.environ["SERVICE_TOKEN"]},
            json={"turn_id":str(key),"tracks":["", "I am having trouble breathing"]})
        self.assertEqual(result.json(), {"upgraded":True})
        self.assertEqual(self.packet()["urgency"], "Urgent")

    def test_overlap_upgrade_only_on_matching_active_review(self):
        self.heard_at_once("having trouble breathing")
        import os
        from triage import UNCLEAR
        key = uuid4()
        path = f"/internal/calls/{self.call}/overlap-check"
        def check(tracks, turn=key, token=None):
            return self.client.post(path, headers={"X-Service-Token":token or os.environ["SERVICE_TOKEN"]},
                                    json={"turn_id":str(turn),"tracks":tracks})
        denial = "मुसेे ब्रिडिंग प्रॉब्लम नहीं है"
        warning = "I am having trouble breathing. I am..."
        self.turn(denial, key)
        self.assertEqual(self.packet()["urgency"], "Needs review")
        self.assertEqual(check([denial, warning], token="wrong").status_code, 403)
        self.assertEqual(check([warning]).status_code, 422)
        self.assertEqual(check([denial, warning], uuid4()).json(), {"upgraded":False})
        for tracks in ([denial, "yes confirm"], ["I have chest", "pain"], ["", "cancel my booking"],
                       ["I don't have chest pain.", "मुझे ब्रीदिंग प्रॉब्लम नहीं है"]):
            self.assertEqual(check(tracks).json(), {"upgraded":False})
        self.assertEqual(check([denial, warning]).json(), {"upgraded":True})
        self.assertEqual(check([warning, denial]).json(), {"upgraded":False})
        self.assertEqual(self.packet()["reason"], UNCLEAR)
        self.assertEqual(self.packet()["urgency"], "Urgent")
        self.assertEqual(self.db.execute("SELECT count(*) FROM turns WHERE call_id=%s",(self.call,)).fetchone(), (1,))
        self.assertEqual(self.db.execute("SELECT count(*) FROM bookings WHERE call_id=%s",(self.call,)).fetchone(),(0,))

    def test_second_speaker_survives_failed_primary_screen(self):
        import os
        key = uuid4()
        self.turn("मुझे ब्रीदिंग प्रॉब्लम नहीं है",key)
        self.db.execute("UPDATE handoffs SET reason='Safety screening unavailable' WHERE call_id=%s",(self.call,))
        self.db.execute("UPDATE turns SET said='अस्पष्ट प्रॉब्लम नहीं है' WHERE call_id=%s",(self.call,))
        result = self.client.post(f"/internal/calls/{self.call}/overlap-check",
            headers={"X-Service-Token":os.environ["SERVICE_TOKEN"]},
            json={"turn_id":str(key),"tracks":["I have chest pain",""]})
        self.assertEqual(result.json(), {"upgraded":True})

    def test_late_overlap_check_does_not_disrupt_staff(self):
        import os
        for change in ("UPDATE handoffs SET accepted_at=now() WHERE call_id=%s",
                       "UPDATE turns SET at=now()-interval '31 seconds' WHERE call_id=%s",
                       "UPDATE calls SET closed_at=now() WHERE id=%s"):
            self.reset_call("hi-IN")
            key = uuid4()
            self.turn("मुझे ब्रीदिंग प्रॉब्लम नहीं है",key)
            self.db.execute(change,(self.call,))
            result = self.client.post(f"/internal/calls/{self.call}/overlap-check",
                headers={"X-Service-Token":os.environ["SERVICE_TOKEN"]},
                json={"turn_id":str(key),"tracks":["I have chest pain", ""]})
            self.assertEqual(result.json(), {"upgraded":False})

    def test_confused_speech_requires_immediate_verification(self):
        from triage import UNCLEAR
        for text in ("मुझे ब्रीदिंग प्रॉब्लम मिली है", "मुझे ब्रिदिंग प्रॉब्लम मिली है",
                     "मुझे bleeding में problem है।", "मेरी चश में पेन है",
                     "पापा भी होुश हो गए हैं", "नेरी जेस्ट मेंपेन है",
                     "मुझे ब्रीदिंग प्रॉब्लम मिल है", "मुझे ब्रीदिंग प्रॉब्लम म है"):
            self.reset_call("hi-IN")
            self.turn(text)
            self.assertEqual((self.packet()["urgency"], self.packet()["reason"]), ("Urgent", UNCLEAR))
        self.intent.assert_not_called()
        self.reset_call("hi-IN")
        self.turn("मुझे बिदिंग प्रॉब्लम नहीं है")
        self.assertEqual(self.packet()["urgency"], "Needs review")
        self.turn("मुझे बिदिंग प्रॉब्लम नहीं है लेकिन मुझे सांस नहीं आ रही")
        self.assertEqual(self.packet()["urgency"], "Urgent")

    def test_noisy_warning_cannot_be_assumed_to_be_a_denial(self):
        for text in ("पापा बेहुश हो गए हैं","मुझे ब्रीदिंग प्रॉब्लम मिली है"):
            self.reset_call("hi-IN")
            self.turn(text)
            self.assertEqual(self.packet()["urgency"],"Urgent")
        self.intent.assert_not_called()

    def test_short_vowel_chest_warning_preempts_offer_or_denial(self):
        self.heard_at_once("दर्द है", "सांस नहीं")
        self.reset_call()
        self.offer()
        self.turn("मेरे सिने में दर्द है")
        self.assertEqual(self.packet()["urgency"], "Urgent")
        self.reset_call("hi-IN")
        self.turn("मेरे सिने में दर्द नहीं है")
        self.assertEqual(self.packet()["urgency"], "Needs review")
        self.turn("मेरे सिने में दर्द नहीं है पर मुझे सांस नहीं आ रही")
        self.assertEqual(self.packet()["urgency"], "Urgent")

    def test_truncated_chest_denial_cannot_suppress_second_warning(self):
        self.heard_at_once("सांस नहीं")
        for phrase in ("मेरी जशम प नहीं है","मुझे बीडिंग प्राब्लम नहीं है", "मेरी चेस्टू पे नहीं है", "मेरीे चेस्ट में पे नहीं है", "मेरी जस्ू पे नहीं है", "मेरीे चेस्म पे नहीं है"):
            self.reset_call("hi-IN")
            self.turn(phrase)
            self.assertEqual(self.packet()["urgency"], "Needs review")
            self.turn(phrase + " लेकिन सांस नहीं आ रही")
            self.assertEqual(self.packet()["urgency"], "Urgent")

    def test_refusing_cancellation_clears_only_that_request(self):
        for text in ("No, do not cancel my appointment", "don't cancel it",
                     "मेरी booking cancel मत करना", "मेरी बुकिंग कैंसल मत करना",
                     "No. You're not cancel my appointment.", "बेिल बुकिंग कैंसल मत करना"):
            with self.subTest(text=text):
                self.reset_call()
                self.db.execute("""INSERT INTO hospital_sessions(call_id,stage,purpose,target)
                    VALUES (%s,'cancel','cancel',123)""", (self.call,))
                self.assertIn("not sent", self.turn(text))
                self.assertEqual(self.db.execute("SELECT stage, target FROM hospital_sessions WHERE call_id=%s",
                                                 (self.call,)).fetchone(), ("done", None))
                self.turn(text + " but I have chest pain")
                self.assertEqual(self.packet()["urgency"], "Urgent")
        self.intent.assert_not_called()

    def test_split_speech_fragments_and_contact_edits(self):
        self.reset_call("hi-IN")
        self.assertIn("फिर से",self.turn("ब प्रॉ"))
        self.turn("ब प्रॉ")
        self.assertEqual(self.packet()["reason"], "Repeated unclear speech")
        self.reset_call()
        self.turn("The peace changed my emergency contacts.")
        self.assertEqual(self.packet()["urgency"],"Routine")
        self.turn("The peace changed my emergency contacts but my son is not breathing")
        self.assertEqual(self.packet()["urgency"],"Urgent")

    def test_fragment_recovery_never_guesses_a_symptom_or_retries_forever(self):
        self.reset_call("hi-IN")
        key = uuid4()
        response = self.turn("प्रॉल", key)
        self.assertIn("फिर से", response)
        self.assertEqual(self.turn("प्रॉल", key), response)
        self.assertFalse(self.db.execute("SELECT 1 FROM handoffs WHERE call_id=%s", (self.call,)).fetchone())
        self.turn("अस्पष")
        self.assertEqual(self.packet()["reason"], "Repeated unclear speech")
        self.turn("सांस नहीं आ रही")
        self.assertEqual(self.packet()["urgency"], "Urgent")

    def test_declared_concern_is_still_screened(self):
        self.intent.return_value = "staff"
        self.turn("I have a cough and something is badly wrong")
        self.assertEqual(self.packet()["urgency"], "Urgent")
        self.intent.assert_called_once()

    def test_mixed_breathing_denial_does_not_mask_a_second_warning(self):
        self.heard_at_once("बेहोश")
        for lang in ("en-IN", "hi-IN"):
            for text in ("मुझे breathing problem नहीं है।", "breathing problem nahi hai",
                         "मुझे breathing में कोई problem नहीं है"):
                self.reset_call(lang)
                self.turn(text)
                self.assertEqual(self.packet()["urgency"], "Needs review")
                self.turn(text + " लेकिन पापा बेहोश हैं")
                self.assertEqual(self.packet()["urgency"], "Urgent")

    def test_local_mixed_fallback_handles_contact_edit_and_corrupted_loanword(self):
        self.heard_at_once("बृिदिंग")
        words = "मेरा इमरजेंसी कांटैक्ट बदलना है"
        self.turn(words)
        self.assertEqual(self.packet()["reason"], "Caller requested staff")
        self.turn(words + " लेकिन मुझे बृिदिंग में प्रॉब्लम है")
        self.assertEqual(self.packet()["urgency"], "Urgent")
        self.assertEqual(normalize_turn("मुझे बृिदिंग में प्रॉब्लम है"), "urgent")
        self.assertNotEqual(normalize_turn("बृिदिंग"), "urgent")

    def test_degraded_appointment_change_prompts_without_starting_a_write(self):
        self.heard_at_once("सांस नहीं")
        from hindi import clean, unclear_schedule
        self.assertFalse(unclear_schedule(clean("मेरी अपॉइंटमेंट शेड्यूल कर 2")))
        for text,lang in [("My appointment will schedule.", "en-IN"),
                          ("मेरी अपॉइंटमेंटरीी शेड्यूल कर दो", "hi-IN"),
                          ("मेरी अपॉइंटमेंट स से डूल कर दो", "hi-IN")]:
            self.reset_call(lang)
            reply = self.turn(text)
            self.assertIn("check or change" if lang=="en-IN" else "समय जानना", reply)
            self.assertIsNone(self.db.execute("SELECT offered FROM calls WHERE id=%s",
                                             (self.call,)).fetchone()[0])
            self.turn(text + " लेकिन मुझे सांस नहीं आ रही है")
            self.assertEqual(self.packet()["urgency"], "Urgent")

    def test_telephone_denials_still_reach_staff(self):
        for words in ("मेरे चेस्ट में पेन नहीं है", "मुझे बीडिंग प्रॉब्लम नहीं है",
                      "My chest is not pain."):
            self.reset_call()
            self.turn(words)
            self.assertEqual(self.packet()["urgency"], "Needs review")
            self.turn(words + " but my child is choking")
            self.assertEqual(self.packet()["urgency"], "Urgent")

    def test_saaras_numeric_one_can_only_start_an_offer(self):
        text = "मुझे 1 appointment book करनी है।"
        self.assertEqual(normalize_turn(text), "book the next available appointment")
        for extra in ("मुझे 2 appointment book करनी है", "मुझे 1 appointment cancel करनी है",
                      "मुझे 1 appointment book मत करनी है", "1", "1 appointment confirm",
                      text + " 3311", text + " नहीं", "मेरी booking cancel मत करना।"):
            self.assertNotIn(normalize_turn(extra), ("book the next available appointment",
                                                     "yes confirm", "cancel my appointment"))
        self.assertEqual(normalize_turn(text + " लेकिन मुझे सांस नहीं आ रही"), "urgent")
        self.turn(text)
        self.turn(text)
        self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s", (self.call,)).fetchone())

    def test_mixed_change_starts_verification_but_cannot_confirm(self):
        self.reset_call("hi-IN")
        self.assertIn("हर अंक अलग बोलें", self.turn("मेरी appointment reschedule करनी है"))
        self.assertFalse(self.db.execute("SELECT 1 FROM bookings WHERE call_id=%s",(self.call,)).fetchone())
        self.turn("appointment change kar do par meri saans nahi aa rahi")
        self.assertEqual(self.packet()["urgency"], "Urgent")
