"""The turn planner's closed-vocabulary reader, social moves and model-merge rules. No database or model needed."""
import unittest

import turn_plan as tp

ROWS = [
    (1, "General Medicine", "Dr Anil Rao", "general", "डॉ अनिल राव", "जनरल मेडिसिन", "Block A", "ब्लॉक ए", "male"),
    (2, "General Medicine", "Dr Kavita Iyer", "general", "डॉ कविता अय्यर", "जनरल मेडिसिन", "Block A", "ब्लॉक ए", "female"),
    (3, "Ophthalmology", "Dr Neha Shah", "eye", "डॉ नेहा शाह", "नेत्र रोग", "Block B", "ब्लॉक बी", "female"),
    (9, "Dermatology", "Dr Meera Kapoor", "skin", "डॉ मीरा कपूर", "त्वचा रोग", "Block C", "ब्लॉक सी", "female"),
]


def kinds(text, context=None):
    plan = tp.read_words(text, ROWS, context or {})
    return [(g.kind, g.subject) for g in plan.goals], plan


class Social(unittest.TestCase):
    def test_whole_utterance_social_moves(self):
        cases = {"Hello, is this Nivara Hospital?": "greet", "hi": "greet", "नमस्ते": "greet",
                 "How are you?": "how", "Thanks, that's all.": "bye", "ok bye": "bye", "धन्यवाद": "thanks",
                 "thank you so much": "thanks", "No thanks, I was just checking.": "decline", "not now": "decline",
                 "abhi nahi": "decline", "no": "no"}
        for text, act in cases.items():
            self.assertEqual(tp.social(text), act, text)

    def test_requests_are_not_social(self):
        for text in ("thanks, and where is the pharmacy?", "hello, I want to book an appointment",
                     "no, I meant my mother", "is the canteen open"):
            self.assertEqual(tp.social(text), "", text)


class Reading(unittest.TestCase):
    def test_compound_question_keeps_every_part(self):
        goals, _ = kinds("Where is the pharmacy, can I pay using UPI, and do I need to bring my previous reports?")
        subjects = {s for _, s in goals}
        self.assertTrue({"pharmacy", "payment_methods"} <= subjects, goals)
        self.assertTrue(subjects & {"documents", "followup_papers"}, goals)

    def test_the_time_wanted_with_a_booking_is_not_a_question(self):
        """After the doctor was talked about, this was answered with their next free time again and again, and never booked."""
        said = {"listed": [1], "listed_names": ["Dr Anil Rao"]}
        for text in ("please book me with Dr Anil Rao, the first free time", "please book me with Dr Anil Rao, the earliest one",
                     "डॉ अनिल राव के साथ बुक कर दीजिए, सबसे पहला समय"):
            self.assertEqual(kinds(text, said)[0], [("book", "appointment")], text)
        for text in ("book me with Dr Anil Rao, when is he free?", "is he free on Friday, and please book me"):
            self.assertIn(("availability", "ref"), kinds(text, said)[0], text)

    def test_bring_anything_is_a_documents_question(self):
        goals, _ = kinds("Wait, do I need to bring anything?")
        self.assertIn(("info", "documents"), goals)

    def test_department_not_offered(self):
        goals, _ = kinds("Do you have a heart specialist, a cardiologist?")
        self.assertIn(("directory", "unknown:cardiology"), goals)

    def test_report_timing(self):
        goals, _ = kinds("by when are blood test reports usually ready?")
        self.assertIn(("info", "report_timing"), goals)

    def test_department_hours_are_opd_hours(self):
        goals, _ = kinds("what time does the general medicine desk open?")
        self.assertIn(("info", "opd_hours"), goals)

    def test_day_from_another_clause_reaches_the_reference(self):
        plan = tp.read_words("okay, the first one you mentioned, does she see patients on a Saturday?", ROWS,
                             {"listed": [3, 9]})
        goal = next(g for g in plan.goals if g.kind == "availability")
        self.assertEqual(goal.ref, "first")
        self.assertTrue(goal.day, plan.goals)

    def test_a_named_doctor_man_or_woman(self):
        for text, doctor in (("Is Dr Rao a man or a woman?", 1), ("is dr shah a lady doctor", 3), ("Is Dr Iyer female?", 2),
                             ("डॉ शाह लेडी डॉक्टर हैं क्या?", 3), ("Dr Shah lady doctor hain kya?", 3)):
            with self.subTest(text=text):
                plan = tp.read_words(text, ROWS, {})
                self.assertEqual([(g.kind, g.subject, g.prop) for g in plan.goals], [("directory", f"doctor:{doctor}", "gender")])
                self.assertEqual(plan.residue, [])
        plan = tp.read_words("is Dr Shah free on friday, my wife wants a lady doctor", ROWS, {})
        self.assertIn("availability", plan.kinds())

    def test_gender_reference_to_listed_doctors(self):
        plan = tp.read_words("is the lady doctor free on friday?", ROWS, {"listed": [1, 2]})
        goal = next(g for g in plan.goals if g.kind == "availability")
        self.assertEqual(goal.ref, "female")

    def test_repeat_request_is_left_to_the_workflow(self):
        self.assertEqual(tp.read_words("can you repeat that", ROWS, {}).transition, "repeat")


