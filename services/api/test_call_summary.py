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
    def test_a_booking_says_who_when_and_what_is_next(self):
        s = call(turns=[("I want to see a doctor", goals(("book", "", "open")))], bookings=[VISIT])
        self.assertEqual(s["wanted"], "Wanted to book a visit.")
        self.assertEqual(s["line"], "Booked Dr Kavita Iyer (General Medicine) for Wed 23 Dec, 9:30 am")
        self.assertIn("They come in on Wed 23 Dec, 9:30 am", s["next"]["text"])
        self.assertFalse(s["next"]["todo"])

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

    def test_hanging_up_before_staff_answer_asks_for_a_call_back(self):
        s = call(turns=[("Can I talk to a person", {})], handoff={"reason": "Caller requested staff", "ended": True})
        self.assertEqual(s["next"], {"text": "Call them back. They hung up before staff answered.", "todo": True})
        self.assertIn("“Can I talk to a person”", s["line"])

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
