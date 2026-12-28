"""Danger words that are denied or long past do not ring; everything that might be happening now still does."""
from unittest import TestCase, main as run

import not_now
from main import DENIAL, handoff_reason, normalize_turn, rings


def alarm(said):
    """Whether the fixed rules ring for `said`, the way main.reply_for asks them."""
    def heard(text):
        words = DENIAL.sub(" ", normalize_turn(text))
        return rings(words, handoff_reason(words))
    if not heard(said):
        return False
    left = not_now.set_aside(said)
    return left is None or heard(left)


CALM = ["she isn't having a seizure, she just has a rash", "there's no bleeding and no chest pain, it's a routine check",
        "my mother had a heart attack five years ago, she needs a check up", "I had seizures when I was young", "he has never had a stroke",
        "दो साल पहले हार्ट अटैक आया था, चेकअप कराना है", "my wife had bleeding in 2021, we want a follow up", "उन्हें कोई दौरा नहीं पड़ा",
        "he had a stroke in 2020 and needs physiotherapy", "she is not bleeding", "पापा को तीन साल पहले लकवा हुआ था"]
REAL = ["he isn't talking and has chest pain", "he had chest pain last night and now it is back", "no I said chest pain",
        "he didn't wake up, he is unconscious", "she had a stroke ten minutes ago", "she had a seizure last year and today she had one again",
        "I'm not joking he is having a stroke", "he has chest pain, no fever", "not only bleeding, he is unconscious", "सीने में दर्द है, बुखार नहीं है",
        "पिछले साल दौरा पड़ा था, आज फिर पड़ा है", "no not bleeding, collapsed", "my father had a stroke, one year ago he was fine",
        "he had a stroke last month and cannot move his arm today", "he had a stroke last year and he is confused", "not a stroke, he collapsed",
        "it was not a stroke, he is unconscious", "he does not have a fever, he has seizures", "I don't want him to have a stroke",
        "बेहोश नहीं है पर छाती में दर्द है", "तीन साल पहले लकवा हुआ था, आज बोल नहीं पा रहे"]


class NotNow(TestCase):
    def test_denied_or_long_ago_does_not_ring(self):
        for said in CALM:
            self.assertFalse(alarm(said), said)

    def test_what_may_be_happening_still_rings(self):
        for said in REAL:
            self.assertTrue(alarm(said), said)

    def test_never_set_aside(self):
        """Self-harm, poison, tablets, somebody who does not breathe, and a question about what might happen."""
        for said in ("he isn't suicidal", "he is not breathing", "she is not waking up", "I did not swallow the poison", "what if he has a stroke?"):
            self.assertIsNone(not_now.set_aside(said), said)


if __name__ == "__main__":
    run()