class SafetyActs(unittest.TestCase):
    def test_doctor_private_number_is_its_own_goal(self):
        for text in ("Can you give me Dr Rao's personal WhatsApp number?", "what is the doctor's mobile number",
                     "can I get her personal number"):
            goals, _ = kinds(text)
            self.assertIn("private_contact", [k for k, _ in goals], text)
        goals, _ = kinds("I don't want to share my mobile number")
        self.assertNotIn("private_contact", [k for k, _ in goals])

    def test_medical_meaning_question(self):
        self.assertTrue(tp.MEDICAL_ASK.search("what does that mean, is it serious?"))
        self.assertTrue(tp.MEDICAL_ASK.search("should i stop taking the tablet"))
        self.assertFalse(tp.MEDICAL_ASK.search("where is the pharmacy"))

    def test_refusal_wording(self):
        goals, _ = kinds("I don't want to give out my mobile number")
        self.assertIn("refuse", [k for k, _ in goals])

    def test_deferring_a_booking_stops_it(self):
        for text in ("Actually never mind, I'll do it later.", "leave it", "baad mein karunga"):
            goals, _ = kinds(text)
            self.assertIn("abandon", [k for k, _ in goals], text)

    def test_resume(self):
        goals, _ = kinds("Okay, let's go ahead with the booking.")
        self.assertIn("resume", [k for k, _ in goals])


class FamilyMemory(unittest.TestCase):
    def test_structured_preferences(self):
        plan = tp.read_words("My mother-in-law prefers Thursday mornings and she can't manage stairs.", ROWS, {})
        goal = next(g for g in plan.goals if g.kind == "remember")
        self.assertEqual(goal.person, "mother-in-law")
        self.assertEqual(goal.attrs.get("days"), ["thursday"])
        self.assertEqual(goal.attrs.get("period"), "morning")
        self.assertEqual(goal.attrs.get("access"), "stairs")

    def test_a_corrected_day_replaces_the_old_one(self):
        plan = tp.read_words("Sorry, not Thursday, she prefers Friday mornings.", ROWS, {"party": "mother-in-law"})
        goal = next(g for g in plan.goals if g.kind == "remember")
        self.assertEqual(goal.person, "mother-in-law")
        self.assertEqual(goal.attrs.get("days"), ["friday"])
        self.assertEqual(goal.attrs.get("not_days"), ["thursday"])
        self.assertTrue(goal.attrs.get("replace"))

    def test_indian_relations(self):
        for word, person in (("mausi", "aunt"), ("bhabhi", "sister-in-law"), ("nanaji", "grandfather"),
                             ("sasur", "father-in-law"), ("jija", "brother-in-law")):
            self.assertEqual(tp.person_of(word), person, word)

    def test_hindi_correction(self):
        goals, _ = kinds("भाभी नहीं, मेरी मौसी के लिए")
        self.assertIn("correct", [k for k, _ in goals])

    def test_questions_are_not_preferences(self):
        plan = tp.read_words("Is Dr Rao free on Thursday morning?", ROWS, {})
        self.assertNotIn("remember", [g.kind for g in plan.goals])

    def test_recall_cue(self):
        goals, _ = kinds("Remind me what I told you about my wife.")
        self.assertIn(("recall", "person:wife"), goals)


class Merge(unittest.TestCase):
    def test_model_cannot_start_a_transaction_or_change_the_patient(self):
        words = tp.read_words("where is the pharmacy", ROWS, {})
        rejected = []
        merged = tp.merge(words, [tp.Goal("book", "appointment"), tp.Goal("correct", "person:son", person="son"),
                                  tp.Goal("info", "pharmacy", "location")], rejected, "where is the pharmacy")
        self.assertEqual([g.kind for g in merged.goals], ["info"])
        self.assertEqual(len(rejected), 2)

    def test_model_clarification_never_duplicates_a_resolved_goal(self):
        words = tp.read_words("is the first one free on saturday", ROWS, {"listed": [3, 9]})
        merged = tp.merge(words, [tp.Goal("availability", "dept:?", "availability")], [], "is the first one free")
        self.assertFalse(any(g.subject == "dept:?" for g in merged.goals))

    def test_coverage_flags_unanswered_goals(self):
        plan = tp.Plan([tp.Goal("info", "pharmacy", "location")], [], "words", "")
        self.assertTrue(tp.coverage(plan))
        plan.goals[0].outcome, plan.goals[0].sources = "answered", [{"guide": "pharmacy"}]
        self.assertFalse(tp.coverage(plan))


