from unittest.mock import Mock

import model_memory
from test_escalation import ReceptionApiCase


class ModelMemoryTests(ReceptionApiCase):
    def ask(self, text, answer, purpose="intent"):
        model = Mock(return_value=answer)
        got = model_memory.ask(self.db, purpose, text, model)
        return got, model.call_count, model_memory.decided.get()

    def test_staff_is_never_reused_even_after_repeated_agreement(self):
        self.assertEqual(self.ask("I feel odd", "staff"), ("staff", 1, "model"))
        for label in ("staff", "other", "other", "other", "staff"):
            self.assertEqual(self.ask("i feel odd!", label), (label, 1, "model"))
        self.assertEqual(model_memory.summary(self.db), {"ready": 0, "used": 0, "unsure": 1})

    def test_plans_are_local_to_one_turn_even_after_two_agreeing_answers(self):
        for expected in ("book", "book", "cancel"):
            result, calls, _ = self.ask("the second one", expected, "plan")
            self.assertEqual((result, calls), (expected, 1))
        self.assertEqual(self.db.execute("SELECT count(*) FROM model_memory WHERE purpose='plan'").fetchone()[0], 0)

    def test_dispatch_limit_is_shared_with_background_threads(self):
        from concurrent.futures import ThreadPoolExecutor
        import model_gate
        def reserve(screen):
            try:
                budget.reserve(screen)
                return True
            except model_gate.Busy:
                return False
        with ThreadPoolExecutor(5) as pool:
            for _ in range(100):
                budget = model_gate.TurnAllowance()
                self.assertEqual(sum(pool.map(reserve, [False]*8)), 2)
                self.assertTrue(reserve(True))
                self.assertFalse(reserve(True))

    def test_pre_upgrade_warning_does_not_replay(self):
        self.ask("I am new here", "staff")
        self.db.execute("UPDATE model_memory SET agreed=10, conflicted=false")
        self.assertEqual(model_memory.summary(self.db)["ready"], 0)
        self.assertEqual(self.ask("I am new here", "other"), ("other", 1, "model"))
        self.assertEqual(model_memory.summary(self.db)["unsure"], 1)

    def test_other_answers_need_the_model_to_agree_twice(self):
        self.assertEqual(self.ask("What are your timings?", "other"), ("other", 1, "model"))
        self.assertEqual(self.ask("what are your timings", "other"), ("other", 1, "model"))
        self.assertEqual(self.ask("WHAT are your timings ?", "other"), ("other", 0, "memory"))
        self.assertEqual(model_memory.summary(self.db), {"ready": 1, "used": 1, "unsure": 0})

    def test_a_disagreement_is_never_reused(self):
        self.ask("is the doctor in", "other")
        self.ask("is the doctor in", "book")
        for _ in range(3):
            self.assertEqual(self.ask("is the doctor in", "other")[1], 1)
        self.assertEqual(model_memory.summary(self.db)["unsure"], 1)

    def test_nothing_the_caller_said_is_stored(self):
        self.ask("my name is Asha and my number is 9845012345", "other")
        row = self.db.execute("SELECT purpose, key, answer::text FROM model_memory").fetchone()
        self.assertEqual(len(row[1]), 64)
        self.assertNotIn("Asha", repr(row))
        self.assertNotIn("9845", repr(row))

    def test_passage_picks_are_keyed_by_the_evidence(self):
        evidence = [["HOSP-GUIDE", 2, "Parking"]]
        model_memory.ask(self.db, "passage", "where can I park", lambda: 1, evidence)
        model_memory.ask(self.db, "passage", "where can I park", lambda: 1, evidence)
        self.assertEqual(model_memory.ask(self.db, "passage", "where can I park", Mock(side_effect=AssertionError), evidence), 1)
        changed = [["HOSP-GUIDE", 3, "Parking"]]  # a new version of the guide is a new question
        self.assertEqual(model_memory.ask(self.db, "passage", "where can I park", lambda: 0, changed), 0)

    def test_a_turn_records_how_it_was_decided_and_skips_the_model_once_learned(self):
        text = "I would like some information please"
        for expected in (1, 2, 2):
            self.turn(text)
            self.assertEqual(self.intent.call_count, expected)
        decided = [row[0] for row in self.db.execute(
            "SELECT decided_by FROM turns WHERE call_id=%s ORDER BY at", (self.call,))]
        self.assertEqual(decided, ["model", "model", "memory"])
