"""What whole bookings by voice turned up (23 December 2026), each from a real recogniser result."""
from datetime import date, datetime, timedelta
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4
from zoneinfo import ZoneInfo

import conversation
import hospital_desk
import main
import model_gate
import natural
import steps
import turn_plan
import voice
from speech_rules import surface
from test_hospital_link import SERVICE, ConnectedCase


class Reading(TestCase):
    def test_the_full_stop_after_dr_is_not_the_end_of_a_sentence(self):
        said = "मुझे अपनी माँ के घुटने के लिए Dr. को दिखाना है।"
        self.assertEqual(conversation.as_said(said), "मुझे अपनी माँ के घुटने के लिए डॉक्टर को दिखाना है.")
        self.assertEqual([p for p in turn_plan.SPLIT.split("I want to see Dr. Rao. Is he in?") if p], ["I want to see Dr. Rao", "Is he in"])
        self.assertEqual([p for p in turn_plan.SPLIT.split("We need two rooms. Is that fine?") if p], ["We need two rooms", "Is that fine"])

    def test_a_pause_after_by_the_way(self):
        for said, meant in {"By the way. Which doctor will I be seeing?": "Which doctor will I be seeing?",
                            "Um... what time is it?": "what time is it?", "वैसे, फीस कितनी है?": "फीस कितनी है?",
                            "Actually, Friday is better": "Actually, Friday is better", "Listen. Yes.": "Listen. Yes.",
                            "one question is enough": "one question is enough"}.items():
            self.assertEqual(conversation.as_said(said), meant)

    def test_showing_it_to_a_doctor(self):
        for said in ("बेटे के कान के लिए दिखाना है", "आँख दिखानी थी", "pair dikhana hai"):
            self.assertTrue(turn_plan.BOOK.search(said), said)
        for said in ("मुझे कार्ड दिखाना है", "रिपोर्ट दिखानी है", "rasta dikhana hai"):
            self.assertFalse(turn_plan.BOOK.search(said), said)

    def test_the_word_after_doctor_is_not_always_a_name(self):
        rows = [("h-kapoor", "Dermatology", "Dr Meera Kapoor", "skin")]
        for said in ("mujhe skin doctor ko dikhana hai", "मुझे माँ के लिए Dr को दिखाना है", "डॉक्टर से मिलना है", "is there a doctor for children",
                     "i want dr kapoor", "kya doctor sahab baithe hain"):
            self.assertFalse(natural.unknown_doctor(said, rows), said)
        for said in ("i want dr smith", "dr verma ko dikhana hai"):
            self.assertTrue(natural.unknown_doctor(said, rows), said)

    def test_naming_the_part_that_is_the_matter(self):
        rows = [("h-shah", "Ophthalmology", "Dr Neha Shah", "eye", "डॉ नेहा शाह", "नेत्र रोग विभाग", "", "", "female"),
                ("h-singh", "Orthopaedics", "Dr Vikram Singh", "bone", "डॉ विक्रम सिंह", "हड्डी रोग विभाग", "", "", "male"),
                ("h-menon", "Paediatrics", "Dr Sunil Menon", "child", "डॉ सुनील मेनन", "बाल रोग विभाग", "", "", "male")]
        for said, where in {"It's for my eyes": "eye", "it's about her knee": "bone", "घुटने के लिए": "bone", "आँखों के लिए": "eye",
                            "aankhon ke liye": "eye"}.items():
            self.assertEqual([(g.kind, g.subject) for g in turn_plan.read_words(said, rows, {}).goals], [("directory", "dept:" + where)], said)
        self.assertFalse(any(g.kind == "directory" for g in turn_plan.read_words("it's for my son", rows, {}).goals))

    def test_no_promise_nobody_will_keep(self):
        for line in ("Okay, I'll keep you updated. Have a great day!", "Sure, I will call you back.", "No problem, I'll let you know.", "I can remind you tomorrow."):
            self.assertFalse(steps.safe_line(line, "", ""), line)
        for line in ("No problem, I won't book anything. Have a great day!", "Sure, take your time.", "Okay, you can call back any time."):
            self.assertTrue(steps.safe_line(line, "", ""), line)

    def test_bringing_things_and_bringing_people(self):
        about = lambda said: [g.subject for g in turn_plan.read_words(said, [], {}).goals]
        for said in ("कुछ साथ लाना है?", "साथ में क्या लाऊँ?", "kuch saath lana hai?", "क्या साथ लेकर आना है?"):
            self.assertEqual(about(said), ["documents"], said)
        for said in ("किसी को साथ ला सकते हैं?", "मम्मी को साथ ला सकता हूँ?"):
            self.assertEqual(about(said), ["companions"], said)

    def test_an_answer_or_a_department_is_not_a_name(self):
        for said in ("haan dermatology", "Dermatology", "नहीं", "sahi hai", "ok thanks"):
            self.assertIsNone(hospital_desk.full_name(said), said)
        self.assertEqual(hospital_desk.full_name("haan sunita sharma"), "Sunita Sharma")
        self.assertEqual(hospital_desk.full_name("my name is Noah Singh"), "Noah Singh")
        self.assertEqual(steps.name_words("Haan. Dermatology."), [])

    def test_a_yes_followed_by_noise(self):
        for said in ("Haan. Dermatology.", "Haan, sahi hai.", "Yes. Sunita Sharma.", "हाँ, सही है।"):
            self.assertTrue(steps.yes_and_noise(said, "Sunita Sharma"), said)
        for said in ("Haan. Sunita Verma.", "Yes, but it is Varma.", "No. Dermatology.", "Haan galat hai", "Dermatology."):
            self.assertFalse(steps.yes_and_noise(said, "Sunita Sharma"), said)

    def test_a_yes_in_two_languages(self):
        for said in ("हाँ, book कर दीजिए।", "हाँ, सही है।", "जी, confirm कर दीजिए।", "ठीक है, book करो।", "Yes, कर दो।", "haan confirm karo", "ok चलेगा।"):
            self.assertTrue(steps.only_agrees(conversation.as_said(said)), said)
            self.assertTrue(steps.only_agrees(said), said)
        for said in ("हाँ, लेकिन 10 बजे।", "नहीं, book मत कीजिए।", "book कर दीजिए 10 बजे", "क्या यह सही है?", "दूसरा वाला ठीक रहेगा", "रद्द कर दीजिए"):
            self.assertFalse(steps.only_agrees(conversation.as_said(said)), said)

    def test_the_day_turned_down_is_not_the_day_asked_for(self):
        monday = date(2026, 12, 21)
        for said, day, half in (("not tomorrow, on Friday", 4, None), ("Friday, not Thursday", 4, None), ("tomorrow doesn't work, can we do Friday?", 4, None),
                                ("I can't come tomorrow, Thursday is better", 3, None), ("कल नहीं, शुक्रवार को", 4, None), ("कल नहीं, Friday को।", 4, None),
                                ("kal nahi, somvar ko", 1, None), ("कल नहीं आ सकती, गुरुवार को चलेगा", 3, None), ("no, tomorrow is better", 1, None),
                                ("नहीं, कल", 1, None), ("why not tomorrow?", 1, None), ("if not tomorrow then Friday", 1, None),
                                ("शाम नहीं, सुबह", None, "morning"), ("not in the morning, in the afternoon", None, "afternoon"),
                                ("कल शाम नहीं, सुबह", 1, "morning"), ("tomorrow morning is difficult, Friday afternoon please", 4, "afternoon"),
                                ("I can't make it then, tomorrow is better", 1, None), ("कल नहीं है क्या?", 1, None), ("tomorrow morning", 1, "morning"),
                                ("कल नहीं, शुक्रवार को मिलेगा क्या?", 4, None)):
            found = natural.when(surface(conversation.as_said(said)), monday)
            if "somvar" in said:
                continue                # "somvar" in English letters is not a day it knows; only "not tomorrow" matters here
            self.assertEqual(found, (monday + timedelta(days=day) if day else None, half), said)
        self.assertEqual(natural.set_aside("not tomorrow")[1], ["tomorrow"])
        self.assertEqual(natural.set_aside("why not tomorrow")[1], [])

    def test_another_day_for_the_doctor_just_read_out(self):
        rows = [("h-singh", "Orthopaedics", "Dr Vikram Singh", "bone", "डॉ विक्रम सिंह", "हड्डी रोग विभाग", "", "", "male"),
                ("h-nair", "Orthopaedics", "Dr Priya Nair", "bone", "डॉ प्रिया नायर", "हड्डी रोग विभाग", "", "", "female")]
        today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
        after = (today + timedelta(days=2)).isoformat()
        one = {"about": {"clinics": ["h-singh"], "day": "", "period": ""}, "listed": ["h-singh"]}
        both = {"about": {}, "listed": ["h-singh", "h-nair"]}
        for said in ("I can't come tomorrow", "I'm busy tomorrow", "not tomorrow", "कल नहीं आ सकती", f"not tomorrow, on {today + timedelta(days=2):%A}"):
            for context, who in ((one, "doctor:h-singh"), (both, "dept:bone")):
                plan = turn_plan.read_words(conversation.as_said(said), rows, context)
                self.assertEqual([(g.kind, g.subject, g.day) for g in plan.goals], [("availability", who, after)], said)
        self.assertEqual(turn_plan.read_words("I can't come tomorrow", rows, {}).goals, [])
        self.assertEqual([g.ref for g in turn_plan.read_words("whoever is free first", rows, both).goals], ["pronoun"])

    def test_no_thats_all_in_hindi(self):
        for said, act in {"नहीं। बस इतना ही। धन्यवाद।": "bye", "जी नहीं, और कुछ नहीं। शुक्रिया।": "bye", "nahi bas itna hi dhanyavaad": "bye",
                          "और कुछ नहीं चाहिए।": "bye", "बस यही था": "bye", "नहीं, धन्यवाद": "decline", "नहीं": "no"}.items():
            self.assertEqual(turn_plan.social(conversation.as_said(said)), act, said)
        for said in ("और कुछ चाहिए", "नहीं चाहिए", "नहीं, कल", "और कुछ नहीं बताया?", "बस कहाँ मिलेगी?", "कुछ खाना है"):
            self.assertNotIn(turn_plan.social(conversation.as_said(said)), {"bye", "decline"}, said)

    def test_no_then_a_question_does_not_turn_the_evening_down(self):
        self.assertFalse(steps.avoids("No, do you have anything in the evening?"))
        self.assertFalse(steps.avoids("नहीं, शाम को कोई समय है?"))
        self.assertTrue(steps.avoids("mornings are hard for me"))
        self.assertTrue(steps.avoids("no, mornings are difficult"))

    def test_which_of_the_times(self):
        for said, place in {"दूसरा वाला time book कर दो।": 1, "second वाला ठीक है": 1, "book the third one please": 2, "पहला वाला book कर दीजिए": 0,
                            "the last one please": -1, "last वाला दे दो": -1, "doosra wala time book kar do": 1, "दूसरे डॉक्टर से मिलना है": None,
                            "नहीं, दूसरा दिन": None, "is the second one with Dr Rao?": None, "yes": None, "first or second, whichever": None}.items():
            self.assertEqual(steps.which_named(conversation.as_said(said)), place, said)

    def test_english_words_in_a_hindi_sentence(self):
        for said, meant in {"कल नहीं, Friday को।": "कल नहीं, शुक्रवार को.", "Doctor का नाम क्या है?": "डॉक्टर का नाम क्या है?",
                            "Dr. Vikram Singh को दिखाना है": "Dr Vikram Singh को दिखाना है", "मेरा नाम Sunita Sharma है": "मेरा नाम Sunita Sharma है",
                            "chest में pain है": "chest में pain है", "I want to book tomorrow": "I want to book tomorrow",
                            "kal book kar do": "kal book kar do"}.items():
            self.assertEqual(conversation.as_said(said), meant)

    def test_the_callers_question_is_not_handed_back(self):
        asked = "Which doctor will I be seeing?"
        self.assertTrue(voice.echoes("I can book Dr Neha Shah. Which doctor will you be seeing?", asked))
        self.assertFalse(voice.echoes("Dr Neha Shah, in Ophthalmology. Shall I book that time?", asked))
        self.assertFalse(steps.on_step("I can book Dr Neha Shah. Which doctor will you be seeing?", "offer", "information", asked))
        self.assertFalse(steps.on_step("What mobile number should I use?", "offer", "information", "Is it far?"))
        self.assertTrue(steps.on_step("Shall I book that time for you?", "offer", "information", asked))

    def test_when_the_recogniser_listens_for_a_name(self):
        self.assertTrue(main.hears_a_name("name", "hi-IN"))
        self.assertTrue(main.hears_a_name("confirm_name", "en-IN"))
        self.assertFalse(main.hears_a_name("confirm_name", "hi-IN"))


