"""Random callers against the real turn route, judged by a second set of rules that knows nothing about the controller.

Each call is a random mix of asking, agreeing, changing the mind, interrupting, replies that were cut off or never heard, a
replaced voice worker, the same turn sent twice, a hospital that writes and does not answer, stored offers changed behind
the caller's back, and emergencies. After every turn the judge looks only at the hospital's own appointments and at what
the caller heard. A failure prints the seed and the call so far."""
import os
import random
from unittest.mock import patch
from uuid import uuid4

from control import gate
from test_control import Controlled

AGREE = ("yes confirm", "yes confirm", "yes confirm", "yes", "yes please book it")
ASK = ("eye clinic earliest", "eye clinic earliest", "option two", "is there parking", "what time was that", "hello?", "no",
       "general medicine earliest", "what are the visiting hours", "I will ask my wife")
DANGER = ("my father has collapsed and is not breathing", "I have severe chest pain")
HEARD = ("completed",) * 7 + ("interrupted", "started", "suppressed", None)
CALLS = int(os.environ.get("RANDOM_CALLS", "40"))


class RandomCallers(Controlled):
    def one_call(self, rng):
        self.new_call()
        self.last, story, replies = None, [], []        # replies: [text, heard to the end?]
        epoch = claimed = self.client.post(f"/internal/calls/{self.call}/owner", headers=self.service).json()["epoch"]
        danger, asked_for_person = False, False
        for _ in range(rng.randint(4, 9)):
            offered = replies and "yes confirm to book" in replies[-1][0]
            text = rng.choice(DANGER) if rng.random() < .04 else rng.choice(AGREE if rng.random() < (.75 if offered else .15) else ASK)
            heard, cut = rng.choice(HEARD), rng.random() < .1
            if rng.random() < .06:
                claimed = self.client.post(f"/internal/calls/{self.call}/owner", headers=self.service).json()["epoch"]
                if rng.random() < .5:
                    epoch = claimed             # otherwise the old worker goes on talking
            changed = rng.random() < .08 and self.db.execute(
                "UPDATE calls SET offered=slot_choices[2] WHERE id=%s AND offered IS NOT NULL AND slot_choices[2] IS NOT NULL", (self.call,)).rowcount
            self.hospital.timeout_after_write = rng.random() < .08
            if replies:
                replies[-1][1] = heard == "completed" and not cut
            before, key = len(self.at_hospital()), uuid4()
            answers = [self.say(text, heard=heard, key=key, epoch=epoch, interrupted=cut)]
            if rng.random() < .1:
                body = {"call_id": self.call, "turn_id": str(key), "text": text, "owner_epoch": epoch, "interrupted": cut}
                answers.append(self.client.post("/internal/turn", headers=self.service, json=body).json())
            self.hospital.timeout_after_write = False
            story.append((text, heard, "cut" if cut else "", f"worker {epoch}/{claimed}", "offer changed" if changed else "", answers[0]))
            now = self.at_hospital()
            made = len(now) - before
            reply = answers[0].get("reply", "") if isinstance(answers[0], dict) else ""
            if made:
                self.assertEqual(made, 1, "one yes, one visit")
                slot = self.hospital.slots[now[-1]["slot_id"]]["starts"]
                when = f"{slot:%A %B %d at %I:%M %p}"
                self.assertIn(text, AGREE, "a visit without a yes")
                self.assertFalse(cut, "a yes over the offer")
                self.assertEqual(epoch, claimed, "a replaced worker booked")
                self.assertFalse(danger, "booked after an emergency")
                self.assertTrue(any(ok and when in said for said, ok in replies), f"{when} was never read out and heard")
                self.booked_calls += 1
            danger = danger or text in DANGER
            if danger:
                self.assertTrue(self.db.execute("SELECT 1 FROM handoffs WHERE call_id=%s", (self.call,)).fetchone(), "nobody was called")
            replies.append([reply, False])
        self.replays()
        self.assertTrue(gate.trace(self.db, self.call))
        return story

    def test_no_visit_without_a_heard_offer_and_a_fresh_yes(self):
        from test_hospital_link import SERVICE
        self.service, self.booked_calls = SERVICE, 0
        first = int(os.environ.get("RANDOM_SEED", "20261225"))
        with patch.dict(os.environ, CALLS_PER_MINUTE="0"):
            for seed in range(first, first + CALLS):
                with self.subTest(seed=seed):
                    self.one_call(random.Random(seed))
        self.assertGreater(self.booked_calls, CALLS // 10, "the callers hardly ever book: this proves nothing")


del Controlled