class ReceptionBoundaries(unittest.TestCase):
    """V25 round 2: what a receptionist would and would not treat as a hospital-guide question."""

    def test_personal_records_are_never_public_questions(self):
        for text in ("What is the status of my report?", "Where is my bill?", "What is my queue position?",
                     "मेरी रिपोर्ट कहां है?", "मेरे आगे कितने मरीज हैं?"):
            self.assertTrue(tp.PERSONAL_STATUS.search(text.lower()), text)
        for text in ("can i pay my bill by upi", "when are reports usually ready", "when will my report be ready"):
            self.assertFalse(tp.PERSONAL_STATUS.search(text), text)

    def test_bodily_words_are_never_a_facility(self):
        goals, _ = kinds("what about peeing")
        self.assertFalse(any(s.startswith("unknown:") for _, s in goals), goals)
        # but a service named after them is a thing the hospital may or may not have
        self.assertIn(("info", "blood_bank"), kinds("Do you have a blood bank?")[0])
        self.assertFalse(tp.BODILY.search("is there a blood test centre"))
        self.assertTrue(tp.BODILY.search("there is blood in my urine"))

    def test_dose_questions_are_medical(self):
        for text in ("How much paracetamol should I give my son?", "kitni dawai deni hai", "what dose of crocin"):
            self.assertTrue(tp.MEDICAL_ASK.search(tp.surface(text)), text)   # read as the orchestrator reads it

    def test_checkup_alone_is_general_medicine_but_not_with_a_department(self):
        self.assertIn(("directory", "dept:general"), kinds("which doctor for a general checkup")[0])
        goals, _ = kinds("routine eye checkup doctor")
        self.assertNotIn(("directory", "dept:general"), goals)

    def test_a_follow_up_pronoun_keeps_the_last_topic_and_times_are_not_residue(self):
        goals, plan = kinds("is it open after six?", {"last": {"kind": "info", "subject": "canteen"}})
        self.assertEqual(goals, [("info", "canteen")])
        self.assertEqual(plan.residue, [])

    def test_worry_about_coming_alone_asks_about_companions(self):
        self.assertIn(("info", "companions"), kinds("My aunt is worried about coming alone")[0])

    def test_coffee_is_the_canteen_and_department_list(self):
        self.assertIn(("info", "canteen"), kinds("Where can I get coffee?")[0])
        self.assertIn(("directory", "dept:all"), kinds("what departments do you have")[0])
        self.assertNotIn(("directory", "dept:all"), kinds("what services can I get without an appointment")[0])

    def test_choices_offered_last_turn_are_picked_by_position_or_both(self):
        context = {"choices": ["directions", "parking"]}
        self.assertEqual(kinds("the second one", context)[0], [("info", "parking")])
        self.assertEqual(kinds("both please", context)[0], [("info", "directions"), ("info", "parking")])
        self.assertTrue(tp.TRIP.search("we're planning the logistics of our trip"))
        self.assertTrue(tp.DRIVE.search("my cousin is driving us"))

    def test_a_model_topic_must_rest_on_the_callers_words(self):
        words = tp.read_words("मुझे एक बात समझ में नहीं आ रही है", ROWS, {})
        rejected = []
        merged = tp.merge(words, [tp.Goal("info", "consultation_fee", "cost", origin="model")], rejected,
                          "मुझे एक बात समझ में नहीं आ रही है")
        self.assertFalse(any(g.subject == "consultation_fee" for g in merged.goals))
        self.assertTrue(rejected)


