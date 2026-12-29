"""What staff read about a call. Every word must come from what the call recorded."""
import unittest
from datetime import datetime

from call_summary import build

NOW = datetime(2026, 12, 22, 12, 0)
VISIT = {"starts": datetime(2026, 12, 23, 9, 30), "cancelled": False, "department": "General Medicine", "doctor": "Dr Kavita Iyer"}


def goals(*rows):
    return {"plan": {"goals": [[kind, subject, "", "self", "", outcome] for kind, subject, outcome in rows]}}


def call(**kw):
    return build("c", now=NOW, **kw)


class CallSummaryTests(unittest.TestCase):
    def test_staff_pick_up_move_with_the_current_record_and_only_current_choices(self):
        session = {"purpose": "reschedule", "stage": "move", "matched": True, "confirmed": True,
                   "current": VISIT["starts"], "current_doctor": VISIT["doctor"], "doctor": "Dr Anil Rao",
                   "day": "2026-12-24", "period": "afternoon", "clock": "after 16:00"}
        def details(override=None, **handoff):
            return call(live=True, handoff={"reason": "Caller requested staff", **handoff},
                        session={**session, **(override or {})})["context"]
        self.assertEqual(details(), ["Phone code confirmed on this call",
                                    "Current visit · Dr Kavita Iyer, Wed 23 Dec, 9:30 am",
                                    "Looking for · Dr Anil Rao, Thu 24 Dec, after 04:00 PM"])
        self.assertEqual(details({"disputed": True}), ["Confirm the patient's identity with staff before continuing."])
        self.assertEqual(details({"matched": False, "stage": "code"})[:2], ["Phone code pending",
                                                                          "Looking for · Dr Anil Rao, Thu 24 Dec, after 04:00 PM"])
        self.assertEqual(details(urgent=True), [])
        self.assertEqual(details(resolved=True), [])
        self.assertEqual(call(live=True, session=session)["context"], [])
        self.assertEqual(call(handoff={"reason": "Caller requested staff"}, session=session)["context"], [])

    def test_booking_handoff_separates_offer_from_booking_and_never_shows_raw_check_values(self):
        session = {"purpose": "book", "stage": "dob", "period": "morning", "phone": "9876543210",
                   "clock": "unparsed text", "born": "1970-01-01", "name": "Private"}
        brief = call(live=True, handoff={"reason": "Caller requested staff"}, session=session, offer=VISIT)
        self.assertEqual(brief["context"], ["Patient check unfinished", "Looking for · morning",
                                            "Offered · Wed 23 Dec, 9:30 am (unconfirmed)"])
        self.assertFalse(call(live=True, handoff={"reason": "Caller requested staff"}, session=session,
                              bookings=[VISIT])["context"])

    def test_a_booking_says_who_when_and_what_is_next(self):
        s = call(turns=[("I want to see a doctor", goals(("book", "", "open")))], bookings=[VISIT])
        self.assertEqual(s["wanted"], "Wanted to book a visit.")
        self.assertEqual(s["line"], "Booked Dr Kavita Iyer (General Medicine) for Wed 23 Dec, 9:30 am")
        self.assertIn("They come in on Wed 23 Dec, 9:30 am", s["next"]["text"])
        self.assertFalse(s["next"]["todo"])

    def test_a_live_call_says_what_they_want_and_what_they_are_doing_now(self):
        asked = [("I want to see a doctor", goals(("book", "", "open"), ("info", "parking", "answered")))]
        for more, now in ((dict(session={"purpose": "book", "stage": "phone"}), "Giving their mobile number"),
                          (dict(offer={"doctor": "Dr Anil Rao", "starts": datetime(2026, 12, 24, 9, 30)}),
                           "Deciding on Dr Anil Rao, Thu 24 Dec, 9:30 am"),
                          (dict(choice="doctor"), "Choosing a doctor"), (dict(), "Asking questions"),
                          (dict(handoff={"reason": "Caller requested staff"}), "Waiting for staff to pick up"),
                          (dict(handoff={"reason": "Caller requested staff", "joined": True, "owner": "arun.demo"}), "Talking to Arun")):
            with self.subTest(now=now):
                s = call(turns=asked, live=True, **more)
                self.assertEqual((s["wanted"], s["now"]), ("Asking about parking. Wants to book a visit.", now))
        quiet = call(live=True)
        self.assertEqual((quiet["wanted"], quiet["now"]), ("Has not said what they need yet.", "Just connected"))
        self.assertIsNone(call(turns=asked)["now"])

    def test_staff_are_named_not_shown_as_a_sign_in(self):
        s = call(handoff={"reason": "Caller requested staff", "joined": True, "owner": "mira.demo"})
        self.assertIn({"text": "Asked for a person. Mira spoke with them", "kind": "staff", "handoff": True}, s["did"])

    def test_what_staff_did_is_part_of_what_happened(self):
        s = call(handoff={"reason": "Caller requested staff", "joined": True, "resolved": True, "ended": True, "owner": "arun.demo",
                          "note": "Sorted out on the call"})
        self.assertEqual([d["text"] for d in s["did"]], ["Asked for a person. Arun spoke with them", "Sorted out on the call"])
        self.assertFalse(s["next"]["todo"])

    def test_a_message_left_for_staff_is_not_called_a_call_back(self):
        left = call(events=[("callback.requested", {"source": "handoff", "number": False})])
        self.assertEqual((left["did"][0]["text"], left["next"]["todo"]), ("Left a message for staff", True))
        read = call(events=[("callback.requested", {"source": "handoff", "number": False}),
                            ("callback.completed", {"by": "mira.demo", "result": "read", "number": False})])
        self.assertEqual((read["did"][0]["text"], read["next"]["todo"]), ("Mira read their message", False))

    def test_a_visit_already_past_is_not_announced(self):
        s = call(bookings=[{**VISIT, "starts": datetime(2026, 12, 18, 10, 0)}])
        self.assertEqual(s["next"]["text"], "The visit was on Fri 18 Dec, 10:00 am.")

    def test_an_unanswered_question_is_never_counted_as_answered(self):
        s = call(turns=[("Hours, and is there a gym?", goals(("info", "visiting_hours", "answered"), ("info", "unknown:gym", "unavailable")))])
        self.assertEqual(s["wanted"], "Asked about visiting hours and gym.")
        self.assertIn("Answered 1 of 2 questions", [d["text"] for d in s["did"]])
        self.assertTrue(s["next"]["todo"])

    def test_a_question_we_asked_back_about_is_not_answered_either(self):
        s = call(turns=[("When is he free?", goals(("info", "parking", "answered"), ("availability", "ref", "clarify")))])
        self.assertIn("Answered 1 of 2 questions", [d["text"] for d in s["did"]])

    def test_someone_who_rings_back_and_says_nothing_is_not_a_mystery(self):
        back = [("call.resumed", {"purpose": "staff", "urgent": True})]
        gone = {"urgent": True, "ended": True, "reason": "Urgency or distress", "reach": True}
        self.assertEqual(call(events=back, handoff=gone)["wanted"], "Rang back after an earlier urgent call that staff had not answered.")
        self.assertEqual(call(events=back, live=True)["wanted"], "Ringing back after an earlier urgent call that staff had not answered.")
        self.assertIn("“My chest hurts a lot”", call(events=back, handoff=gone, turns=[("My chest hurts a lot", {})])["wanted"])
        self.assertEqual(call(events=[("call.resumed", {"purpose": "book"})])["wanted"], "They did not say anything we could make out.")

    def test_an_answered_question_is_not_a_booked_visit(self):
        both = [("Which doctors do you have? I want a visit", goals(("directory", "", "answered"), ("book", "", "open")))]
        s = call(turns=both)
        self.assertEqual([d["text"] for d in s["did"]], ["Answered their question", "No visit was booked"])
        self.assertFalse(s["answered"])
        self.assertNotIn("No visit was booked", [d["text"] for d in call(turns=both, bookings=[VISIT])["did"]])
        self.assertNotIn("No visit was booked", [d["text"] for d in call(turns=both, bookings=[{**VISIT, "cancelled": True}])["did"]])
        self.assertTrue(call(turns=[("Which doctors do you have?", goals(("directory", "", "answered")))])["answered"])

    def test_two_answered_questions_read_as_both(self):
        s = call(turns=[("Hours, and where do I park?", goals(("info", "visiting_hours", "answered"), ("info", "parking", "answered")))])
        self.assertIn("Answered both questions", [d["text"] for d in s["did"]])

    def test_hanging_up_before_staff_answer_asks_for_a_call_back(self):
        s = call(turns=[("Can I talk to a person", {})], handoff={"reason": "Caller requested staff", "ended": True})
        self.assertEqual(s["next"], {"text": "Call them back. They hung up before staff answered.", "todo": True})
        self.assertIn("“Can I talk to a person”", s["line"])

    def test_nobody_is_told_to_ring_a_caller_who_left_no_number(self):
        s = call(turns=[("Can I talk to a person", {})], handoff={"reason": "Caller requested staff", "ended": True, "reach": False})
        self.assertEqual(s["did"][0]["text"], "Asked for a person. They hung up before staff answered and left no number")
        self.assertFalse(s["next"]["todo"])

    def test_an_urgent_call_leads_with_the_words_that_raised_the_alarm(self):
        s = call(turns=[("I want to book a visit", goals(("book", "", "open"))), ("My father has chest pain", {})], live=True,
                 handoff={"reason": "Urgency or distress", "urgent": True, "said": "My father has chest pain"})
        self.assertEqual(s["wanted"], "They said “My father has chest pain”. Wants to book a visit.")

    def test_a_quiet_line_after_a_booking_is_not_a_missed_call(self):
        s = call(bookings=[VISIT], handoff={"reason": "Audio check unanswered", "ended": True})
        self.assertFalse(s["next"]["todo"])

    def test_the_desk_decision_wins_over_a_booking_that_was_only_mentioned(self):
        s = call(turns=[("My friend booked, I want to cancel it", goals(("book", "", "open")))], session={"purpose": "cancel"})
        self.assertEqual(s["wanted"], "Wanted to cancel a visit.")

    def test_a_moved_and_a_cancelled_visit(self):
        moved = call(session={"purpose": "reschedule", "change_ref": "APT-9", "changed_to": datetime(2026, 12, 24, 17, 0), "cancelled": False})
        self.assertEqual(moved["line"], "Moved visit APT-9 to Thu 24 Dec, 5:00 pm")
        gone = call(session={"purpose": "cancel", "change_ref": "APT-9", "changed_to": None, "cancelled": True})
        self.assertEqual((gone["line"], gone["next"]["text"]), ("Cancelled visit APT-9", "Nothing left to do."))

    def test_masked_numbers_and_silence_are_not_quoted(self):
        s = call(turns=[("Yes.", {}), ("It is •••• 1968 my number", {})])
        self.assertIsNone(s["words"])
        self.assertEqual(s["line"], "Hung up without saying anything")


if __name__ == "__main__":
    unittest.main()
