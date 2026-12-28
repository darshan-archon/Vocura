"""Working ahead: answers prepared early may save time, but never push aside, replace or leak past the real turn."""
import threading
import time
import unittest
from types import SimpleNamespace

import ahead
import model_gate
import model_memory
import voice


def turn(text, call="call-1"):
    return SimpleNamespace(call_id=call, text=text)


def until(test, seconds=3):
    end = time.monotonic() + seconds
    while not test():
        if time.monotonic() > end:
            raise AssertionError("did not happen in time")
        time.sleep(0.01)


class Ahead(unittest.TestCase):
    def setUp(self):
        ahead._calls.clear()
        self.addCleanup(ahead._calls.clear)

    def test_the_real_turn_uses_the_prepared_answer_once_asked_the_same_question(self):
        thoughts, asked = ahead.Thoughts("c", "hello"), []
        thoughts.start("q", lambda: asked.append(1) or "ready").result(timeout=3)
        self.assertEqual(thoughts.take("q", lambda: asked.append(2) or "late"), ("ready", True))
        self.assertEqual(thoughts.take("another", lambda: "asked now"), ("asked now", False))
        self.assertEqual(asked, [1])

    def test_words_that_changed_use_nothing_prepared_for_the_old_ones(self):
        first = ahead.begin(turn("Which doctor"), lambda *_: None, None)
        self.assertIs(ahead.current(turn("Which  doctor")), first)      # only spacing differs
        self.assertIsNone(ahead.current(turn("Which doctor is free")))
        self.assertIsNone(ahead.current(turn("Which doctor", call="call-2")))
        second = ahead.begin(turn("Which doctor is free"), lambda *_: None, None)
        self.assertTrue(first.stopped)
        self.assertIs(ahead.current(turn("Which doctor is free")), second)

    def test_a_finished_turn_keeps_nothing(self):
        thoughts = ahead.begin(turn("hello"), lambda *_: None, None)
        ahead.finish(thoughts)
        self.assertIsNone(ahead.current(turn("hello")))
        self.assertIsNone(thoughts.start("q", lambda: "x"))

    def test_the_safety_screen_is_asked_for_real_and_its_guess_is_never_handed_over(self):
        def rehearse(_, fetched):
            if ("intent", "d") not in fetched:
                raise model_memory.NeedModel("intent", "d", lambda: "clinical")
            self.guess = fetched[("intent", "d")]

        thoughts = ahead.begin(turn("my chest feels odd"), rehearse, None)
        until(lambda: hasattr(self, "guess"))
        self.assertEqual(self.guess, "other")
        self.assertEqual(thoughts.take(("intent", "d"), lambda: self.fail("asked twice"))[0], "clinical")

    def test_an_answer_that_was_dropped_is_asked_again(self):
        thoughts = ahead.Thoughts("c", "hello")

        def dropped():
            raise model_gate.Dropped("gave way")
        with self.assertRaises(model_gate.Dropped):
            thoughts.start("q", dropped).result(timeout=3)
        self.assertEqual(thoughts.take("q", lambda: "asked now"), ("asked now", False))


class Places(unittest.TestCase):
    def test_a_waiting_caller_pushes_early_work_aside(self):
        places, early = model_gate.Places(1), model_gate.Job()
        self.assertTrue(places.acquire(priority=model_gate.AHEAD, work=early))
        got = []
        real = threading.Thread(target=lambda: got.append(places.acquire(timeout=3)))
        real.start()
        until(lambda: early.stop)
        places.release(work=early)              # what a stopped request does
        real.join(3)
        self.assertEqual(got, [True])

    def test_early_work_a_caller_now_waits_for_is_not_pushed_aside(self):
        places, early = model_gate.Places(1), model_gate.Job()
        places.acquire(priority=model_gate.AHEAD, work=early)
        places.keep(early)
        self.assertFalse(places.acquire(timeout=0.05))
        self.assertFalse(early.stop)

    def test_early_work_never_goes_before_a_caller(self):
        places, order = model_gate.Places(1), []
        places.acquire()

        def wait(name, **how):
            if places.acquire(timeout=3, **how):
                order.append(name)
                places.release(work=how.get("work"))
        early = threading.Thread(target=wait, args=("early",), kwargs={"priority": model_gate.AHEAD, "work": model_gate.Job()})
        early.start()
        until(lambda: places.queued() == 1)
        real = threading.Thread(target=wait, args=("caller",))
        real.start()
        until(lambda: places.queued() == 2)
        places.release()
        early.join(3), real.join(3)
        self.assertEqual(order, ["caller", "early"])


FULL = ("Dr Neha Shah in Ophthalmology can see you on Friday December 25 at 9:30 AM. I also have 10:45 AM and 11:30 AM. "
        "Shall I book the first one?")


class ShorterOffers(unittest.TestCase):
    def test_the_first_offer_names_the_doctor_and_later_ones_need_not(self):
        self.assertIn("Dr Neha Shah", voice.said_before(FULL, "Caller: an eye doctor please"))
        self.assertIn("Dr Neha Shah", voice.said_before(FULL, "You: We have Dr Neha Shah and Dr Arjun Mehta."))
        again = voice.said_before(FULL, "You: Dr Neha Shah can see you tomorrow at 10:00 AM. Shall I book that?\nCaller: another day")
        self.assertNotIn("Dr", again)
        for fact in ("Friday December 25", "9:30 AM", "10:45 AM", "11:30 AM"):
            self.assertIn(fact, again)

    def test_another_doctor_is_always_named(self):
        talk = "You: Dr Arjun Mehta can see you tomorrow at 10:00 AM. Shall I book that?"
        self.assertIn("Dr Neha Shah", voice.said_before(FULL, talk))


if __name__ == "__main__":
    unittest.main()