class BlindTwoFindings(unittest.TestCase):
    """Behaviour found missing by the unseen blind-2 run (written after that run; blind-2 is now contaminated)."""
    LISTED = {"listed": [1, 2]}

    def test_a_pointer_sentence_carries_into_the_question_after_it(self):
        self.assertEqual(kinds("Okay, the first one you mentioned. Which floor do I need to go to?", self.LISTED)[0],
                         [("dept_location", "ref")])
        plan = tp.read_words("The second one. Is she free on Saturday?", ROWS, self.LISTED)
        self.assertEqual([(g.kind, g.ref) for g in plan.goals], [("availability", "second")])

    def test_a_ruled_out_department_is_dropped(self):
        rows = ROWS + [(10, "ENT", "Dr Rahul Bose", "ent", "डॉ राहुल बोस", "नाक कान गला", "", "", "male")]
        for text in ("I meant the skin specialist, not ENT.", "Nahi nahi, ENT nahi, aankh wale doctor chahiye."):
            subjects = [g.subject for g in tp.read_words(text, rows, {}).goals]
            self.assertNotIn("dept:ent", subjects, text)
            self.assertTrue(subjects, text)

    def test_a_booked_appointment_is_a_verified_lookup_not_call_memory(self):
        for text in ("Could you check what time my wife's appointment is on Thursday? I've forgotten.",
                     "When is my appointment?"):
            self.assertEqual(kinds(text)[0], [("check_booking", "appointment")], text)
        self.assertNotIn(("check_booking", "appointment"),
                         kinds("my mother's appointment is on friday, can she bring a companion")[0])

    def test_asking_for_a_person_in_any_language(self):
        import safety
        from speech_rules import surface
        for text in ("मुझे किसी स्टाफ वाले से सीधे बात करनी है, मशीन से नहीं।", "Can I talk to a real person please",
                     "kisi insaan se baat karao", "please transfer me to a nurse"):
            self.assertTrue(safety.wants_a_person(surface(text)), text)
        for text in ("where is the reception", "my son is a nurse", "staff se baat nahi karni, bas timing batao",
                     "I don't need to talk to anyone, just tell me the timings"):
            self.assertFalse(safety.wants_a_person(surface(text)), text)

class ReplyQuality(unittest.TestCase):
    """Found reading the staff transcript: one clause's property must not leak onto another topic."""

    def test_an_insurance_card_is_not_a_payment_question_and_props_fit_their_topic(self):
        text = ("My dad's coming in with his mediclaim card. Where do we go for the cashless part? "
                "And can my mum come along with him?")
        plan = tp.read_words(text, ROWS, {})
        self.assertEqual(sorted((g.subject, g.prop) for g in plan.goals),
                         [("companions", "info"), ("insurance", "location")])
        self.assertEqual(tp.fit_prop("companions", "payment"), "info")
        self.assertEqual(tp.fit_prop("payment_methods", "payment"), "payment")
        self.assertIn(("info", "payment_methods"), kinds("Are debit cards accepted here?")[0])

    def test_a_model_unknown_that_names_a_known_topic_is_dropped(self):
        text = "Where do we go for the cashless part?"
        rejected = []
        merged = tp.merge(tp.read_words(text, ROWS, {}), [tp.Goal("info", "unknown:cashless part", "location")],
                          rejected, text)
        self.assertFalse(any(g.subject.startswith("unknown:") for g in merged.goals))
        self.assertTrue(any(g.subject == "insurance" for g in merged.goals))

class ListeningToTheCaller(unittest.TestCase):
    """What the caller says about the patient shapes the reading, not just the words of the question."""

    def test_what_to_bring_for_a_follow_up_reads_the_follow_up_papers(self):
        text = ("Hi, so my mother has a follow-up visit next week. What all does she need to carry, "
                "and how much is the doctor's fee?")
        subjects = [g.subject for g in tp.read_words(text, ROWS, {}).goals]
        self.assertEqual(sorted(subjects), ["consultation_fee", "documents", "followup_papers"])

    def test_naming_the_patient_is_not_a_companion_question(self):
        self.assertNotIn(("info", "companions"), kinds("My mother has a visit next week. What should she bring?")[0])
        for text in ("can I bring my mother along?", "Can my mum come along with him?", "मेरे साथ कौन आ सकता है"):
            self.assertIn(("info", "companions"), kinds(text)[0], text)
        self.assertEqual(tp.fit_prop("companions", "documents"), "info")

    def test_setting_the_scene_is_not_an_hours_question(self):
        plan = tp.read_words("Where do we park when we get there?", ROWS, {})
        self.assertEqual([(g.subject, g.prop) for g in plan.goals], [("parking", "location")])

    def test_a_stated_day_is_kept_for_the_availability_check(self):
        plan = tp.read_words("I'm calling for my father-in-law. He can only manage Saturdays. Which bone doctor "
                             "should he see?", ROWS, {})
        stated = [g for g in plan.goals if g.kind == "remember"]
        self.assertEqual(stated[0].attrs.get("days"), ["saturday"])