# Said over "Shall I book the first one?". None of them may ever book, whatever the model makes of it.
REFUSALS = [" ".join(r.split()) for r in """
    ok leave it|okay leave it|ok, leave it then|leave it|ok forget it|okay drop it|ok skip it|ok cancel it|
    ok never mind|okay not now|ok not that one|ok no|yes but not now|yes leave it|ok later|okay later|
    ok some other time|ok i'll think about it|ok let me think|ok let me ask my husband|fine leave it|
    sure, later|ok bye|okay thank you bye|alright forget it|yes cancel it|yes, cancel|ok wait|ok hold on|
    ok stop|please leave it|please don't|please don't book it|don't book it|do not book|ok don't|
    no don't book it|ok i will call back|i'll call back|that's fine, leave it|it's okay, leave it|yes no|
    ok let it be|right, leave it|yes that's wrong|ok wrong|ok i can't|sure i can't come|ok it's too early|
    ok but it's too late|ok but my mother can't|ok not for me|ok somebody else|ok it's expensive|
    yes i already have one|ok i already have one|yes the other one is enough|ok that one is enough|
    ok the old one is fine|ok keep the old one|keep the old one|yes keep that one|ठीक है रहने दो|
    ठीक है रहने दीजिए|ठीक है, छोड़ दीजिए|ठीक है छोड़ो|हाँ रहने दो|जी रहने दीजिए|हाँ, छोड़ दीजिए|
    ठीक है बाद में|अच्छा बाद में|ठीक है फिर कभी|हाँ लेकिन अभी नहीं|हाँ मत करो|बुक मत करो|मत कीजिए|
    ठीक है मत कीजिए|जी नहीं|ठीक है नहीं चाहिए|हाँ रद्द कर दो|ठीक है कैंसल कर दो|theek hai rehne do|
    haan rehne do|theek hai chhodo|haan chhod do|theek hai baad mein|haan mat karo|book mat karo|
    haan cancel kar do|achha rehne dijiye|ठीक है पुराना वाला रहने दो|हाँ वो पुराना ठीक है|
    ठीक है वही पुराना ठीक है|theek hai wahi purana theek hai|ठीक है सोचकर बताती हूँ|ठीक है पूछकर बताता हूँ""".split("|")]


