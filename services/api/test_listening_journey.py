"""A listener that gets it wrong (steps.answer). The model is scripted here, usually to the worst answer it could give:
the verified workflow must still hold. Fictional patients, in-memory hospital."""
import os
import re
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import httpx

import dialogue_state as state
import hospital_link
import model_gate
import steps
from test_hospital_link import SERVICE, ConnectedCase


def as_tapped(slot, language):
    """The words apps/web/lib/time.ts slotSaid sends for a time that is tapped."""
    at = f"{slot.hour % 12 or 12}:{slot:%M}"
    if language == "en-IN":
        return f"{slot:%A} {slot.day} {slot:%B} at {at} {slot:%p}"
    day = "सोमवार मंगलवार बुधवार गुरुवार शुक्रवार शनिवार रविवार".split()[slot.weekday()]
    month = "जनवरी फ़रवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर".split()[slot.month - 1]
    part = "सुबह" if slot.hour < 12 else "दोपहर" if slot.hour < 16 else "शाम" if slot.hour < 20 else "रात"
    return f"{day} {slot.day} {month} को {part} {at} बजे"


class WrongModel(ConnectedCase):
    def setUp(self):
        super().setUp()
        self.db.execute("UPDATE calls SET offered=NULL")     # nobody else is choosing a time in these tests
        self.enterContext(patch.dict(os.environ, VOCURA_CONVERSATION_ENGINE="unified", VOCURA_LISTEN="model", VOCURA_SPEAK="off",
                                               MAX_ACTIVE_CALLS="200", MAX_CALLS_PER_MINUTE="200"))
        self.enterContext(patch("model_gate.chat", side_effect=model_gate.Unavailable("no other model in this test")))
        self.listener = self.enterContext(patch("listen.ask"))
        self.intent.return_value = "other"

    def hears(self, meaning, say=""):
        self.listener.side_effect = None
        self.listener.return_value = {"meaning": meaning, "say": say}

    def booked(self):
        return self.db.execute("SELECT count(*) FROM bookings WHERE call_id=%s", (self.call,)).fetchone()[0]

    def stage(self):
        return self.db.execute("SELECT stage, phone FROM hospital_sessions WHERE call_id=%s", (self.call,)).fetchone()

    def offer(self):
        self.new_call()
        self.turn("Book an ophthalmology appointment")
        self.turn("earliest")
        self.assertIsNotNone(self.offered())

    def nobody_else_is_choosing(self):
        self.db.execute("UPDATE calls SET offered=NULL, slot_choices=NULL")
        self.db.execute("DELETE FROM slot_holds")

    def number(self):
        self.new_call(patient=False)
        self.turn("book an appointment")
        phone = "98" + str(uuid4().int)[:8]
        self.turn(phone)
        self.assertEqual(self.stage()[0], "confirm_phone")
        return phone

    def test_the_doctor_they_ask_for_instead_is_the_one_they_get(self):
        """While the number is being asked for, the model hears these as talk or as a question."""
        for text, heard in (("I want to see an eye doctor instead.", "talk"), ("नहीं, मुझे आँखों के डॉक्टर को दिखाना है", "question"),
                            ("no, I need the eye doctor", "no")):
            with self.subTest(text=text):
                self.new_call(patient=False)
                self.turn("Book an appointment with Dr Rao")
                self.hears(heard)
                reply = self.turn(text)
                self.assertIn(self.db.execute("SELECT clinic FROM calls WHERE id=%s", (self.call,)).fetchone()[0], ("h-shah", "h-mehta"))
                self.assertIn("Ophthalmology", reply)

    def test_naming_another_doctor_during_an_offer_offers_that_doctor(self):
        """From a crowd of Hindi callers: the model heard "no preference", and the doctor they named was lost."""
        for text in ("नहीं डॉक्टर कविता अय्यर के साथ कर दो", "nahi, Dr Kavita Iyer ke saath kar do", "No, make it with Dr Kavita Iyer"):
            for heard in ("no_preference", "no", "other_day", "talk", "unknown", "preference", "yes"):
                with self.subTest(text=text, heard=heard):
                    self.nobody_else_is_choosing()
                    self.new_call()
                    self.turn("Book an appointment with Dr Anil Rao")
                    self.assertIsNotNone(self.offered()[1])
                    self.hears(heard)
                    self.assertIn("Kavita Iyer", self.turn(text))
                    clinic, offered = self.db.execute("SELECT clinic, offered FROM calls WHERE id=%s", (self.call,)).fetchone()
                    self.assertEqual(clinic, "h-iyer")
                    self.assertIsNotNone(offered)
                    self.assertEqual(self.booked(), 0)      # hearing a new time is not agreeing to it

    def test_turning_a_doctor_down_or_asking_about_them_does_not_switch(self):
        for text in ("डॉक्टर कविता अय्यर नहीं", "Not Dr Kavita Iyer please", "anyone but Dr Kavita Iyer", "क्या डॉक्टर कविता अय्यर अच्छी हैं?"):
            with self.subTest(text=text):
                self.nobody_else_is_choosing()
                self.new_call()
                self.turn("Book an appointment with Dr Anil Rao")
                self.hears("no_preference")
                self.turn(text)
                self.assertEqual(self.db.execute("SELECT clinic FROM calls WHERE id=%s", (self.call,)).fetchone()[0], "h-rao")
                self.assertEqual(self.booked(), 0)

    def at_the_choice_of_doctor(self):
        self.nobody_else_is_choosing()
        self.new_call()
        self.assertIn("Which doctor would you like", self.turn("Book an ophthalmology appointment"))

    def test_a_time_said_at_the_choice_of_doctor_is_looked_up(self):
        """"In the evening" says when, so whoever is free then is offered. The model called it another doctor."""
        for text, period in (("शाम को", "afternoon"), ("shaam ko", "afternoon"), ("in the evening please", "afternoon"),
                             ("नहीं, सुबह", "morning"), ("tomorrow morning", "morning")):
            for heard in ("other_doctor", "preference", "unknown"):
                with self.subTest(text=text, heard=heard):
                    self.at_the_choice_of_doctor()
                    self.hears(heard)
                    self.turn(text)
                    kept, offered = self.db.execute("SELECT period, offered FROM calls WHERE id=%s", (self.call,)).fetchone()
                    self.assertEqual(kept, period)
                    self.assertIsNotNone(offered)
                    self.assertEqual(self.booked(), 0)

    def test_evening_is_not_noon(self):
        """"In the evening" was kept as "afternoon", so noon was offered, with a doctor who has no evening hours."""
        import doctor_choice
        import spoken_time
        import waitlist
        self.nobody_else_is_choosing()
        self.new_call()
        rows = [r for r in doctor_choice.catalogue(self.db) if r[1] == "Ophthalmology"]
        self.assertEqual(len(rows), 2)
        # The first doctor's only time from 4 pm that day is taken off the hospital's list.
        day, four = self.db.execute("""SELECT starts::date, his_id FROM slots WHERE clinic=%s AND starts::time='16:00'
            AND starts > localtimestamp ORDER BY starts DESC LIMIT 1""", (rows[0][0],)).fetchone()
        self.hospital.set_slot(four, "blocked")
        hospital_link.step()
        self.addCleanup(hospital_link.step)
        self.addCleanup(self.hospital.set_slot, four, "open")
        for text in ("शाम को", "shaam ko", "in the evening"):
            with self.subTest(text):
                self.assertIsNone(waitlist.want(self.db, self.call, text))      # not a clock time they named
                want = waitlist.wanted(self.db, self.call)
                self.assertEqual(doctor_choice.earliest(self.db, rows, day, "afternoon", want)[0], rows[1][0])
                first = spoken_time.near(waitlist.choices(self.db, rows[1][0], day, "any", 400), want)[0]
                self.assertEqual(f"{first:%H:%M}", "16:00")
                earlier = waitlist.choices(self.db, rows[0][0], day, "any", 400)
                self.assertIn("no free time after 04:00 PM", spoken_time.missed(earlier[0], want))      # never passed off as evening
        for text in ("शाम नहीं, सुबह", "in the afternoon", "सुबह"):
            with self.subTest(text):
                waitlist.want(self.db, self.call, text)
                self.assertIsNone(waitlist.wanted(self.db, self.call))

    def test_what_is_said_when_there_is_no_evening_time_has_hindi(self):
        import hindi
        for line in ("There is no free time after 04:00 PM that day.", "There is no free time before 10:00 AM that day."):
            said = hindi.localize(line)
            self.assertRegex(said, "कोई समय खाली नहीं है")
            self.assertNotRegex(said, "[A-Za-z]")

    def test_an_illness_since_yesterday_is_not_a_day_to_come(self):
        for text in ("कल से बुखार है", "I have had fever since yesterday evening"):
            with self.subTest(text=text):
                self.at_the_choice_of_doctor()
                self.hears("unknown")
                self.turn(text)
                self.assertIsNone(self.db.execute("SELECT preferred_date FROM calls WHERE id=%s", (self.call,)).fetchone()[0])

    def test_another_time_at_the_choice_of_doctor_asks_when(self):
        for text, language, wanted in (("नहीं, कोई और समय बताइए", "hi-IN", "समय ठीक रहेगा"), ("no, a different time please", "en-IN", "Which day or time")):
            with self.subTest(text=text):
                self.at_the_choice_of_doctor()
                self.db.execute("UPDATE calls SET language=%s WHERE id=%s", (language, self.call))
                self.hears("other_doctor")
                self.assertIn(wanted, self.turn(text))
                self.turn("शाम को" if language == "hi-IN" else "in the evening")
                self.assertIsNotNone(self.offered()[1])

    def test_whoever_is_first_needs_no_model(self):
        self.listener.side_effect = model_gate.Unavailable("busy")
        for text in ("जो पहले मिले", "जो भी पहले खाली हों", "jo pehle mile", "jo bhi pehle free ho", "जिनका समय पहले मिले"):
            with self.subTest(text=text):
                self.at_the_choice_of_doctor()
                self.turn(text)
                self.assertIsNotNone(self.offered()[1])
        for text in ("वो डॉक्टर जो पहले मिले थे", "wo doctor jo pehle mile the"):
            with self.subTest(text=text):           # the one they met before, whom we do not know
                self.at_the_choice_of_doctor()
                self.turn(text)
                self.assertIsNone(self.offered())

    def test_a_bare_yes_at_the_choice_of_doctor_is_whoever_is_free_first(self):
        for text in ("हाँ", "haan ji", "yes please"):
            with self.subTest(text=text):
                self.at_the_choice_of_doctor()
                self.hears("preference")
                self.turn(text)
                self.assertIsNotNone(self.offered()[1])
                self.assertEqual(self.booked(), 0)

    def test_whose_name_is_answered(self):
        self.number()
        self.turn("yes")
        self.turn("new patient")
        self.assertEqual(self.stage()[0], "name")
        self.hears("confused")
        self.assertIn("The patient's own name", self.turn("Do you want my name or my mother's name?"))

    def test_an_answered_question_does_not_also_ask_which_doctor(self):
        """"Where can I park the car?" was also read as "where is that doctor?"."""
        import turn_plan as tp
        self.new_call()
        read = tp.Plan(goals=[tp.Goal("dept_location", "ref"), tp.Goal("info", "parking")], residue=[])
        with patch("turn_plan.read_words", return_value=read):
            reply = self.turn("where can I leave the car")
        self.assertIn("lobby", reply)
        self.assertNotIn("Which doctor", reply)

    def test_somewhere_to_eat_in_hindi_is_the_canteen(self):
        import dialogue_tools
        for text in ("और खाने की जगह है क्या?", "khane ki jagah kahan hai", "चाय कहाँ मिलेगी"):
            self.assertTrue(dialogue_tools.WORDS["canteen"].search(text), text)
        self.assertFalse(dialogue_tools.WORDS["canteen"].search("खाने के बाद दवा लेनी है"))

    def test_refusing_staff_does_not_call_them(self):
        for text, comes in (("I don't want to talk to staff, just tell me the visiting hours", False),
                            ("I don't need a person, when is visiting time?", False),
                            ("I don't want a robot, I want to talk to a person", True),
                            ("I don't need a doctor, I need to talk to the staff", True),
                            ("I don't want to talk to staff who don't listen, get me a human", True)):
            with self.subTest(text=text):
                self.new_call()
                self.turn(text)
                row = self.db.execute("SELECT reason FROM handoffs WHERE call_id=%s", (self.call,)).fetchone()
                self.assertEqual(row and row[0], "Caller requested staff" if comes else None)

    def test_refusing_staff_does_not_hide_an_emergency(self):
        from routing import handoff_reason
        self.assertEqual(handoff_reason("I don't want to talk to staff, my father is not breathing"), "Urgency or distress")

    def test_a_wrong_yes_never_books(self):
        for text in ("I'm still thinking it over", "yes but let me ask my wife first",
                     "my wife said no to that", "that is a strange time",
                     "okay, go back to the booking"):
            with self.subTest(text=text):
                self.offer()
                self.hears("yes")
                self.listener.reset_mock()
                self.turn(text)
                self.assertTrue(self.listener.called, "the model was not asked, so this proves nothing")
                self.assertEqual(self.booked(), 0)

    def test_a_time_they_name_is_the_time_that_counts(self):
        """What the page sends when a time is tapped, whatever the model would have called it."""
        import listen
        for language, meanings in (("en-IN", (*listen.MEANINGS["offer"], None)), ("hi-IN", ("no_preference", "yes", None))):
            for heard in meanings:
                with self.subTest(language=language, heard=heard):
                    self.nobody_else_is_choosing()
                    self.new_call(language)
                    self.turn("Book an ophthalmology appointment")
                    self.turn("earliest")
                    choices = self.db.execute("SELECT slot_choices FROM calls WHERE id=%s", (self.call,)).fetchone()[0]
                    slot = choices[-1]
                    self.assertNotEqual(slot, choices[0])
                    self.listener.side_effect = model_gate.Unavailable("off")
                    if heard:
                        self.hears(heard)
                    self.turn(as_tapped(slot, language))
                    self.assertEqual(self.offered()[1], slot)
                    self.assertEqual(self.booked(), 0)

    def test_a_time_they_refuse_is_never_chosen(self):
        for text, stands in (("not {other}", True), ("{other} is not possible for me", True), ("{other} नहीं", True),
                             ("not {first}", False), ("{first} won't work", False)):
            with self.subTest(text=text):
                self.nobody_else_is_choosing()
                self.offer()
                self.hears("no_preference")
                choices = self.db.execute("SELECT slot_choices FROM calls WHERE id=%s", (self.call,)).fetchone()[0]
                self.turn(text.format(first=as_tapped(choices[0], "en-IN"), other=as_tapped(choices[-1], "en-IN")))
                self.assertEqual(self.db.execute("SELECT offered FROM calls WHERE id=%s", (self.call,)).fetchone()[0], choices[0] if stands else None)

    def test_a_spoken_correction_and_a_new_patient(self):
        """The words exactly as the recogniser wrote them on a real call."""
        for language, wrong, new, right in (("en-IN", "No, the last two digits are 54.", "Yes, new patient.", "date of birth"),
                                            ("hi-IN", "नहीं। आखरी 2 अंक 54 हैं।", "हाँ, नया मरीज़।", "date of birth")):
            with self.subTest(language=language):
                self.nobody_else_is_choosing()
                self.new_call(language, patient=False)
                self.turn("book an eye clinic appointment")
                self.hears("no")
                start = "98" + str(uuid4().int)[:6]
                self.turn(start + "45")
                self.turn(wrong)
                self.assertEqual(self.stage()[1], start + "54")
                self.turn("yes")
                self.turn("12 May 1990")
                self.assertEqual(self.stage()[0], "dob")
                self.turn(new)
                self.assertIn(self.stage()[0], ("name", "new_dob"))

    def test_two_questions_about_the_hospital_are_both_answered(self):
        """In the middle of a booking, whatever the model calls it, and in either order."""
        pairs = (("how long does a discharge take and what is the consultation fee?", ("500", "three hours")),
                 ("what is the consultation fee and how long does a discharge take?", ("500", "three hours")),
                 ("where is the canteen, and how long will it take to get discharged?", ("Block C", "three hours")))
        for text, facts in pairs:
            for heard in ("talk", "confused", "question"):
                with self.subTest(text=text, heard=heard):
                    self.nobody_else_is_choosing()
                    self.offer()
                    before = self.offered()
                    self.hears(heard, "I can check that for you." if heard != "question" else "")
                    reply = self.turn(text)
                    for fact in facts:
                        self.assertIn(fact, reply)
                    self.assertEqual(self.offered(), before)

    def test_a_named_day_is_never_no_preference(self):
        for text, fits in (("whoever, but in the evening", lambda s: s.hour >= 16), ("any time in the afternoon is alright for me", lambda s: s.hour >= 12)):
            with self.subTest(text=text):
                self.nobody_else_is_choosing()
                self.offer()
                self.hears("no_preference")
                self.turn(text)
                self.assertTrue(self.offered()[1] is None or fits(self.offered()[1]), self.offered())

    def test_asking_the_price_never_books(self):
        self.offer()
        self.hears("yes")
        self.assertIn("rupees", self.turn("how much was that again"))
        self.assertEqual(self.booked(), 0)

    def test_sooner_never_means_later(self):
        self.offer()
        held = self.offered()[1]
        self.hears("later")
        self.turn("Is there anything sooner?")
        self.assertLessEqual(self.offered()[1], held)

    def test_thinking_it_over_keeps_the_time_on_offer(self):
        self.offer()
        held = self.offered()
        self.hears("later")
        self.turn("Hmm, I need to think about it.")
        self.assertEqual(self.offered(), held)
        self.assertEqual(self.booked(), 0)

    def test_a_no_is_never_no_preference(self):
        self.offer()
        self.hears("no_preference")
        reply = self.turn("Actually no, leave it.")
        self.assertNotIn("yes confirm", reply)
        self.assertIn("won't book anything", reply)
        self.assertNotIn("Which day", reply)        # they are done with it: no pushing for another day
        self.assertIsNone(self.offered())
        self.assertEqual(self.booked(), 0)

    def test_another_visit_is_changed_only_by_its_own_workflow(self):
        for meaning, purpose in (("cancel_visit", "cancel"), ("move_visit", "reschedule"), ("check_visit", "check")):
            with self.subTest(meaning=meaning):
                self.number()
                self.hears(meaning)
                self.turn("oh hang on it is about the one that I have")
                self.assertEqual(self.db.execute("SELECT purpose, stage FROM hospital_sessions WHERE call_id=%s",
                                                 (self.call,)).fetchone(), (purpose, "confirm_phone"))

    def test_a_visit_they_already_have_is_not_the_one_being_booked(self):
        for text, purpose in (("Oh wait, I need to cancel the one I have.", "cancel"), ("please cancel my old appointment first", "cancel"),
                              ("hold on, cancel the visit we booked last week", "cancel"), ("cancel it, leave it for now", "stopped"),
                              ("stop, do not cancel the one I have", "stopped")):
            with self.subTest(text=text):
                self.number()
                self.hears("stop", "No problem, I won't book anything.")
                self.turn(text)
                self.assertEqual(self.db.execute("SELECT purpose FROM hospital_sessions WHERE call_id=%s", (self.call,)).fetchone()[0], purpose)
                self.assertEqual(self.booked(), 0)

    def test_a_changed_request_is_acknowledged_before_the_number_is_read_again(self):
        for meaning, words in (("cancel_visit", "help you cancel"), ("move_visit", "help you move"), ("check_visit", "look that up")):
            with self.subTest(meaning=meaning):
                self.number()
                self.hears(meaning)
                reply = self.turn("oh hang on it is about the one that I have")
                self.assertIn(words, reply)
                self.assertIn("I heard", reply)
                self.assertNotRegex(reply, r"cancelled|moved|changed")

    def asked_for_number(self):
        self.new_call(patient=False)
        self.turn("book an appointment")
        self.assertEqual(self.stage()[0], "phone")

    def test_backing_out_ends_it_whatever_the_model_heard(self):
        for text in ("Actually never mind, I'll do it later.", "I'll call back later.", "I changed my mind.", "Let it be."):
            for meaning in ("wait", "talk", "preference"):
                with self.subTest(text=text, meaning=meaning):
                    self.asked_for_number()
                    self.hears(meaning, "Sure, what mobile number should I use?")
                    reply = self.turn(text)
                    self.assertIn("won't book anything", reply)
                    self.assertNotIn("mobile number", reply)
                    self.assertEqual(self.stage()[0], "done")

    def test_a_taken_time_is_followed_by_the_next_free_one(self):
        for language, sorry in (("en-IN", "another patient has taken that slot"), ("hi-IN", "किसी और मरीज़ ने ले लिया")):
            with self.subTest(language=language):
                self.new_call(language)
                self.turn("Book an ophthalmology appointment")
                self.turn("earliest")
                clinic, held, slot = self.offered()
                self.hospital.desk_book(slot)       # somebody else gets it before the caller says yes
                reply = self.turn("yes confirm")
                self.assertIn(sorry, reply)
                self.assertNotIn("Ask for the next", reply)
                self.assertEqual(self.booked(), 0)
                self.assertGreater(self.offered()[1], held)
                self.turn("yes confirm")            # the new time needs, and gets, its own yes
                self.assertEqual(self.booked(), 1)

    def test_an_offer_that_ran_out_is_checked_again(self):
        self.offer()
        held = self.offered()[1]
        self.db.execute("UPDATE calls SET offer_expires_at=now()-interval '1 minute' WHERE id=%s", (self.call,))
        reply = self.turn("yes confirm")
        self.assertIn("checked again", reply)
        self.assertEqual(self.booked(), 0)
        self.assertEqual(self.offered()[1], held)

    def reply_data(self, text):
        return self.client.post("/internal/turn", headers=SERVICE, json={
            "call_id": self.call, "turn_id": str(uuid4()), "text": text, "bilingual": True}).json()

    def test_the_recogniser_is_told_when_a_name_is_being_asked(self):
        for language in ("en-IN", "hi-IN"):
            with self.subTest(language=language):
                self.new_call(language, patient=False)
                phone = "98" + str(uuid4().int)[:8]
                for name in ("Charan Reddy", "Asha Reddy"):
                    self.hospital.register(name, "1985-04-02", phone)
                self.turn("book an appointment")
                self.assertNotIn("asks_name", self.reply_data(phone))
                self.assertNotIn("asks_name", self.reply_data("yes"))
                self.assertTrue(self.reply_data("2 April 1985")["asks_name"])     # two people with one date of birth
                state = self.client.get(f"/internal/calls/{self.call}/transfer", headers=SERVICE).json()
                self.assertTrue(state["asks_name"])
                self.assertEqual(self.stage()[0], "who")
                # what the recogniser now sends for "यह चरण के लिए है" and "It is for Charan"
                self.assertNotIn("asks_name", self.reply_data("Charan." if language == "hi-IN" else "It is for Charan."))
                self.assertIn(self.stage()[0], ("relation", "done"))      # Charan was found; perhaps asked who is calling

    def test_a_hindi_caller_is_registered_under_a_name_staff_can_read(self):
        self.new_call("hi-IN", patient=False)
        self.turn("book an appointment")
        self.turn("98" + str(uuid4().int)[:8])
        self.turn("haan")
        self.turn("new patient")
        self.assertEqual(self.stage()[0], "name")
        self.turn("Mera naam Charan Reddy hai.")
        self.assertEqual(self.db.execute("SELECT stage, name FROM hospital_sessions WHERE call_id=%s", (self.call,)).fetchone(),
                         ("confirm_name", "Charan Reddy"))

    def test_a_pause_is_not_the_end(self):
        self.asked_for_number()
        self.hears("wait", "Sure, take your time.")
        self.turn("Hold on, let me find it.")
        self.assertEqual(self.stage()[0], "phone")

    def test_a_day_they_want_is_not_a_change_to_another_visit(self):
        self.asked_for_number()
        self.hears("move_visit")
        reply = self.turn("Tomorrow morning if possible.")
        self.assertNotIn("move", reply)
        self.assertEqual(self.db.execute("SELECT purpose FROM hospital_sessions WHERE call_id=%s", (self.call,)).fetchone()[0], "book")
        self.assertEqual(self.db.execute("SELECT period FROM calls WHERE id=%s", (self.call,)).fetchone()[0], "morning")

    def test_too_early_never_offers_an_earlier_hour(self):
        self.offer()
        held = self.offered()[1]
        self.hears("later")
        self.turn("That's too early for me.")
        now = self.offered()[1]
        self.assertGreater(now, held)
        self.assertGreater(now.time(), held.time())

    def test_whoever_is_first_hears_the_time_on_offer_once(self):
        self.offer()
        held = self.offered()
        self.hears("no_preference")
        reply = self.turn("whoever is free first")
        self.assertIn("earliest", reply)
        self.assertEqual(self.offered(), held)
        self.assertEqual(self.booked(), 0)
        self.assertEqual(len(re.findall(r"\d+:\d\d [AP]M", reply)), 1)

    def test_whichever_is_first_keeps_the_day_they_asked_for(self):
        """The model took "jo pehle mile" for "wait a moment"; it is the first of the times just read out."""
        for text in ("jo pehle mile", "जो पहले मिले", "हाँ जो पहले मिले"):
            with self.subTest(text=text):
                self.offer()
                held = self.offered()
                self.hears("wait")
                self.assertRegex(self.turn(text), r"\d+:\d\d [AP]M")
                self.assertEqual((self.offered(), self.booked()), (held, 0))

    def test_a_run_together_hindi_yes_books(self):
        """The recogniser wrote "हाँ जी" as "हाजी": six spoken Hindi callers said yes again and again and none was booked."""
        self.listener.side_effect = model_gate.Unavailable("busy")
        for text in ("हाजी।", "हाँजी", "हांजी, बुक कर दीजिए", "haanji"):
            with self.subTest(text=text):
                self.nobody_else_is_choosing()
                self.offer()
                self.assertIn("confirmed", self.turn(text))
                self.assertEqual(self.booked(), 1)
        for text in ("हाजी नहीं", "हाजी, सही नहीं है", "हाजी मोहम्मद", "हाजी रुकिए"):
            with self.subTest(text=text):
                self.nobody_else_is_choosing()
                self.offer()
                self.turn(text)
                self.assertEqual(self.booked(), 0)

    def test_an_interrupted_run_together_yes_does_not_book(self):
        self.offer()
        self.client.post("/internal/turn", headers=SERVICE, json={"call_id": str(self.call), "turn_id": str(uuid4()),
                                                                  "text": "हाजी", "interrupted": True}).raise_for_status()
        self.assertEqual(self.booked(), 0)

    def test_how_long_it_takes_is_a_question(self):
        self.offer()
        self.hears("wait", "Take your time.")
        self.assertNotIn("Take your time", self.turn("कितना समय लगेगा?"))
        self.assertEqual(self.booked(), 0)

    def test_letting_go_uses_the_models_own_words_only_when_they_are_true(self):
        own = "Alright, I won't book it. Is there anything else I can help with?"
        for line, spoken in ((own, True), ("Your booking is cancelled.", False), ("Okay, not booked. What is your number?", False),
                             ("Sure, see you at 5 PM.", False)):
            with self.subTest(line=line):
                self.offer()
                self.hears("stop", line)
                reply = self.turn("Actually leave it, I don't want it any more.")
                self.assertEqual(reply == line, spoken, reply)
                self.assertIsNone(self.offered())
                self.assertEqual(self.booked(), 0)

    def test_a_real_yes_books_once(self):
        self.offer()
        self.hears("yes")
        key = uuid4()
        first = self.turn("Okay, that works. Please book it.", key)
        self.assertIn("confirmed", first)
        self.assertEqual(self.turn("Okay, that works. Please book it.", key), first)
        self.assertEqual(self.booked(), 1)

    def test_a_false_claim_is_never_spoken(self):
        self.offer()
        for line in ("Your appointment is booked for 5 PM.", "Dr Khan will see you on Sunday.", "The fee is 900 rupees."):
            with self.subTest(line=line):
                self.hears("talk", line)
                self.listener.reset_mock()
                reply = self.turn("well I was just wondering about things")
                self.assertTrue(self.listener.called)
                self.assertNotIn(line, reply)
                self.assertNotRegex(reply, r"5 PM|Khan|900")
                self.assertEqual(self.booked(), 0)

    def test_a_wrong_yes_never_accepts_a_number(self):
        for text in ("that one is my old number", "hmm I stopped using it", "why is it so long"):
            with self.subTest(text=text):
                self.number()
                self.hears("yes")
                self.listener.reset_mock()
                self.turn(text)
                self.assertTrue(self.listener.called)
                self.assertIn(self.stage()[0], {"phone", "confirm_phone"})

    def test_a_disputed_number_is_not_accepted_after_a_detour(self):
        self.number()
        self.hears("correction")
        self.turn("change the fourth digit")
        self.turn("Where can I park?")
        self.hears("yes")
        self.turn("yes")
        self.assertEqual(self.stage(), ("phone", None))

    def test_the_number_is_not_given_to_the_model(self):
        phone = self.number()
        self.hears("confused")
        self.turn("sorry what did you mean by that one")
        self.assertTrue(self.listener.called)
        self.assertNotIn(phone, re.sub(r"\D", "", str(self.listener.call_args)))

    def test_changing_a_visit_is_never_inferred(self):
        token = state.begin(False)
        self.addCleanup(state.end, token)
        self.new_call()
        turn = SimpleNamespace(call_id=self.call, text="hmm I suppose that could work", interrupted=False)
        ctx = SimpleNamespace(active=True, purpose="reschedule")
        for step in ("move", "cancel"):
            with self.subTest(step=step):
                self.hears("yes")
                self.assertEqual(steps.answer(self.db, turn, turn.text, ctx, None, "", "en-IN", step, "the visit"), "repeat")

    def test_a_doctor_is_not_the_patient(self):
        self.number()
        self.turn("yes")
        self.turn("new patient")
        self.assertEqual(self.stage()[0], "name")
        self.hears("talk")
        for text in ("Doctor Anil Rao", "Dr. Anil Rao"):
            self.assertNotIn("I have the name as", self.turn(text))
        self.hears("confused", "I said the full name, please.")     # a wrong label must not lose a plainly said name
        self.assertIn("I have the name as Meera Joshi", self.turn("my name is meera joshi"))

    def test_a_doctors_title_is_not_repeated_as_the_patients(self):
        self.assertFalse(steps.on_step("Okay, Doctor Anil Rao. What is your last name?", "name", "talk", "Doctor Anil Rao"))
        self.assertTrue(steps.on_step("Thanks. And Meera's last name?", "name", "talk", "It's Meera"))

    def test_a_refusal_to_be_registered_is_not_a_question(self):
        for meaning in ("refuse", "stop"):
            with self.subTest(meaning=meaning):
                self.number()
                self.turn("yes")
                self.hears(meaning)
                self.listener.reset_mock()
                self.turn("please don't register me")
                self.assertTrue(self.listener.called)
                self.assertFalse(self.db.execute("SELECT his_patient FROM calls WHERE id=%s", (self.call,)).fetchone()[0])

    def test_with_the_model_down_the_call_still_moves(self):
        self.new_call(patient=False)
        asked = self.turn("book an appointment")
        self.listener.side_effect = httpx.ReadTimeout("slow")
        replies = [self.turn(t) for t in ("I have not registered before.", "I told you.")]
        self.assertNotEqual([asked, asked], replies)
        self.assertIn("Is that right", self.turn("98" + str(uuid4().int)[:8]))


del ConnectedCase   # its own tests run in test_hospital_link