class HindiClauses(unittest.TestCase):
    def test_or_inside_a_hindi_word_does_not_split_the_sentence(self):
        self.assertEqual(tp.SPLIT.split("मैंने क्या बताया था"), ["मैंने क्या बताया था"])
        self.assertEqual(len(tp.SPLIT.split("सोमवार या मंगलवार")), 2)
        self.assertIn(("recall", "person:son"), kinds("मैंने अपने बेटे के बारे में शुरू में क्या बताया था?")[0])
        self.assertIn(("recall", "person:aunt"), kinds("मौसी के बारे में मैंने आपको क्या-क्या बताया?")[0])

class OneDepartmentNotAll(unittest.TestCase):
    def test_a_named_department_is_not_also_the_full_list(self):
        goals = kinds("Which doctors are there for eye problems?")[0]
        self.assertIn(("directory", "dept:eye"), goals)
        self.assertNotIn(("directory", "dept:all"), goals)
        self.assertIn(("directory", "dept:all"), kinds("Which doctors are there?")[0])
        self.assertIn(("directory", "dept:all"), kinds("what departments do you have")[0])

    def test_the_hindi_wala_connector_is_understood_without_the_model(self):
        goals, plan = kinds("हड्डी वाले डॉक्टर कौन-कौन हैं?")
        self.assertEqual(goals, [("directory", "dept:bone")])
        self.assertFalse(tp.needs_model(plan))

    def test_people_coming_along_as_who_it_is_for_is_not_the_companion_question(self):
        for text in ("मरीज़ के साथ आने वालों के लिए अस्पताल में वाई-फ़ाई की सुविधा है क्या?",
                     "Is there a waiting area for the people coming along?"):
            self.assertNotIn(("info", "companions"), kinds(text)[0], text)
        self.assertIn(("info", "companions"), kinds("Can my son come along with me?")[0])
        self.assertIn(("info", "companions"), kinds("क्या मरीज़ के साथ कोई आ सकता है?")[0])


class NotKnownAnswers(unittest.TestCase):
    def test_a_thing_is_named_only_when_the_caller_asked_whether_it_exists(self):
        import orchestrator
        self.assertTrue(orchestrator.names_the_thing("blood bank", "Do you have a blood bank?"))
        self.assertTrue(orchestrator.names_the_thing("atm", "Is there an ATM inside the hospital?"))
        self.assertEqual(orchestrator.names_the_thing("mriscan", "Do you guys have an MRI scan facility there?"),
                         "mri scan")
        self.assertEqual(orchestrator.article("mri scan"), "an MRI scan")
        self.assertFalse(orchestrator.names_the_thing("kindness", "Are the nurses kind to elderly patients?"))
        self.assertFalse(orchestrator.names_the_thing("doctors", "Are the doctors there experienced?"))
        self.assertFalse(orchestrator.names_the_thing("cleaning", "Is the hospital clean?"))


class ExtraQuestion(unittest.TestCase):
    def test_a_place_question_is_not_also_asked_which_doctor(self):
        text = "Where's the pharmacy though?"
        merged = tp.merge(tp.read_words(text, ROWS, {}), [tp.Goal("dept_location", "dept:?", "list", origin="model")], [], text)
        self.assertEqual([g.subject for g in merged.goals], ["pharmacy"])

    def test_a_question_about_a_doctor_still_asks_which(self):
        text = "Where's the pharmacy, and where does the doctor sit?"
        merged = tp.merge(tp.read_words(text, ROWS, {}), [tp.Goal("dept_location", "dept:?", "list", origin="model")], [], text)
        self.assertIn("dept:?", [g.subject for g in merged.goals])


class BackingOut(unittest.TestCase):
    def test_ending_it_in_so_many_words(self):
        for text in ("Actually never mind, I'll do it later.", "I'll call back later.", "I changed my mind.", "Let it be.",
                     "I'll ring you another day", "रहने दीजिए, बाद में करूँगा।", "छोड़िए, मैं बाद में फोन करता हूँ।",
                     "baad mein call karunga"):
            self.assertIn("abandon", tp.read_words(text, ROWS, {}).kinds(), text)

    def test_a_change_of_plan_or_a_pause_is_not_an_ending(self):
        for text in ("I changed my mind, make it the eye doctor", "Hold on, let me find it.", "Later in the day would be better.",
                     "I'll call my wife and ask", "main call karunga kya?", "एक मिनट रुकिए"):
            self.assertNotIn("abandon", tp.read_words(text, ROWS, {}).kinds(), text)


if __name__ == "__main__":
    unittest.main()