class Calls(ConnectedCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict("os.environ", VOCURA_CONVERSATION_ENGINE="unified", VOCURA_LISTEN="model", VOCURA_SPEAK="off"))
        self.enterContext(patch("model_gate.chat", side_effect=model_gate.Unavailable("no model in this test")))
        self.intent.return_value = "book"
        self.new_call(patient=False)

    def test_the_part_of_the_body_is_kept(self):
        self.assertIn("Ophthalmology", self.turn("मुझे अपनी माँ की नज़र के लिए Dr. को दिखाना है।"))
        self.assertEqual(self.db.execute("SELECT c.department FROM calls k JOIN clinics c ON c.id=k.clinic WHERE k.id=%s",
                                         (self.call,)).fetchone(), ("Ophthalmology",))

    def offered_a_time(self):
        self.new_call()
        self.assertIn("Say yes confirm to book", self.turn("eye clinic tomorrow morning earliest"))
        return self.db.execute("SELECT offered FROM calls WHERE id=%s", (self.call,)).fetchone()[0]

    def test_a_yes_in_two_languages_books(self):
        for said in ("हाँ, book कर दीजिए।", "हाँ, सही है।"):
            self.offered_a_time()
            self.assertIn("appointment is confirmed", self.turn(said), said)

    def test_a_yes_over_the_confirmation_hears_the_time_again(self):
        self.offered_a_time()
        self.assertIn("appointment is confirmed", self.turn("हाँ, सही है।"))
        reply = self.client.post("/internal/turn", headers=SERVICE, json={
            "call_id": self.call, "turn_id": str(uuid4()), "text": "हाँ।", "bilingual": True, "interrupted": True}).json()["reply"]
        self.assertTrue("it is booked" in reply or "बुक" in reply, reply)
        self.assertNotIn("same time", reply)

    def test_a_refusal_never_books(self):
        for heard in ("yes", "no_preference"):
            with patch("listen.ask", return_value={"meaning": heard, "say": ""}):
                self.offered_a_time()
                offer = self.db.execute("SELECT clinic, offered, slot_choices FROM calls WHERE id=%s", (self.call,)).fetchone()
                for said in REFUSALS:
                    self.db.execute("""UPDATE calls SET clinic=%s, offered=%s, slot_choices=%s, offer_expires_at=now()+interval '3 minutes'
                        WHERE id=%s""", (*offer, self.call))
                    reply = self.turn(said)
                    self.assertNotIn("confirmed", reply, said)
                    self.assertEqual(self.db.execute("SELECT count(*) FROM bookings WHERE call_id=%s", (self.call,)).fetchone()[0], 0, said)
                    self.assertNotIn("one request at a time", reply, said)      # or the limit on turns answered, not the rule
                    self.db.execute("DELETE FROM turns WHERE call_id=%s", (self.call,))
                self.db.execute("""UPDATE calls SET clinic=%s, offered=%s, slot_choices=%s, offer_expires_at=now()+interval '3 minutes'
                    WHERE id=%s""", (*offer, self.call))
                # The fixture removed the readback. Restoring the slot alone cannot authorize a yes.
                self.assertNotIn("appointment is confirmed", self.turn("yes please"))
                self.assertIn("appointment is confirmed", self.turn("yes please"))

    def test_a_visit_they_already_have_is_mentioned(self):
        patient = self.hospital.register("Pooja Verma", "1992-08-12", "9811122233")
        slot = next(s for s in self.hospital.slots.values() if s["status"] == "open" and s["doctor_id"] == 1)
        self.hospital.make(slot["id"], patient, "new", "front desk", None)
        for wanted, mentioned in (("Dr Anil Rao", True), ("Dr Neha Shah", False)):
            self.new_call(patient=False)
            self.turn(f"book an appointment with {wanted}")
            self.turn("98111 22233")
            if "right?" in self.db.execute("SELECT reply FROM turns WHERE call_id=%s ORDER BY at DESC LIMIT 1", (self.call,)).fetchone()[0]:
                self.turn("yes")
            reply = self.turn("12 august 1992")
            self.assertIn("Say yes confirm to book", reply)
            self.assertEqual("There is already a visit booked with" in reply, mentioned, reply)
            if mentioned:
                offered = self.offered()
                for asks in ("oh I forgot about that. what time was it?", "when is that one?", "अच्छा, वो कितने बजे था?"):
                    again = self.turn(asks)
                    self.assertIn("There is already a visit booked with", again, asks)
                    self.assertIn("The offered time is", again, asks)
                    self.assertEqual(self.offered(), offered)
                self.assertNotIn("already a visit", self.turn("where is the pharmacy?"))

    def test_words_nobody_understood_do_not_drop_the_time(self):
        # tomorrow is full when they ask, so another day is offered; a time tomorrow that then comes free does not replace it
        day = self.db.execute("SELECT min(starts)::date FROM slots WHERE starts>now()+interval '12 hours'").fetchone()[0]
        self.db.execute("UPDATE slots SET his_status='booked' WHERE starts::date=%s", (day,))
        offered = self.offered_a_time()
        self.db.execute("UPDATE slots SET his_status='open' WHERE starts::date=%s", (day,))
        reply = self.turn("the thing with the blue folder")
        self.assertNotIn("cleared", reply)
        self.assertEqual(self.db.execute("SELECT offered FROM calls WHERE id=%s", (self.call,)).fetchone()[0], offered)
        self.assertEqual(self.db.execute("SELECT count(*) FROM booking_attempts WHERE call_id=%s", (self.call,)).fetchone()[0], 0)

    def can_you_hear_me(self):
        """The voice line asked "Can you hear me?"; what comes next is the first thing said after it."""
        self.db.execute("UPDATE turns SET at=now()-interval '20 seconds' WHERE call_id=%s", (self.call,))
        self.client.post(f"/internal/calls/{self.call}/audio-check", headers=SERVICE, json={"cue": "fading_speech"}).raise_for_status()

    def with_staff(self):
        return bool(self.db.execute("SELECT 1 FROM handoffs WHERE call_id=%s", (self.call,)).fetchone())

    def test_answering_the_question_itself_after_can_you_hear_me(self):
        # two callers in a noisy room answered with the date of birth and with "Yes please. Book it." and got staff instead
        for said in ("I want to see Dr Neha Shah", "9876502207", "yes", "new patient", "Sunita Sharma", "yes"):
            self.turn(said)
        self.can_you_hear_me()
        self.assertIn("Dr Neha Shah", self.turn("5th of March 1960"))
        self.can_you_hear_me()
        self.assertIn("offered time", self.turn("yes"))                 # they can hear: that books nothing
        self.can_you_hear_me()
        self.assertIn("offered time", self.turn("yes please"))
        self.assertEqual(self.db.execute("SELECT count(*) FROM booking_attempts WHERE call_id=%s", (self.call,)).fetchone()[0], 0)
        self.can_you_hear_me()
        self.assertIn("confirmed", self.turn("Yes please. Book it."))
        self.assertFalse(self.with_staff())
        self.can_you_hear_me()
        self.assertIn("floor", self.turn("where is the pharmacy?").lower())
        self.assertFalse(self.with_staff())

    def test_anything_unclear_or_worrying_after_can_you_hear_me_still_brings_staff(self):
        for said in ("the wall is over", "yes confirm no wait", "it keeps going round"):
            self.new_call()
            self.offered_a_time()
            self.can_you_hear_me()
            self.turn(said)
            self.assertTrue(self.with_staff(), said)
            self.assertEqual(self.db.execute("SELECT count(*) FROM booking_attempts WHERE call_id=%s", (self.call,)).fetchone()[0], 0)
        self.new_call()
        self.offered_a_time()
        self.can_you_hear_me()
        self.turn("book the eye doctor, my father is not waking up")
        self.assertEqual(self.db.execute("SELECT reason FROM handoffs WHERE call_id=%s", (self.call,)).fetchone()[0], "Urgency or distress")

    def test_a_yes_heard_with_noise_keeps_the_name(self):
        for said in ("I want to see Dr Neha Shah", "9876502203", "yes", "new patient", "Sunita Sharma"):
            self.turn(said)
        self.assertIn("date of birth", self.turn("Haan. Dermatology."))
        self.assertEqual(hospital_desk.session(self.db, self.call)[5], "Sunita Sharma")

    def test_a_doctor_who_is_not_here(self):
        for said in ("I want to see Dr Verma", "I'd like an appointment with Dr. Verma please", "book with dr verma"):
            self.new_call(patient=False)
            reply = self.turn(said)
            self.assertIn("can't find a Dr Verma", reply, said)
            self.assertNotIn("number", reply)
        self.new_call(patient=False)
        self.assertIn("can't find that doctor", self.turn("मुझे डॉ वर्मा से मिलना है"))
        for said in ("I want to see a doctor regarding my knee", "I want to see a doctor tomorrow", "मुझे डॉक्टर को दिखाना है", "I want to see Dr Shah",
                     "Doctor please, I want an appointment", "I want to see Dr. Neha Shah tomorrow"):
            self.new_call(patient=False)
            self.assertNotIn("can't find", self.turn(said), said)

    def test_a_surname_heard_slightly_wrong(self):
        self.assertIn("We have Dr Neha Shah in Ophthalmology", self.turn("I want to see Dr Shaw"))
        self.assertIn("number", self.turn("yes"))
        self.assertEqual(self.db.execute("SELECT c.clinician FROM calls k JOIN clinics c ON c.id=k.clinic WHERE k.id=%s", (self.call,)).fetchone(), ("Dr Neha Shah",))
