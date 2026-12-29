"""A time tapped on the page, or said, is the time the caller wants, whichever question happens to be open.

"29 December at 11:30" was once read as the phone number 2 9 1 1 3 0, as the name "Wednesday December" and as a wrong code."""
import os
from datetime import date
from unittest import mock

import hospital_desk
import redact
import spoken_time
from test_hospital_link import ConnectedCase

DAYS_HI = "सोमवार मंगलवार बुधवार गुरुवार शुक्रवार शनिवार रविवार".split()
MONTHS_HI = "जनवरी फ़रवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर".split()
TODAY = date(2026, 12, 28)
PHONE = "9845012345"


def page_text(slot, hindi=False):
    """What the page sends for a tap: slotSaid in apps/web/lib/time.ts."""
    at = f"{slot.hour % 12 or 12}:{slot:%M}"
    if hindi:
        part = "सुबह" if slot.hour < 12 else "दोपहर" if slot.hour < 16 else "शाम"
        return f"{DAYS_HI[slot.weekday()]} {slot.day} {MONTHS_HI[slot.month - 1]} को {part} {at} बजे"
    return f"{slot:%A} {slot.day} {slot:%B} at {at} {'AM' if slot.hour < 12 else 'PM'}"


class ATimeAlone(ConnectedCase):
    def test_only_a_time_for_a_visit_counts(self):
        for said in ("Tuesday 29 December at 11:30 AM", "11:30 please", "I'd like the 11:30 slot", "मंगलवार 29 दिसंबर को सुबह 11:30 बजे",
                     "kal subah 10 baje", "tomorrow at half past ten"):
            self.assertTrue(spoken_time.names_a_visit(said, TODAY), said)
        for said in (PHONE, "98450 12345", "nine eight four five zero", "at 9 8 4 5 0", "12 March 1985", "4 April", "291130", "Asha Verma",
                     "my chest hurts since 11:30", "chest pain at 11:30", "Can I come at 11:30?", "Asha at 11:30", "born 4 April at 11:30",
                     "मेरे सीने में 11:30 बजे से दर्द है", "4 April at 11:30 AM", "not at 11:30"):
            self.assertFalse(spoken_time.names_a_visit(said, TODAY), said)

    def test_the_transcript_shows_the_time_and_still_hides_the_number(self):
        with mock.patch.object(spoken_time, "names_a_visit", side_effect=lambda text, _: self.real(text, TODAY)):
            for asked in (hospital_desk.ASK_PHONE, hospital_desk.ASK_DOB, hospital_desk.ASK_CODE):
                self.assertEqual(redact.redact("Tuesday 29 December at 11:30 AM", asked), "Tuesday 29 December at 11:30 AM")
            self.assertNotIn("98450", redact.redact("98450 at 11:30", hospital_desk.ASK_PHONE))
            self.assertEqual(redact.redact("98450", hospital_desk.ASK_PHONE), "(phone number)")

    real = staticmethod(spoken_time.names_a_visit)


class TappedTime(ConnectedCase):
    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.dict(os.environ, VOCURA_CONVERSATION_ENGINE="unified"))

    def begin(self, language="en-IN"):
        self.everyone_hung_up()
        self.new_call(language, patient=False)
        self.turn("I'd like to see Dr Anil Rao" if language == "en-IN" else "मुझे डॉक्टर अनिल राव से मिलना है")
        clinic = self.db.execute("SELECT clinic FROM calls WHERE id=%s", (self.call,)).fetchone()[0]
        slots = [r[0] for r in self.db.execute("""SELECT starts FROM schedulable_slots WHERE clinic=%s
            AND starts>now()+interval '1 day' ORDER BY starts""", (clinic,)).fetchall()]
        return next(s for s in slots if s.minute == 30)

    def state(self):
        return self.db.execute("""SELECT c.preferred_date, c.wanted_time, h.stage, h.phone, h.name, h.failures
            FROM calls c JOIN hospital_sessions h ON h.call_id=c.id WHERE c.id=%s""", (self.call,)).fetchone()

    def test_it_is_kept_at_every_question(self):
        for language in ("en-IN", "hi-IN"):
            for stage, phone in (("phone", None), ("phone", "98450"), ("confirm_phone", PHONE), ("dob", PHONE), ("new_dob", PHONE),
                                 ("name", PHONE), ("confirm_name", PHONE), ("who", PHONE), ("relation", PHONE), ("code", PHONE)):
                with self.subTest(language=language, stage=stage, phone=phone):
                    slot = self.begin(language)
                    self.db.execute("UPDATE hospital_sessions SET stage=%s, phone=%s, name='Asha Verma', updated_at=now() WHERE call_id=%s",
                                    (stage, phone, self.call))
                    reply = self.turn(page_text(slot, language == "hi-IN"))
                    self.assertIn(f"I have noted {slot:%A %B %d} at {slot:%I:%M %p}." if language == "en-IN" else "नोट कर लिया है", reply)
                    if language == "hi-IN":
                        self.assertNotRegex(reply, "[A-Za-z]{3}")
                    self.assertEqual(self.state(), (slot.date(), f"at {slot:%H:%M}", stage, phone, "Asha Verma", 0))

    def test_that_time_is_the_one_offered_and_booked(self):
        slot = self.begin()
        self.hospital.register("Asha Verma", "1985-04-02", PHONE)
        self.turn(page_text(slot))
        times = self.progress()["times"]
        self.assertEqual(times["noted"], slot.isoformat())
        self.assertIn(slot.isoformat(), times["slots"])
        for said in (PHONE, "2 April 1985"):
            reply = self.turn(said)
        for _ in range(3):
            if self.offered():
                break
            reply = self.turn("Asha" if "first name" in reply else "it is for me")
        self.assertEqual(self.offered()[1], slot, reply)
        self.assertIsNone(self.progress()["times"]["noted"])

    def test_a_second_tap_changes_it(self):
        slot = self.begin()
        self.turn(page_text(slot))
        other = slot.replace(hour=slot.hour + 1)
        self.turn(page_text(other))
        self.assertEqual(self.state()[1], f"at {other:%H:%M}")

    def test_a_number_is_still_a_number(self):
        self.begin()
        self.assertIn("date of birth", self.turn("my number is 98450 12345"))
        self.assertEqual(self.state()[2:4], ("dob", PHONE))

    def test_a_question_about_a_time_is_not_a_wrong_number(self):
        self.begin()
        self.assertNotIn("not a ten digit", self.turn("Can I come on 29 December at 11:30?"))

    def progress(self):
        import main
        return main.call_progress(self.db, self.call)


if __name__ == "__main__":
    import unittest
    unittest.main()
