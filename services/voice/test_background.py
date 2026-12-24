"""The caller is heard over the people around them, and on a quiet call every word is kept."""
import unittest

import numpy as np
from livekit import rtc

import background

RATE = 16000


def tone(seconds, level, seed=0, rate=4.0, start=0.0):
    """Speech-like noise: syllables four times a second, at an rms level in dBFS."""
    n = int(seconds * RATE)
    t = np.arange(n) / RATE
    x = np.random.default_rng(seed).standard_normal(n) * (0.15 + np.clip(np.sin(2 * np.pi * rate * t + start), 0, 1))
    return x / np.sqrt(np.mean(x * x)) * 10 ** (level / 20)


def crowd(seconds, level):
    """Five people talking out of step, so their pauses are filled by the others."""
    x = sum(tone(seconds, level, 10 + i, 3.3 + 0.37 * i, 1.3 * i) for i in range(5))
    return x / np.sqrt(np.mean(x * x)) * 10 ** (level / 20)


def through(signal, gate=None, chunk=800):
    gate = gate or background.NearestVoice()
    pcm = (np.clip(signal, -1, 1) * 32767).astype(np.int16)
    out = []
    for i in range(0, len(pcm), chunk):
        part = pcm[i:i + chunk]
        frame = gate._process(rtc.AudioFrame(data=part.tobytes(), sample_rate=RATE, num_channels=1, samples_per_channel=len(part)))
        out.append(np.frombuffer(frame.data, np.int16))
    return pcm, np.concatenate(out)


def share(pcm, out, start, end):
    a, b = int(start * RATE), int(end * RATE)
    return float(np.sum(np.abs(out[a:b].astype(float))) / np.sum(np.abs(pcm[a:b].astype(float))))


class NearestVoice(unittest.TestCase):
    def call(self, room, *voices, seconds=20):
        """`voices` are (start, length, level); the rest of the time only the room is heard."""
        x = crowd(seconds, room) if room else np.random.default_rng(2).standard_normal(seconds * RATE) * 1e-4
        for start, length, level in voices:
            a = int(start * RATE)
            y = tone(length, level, 3)
            x[a:a + len(y)] += y
        return x

    def test_every_word_of_a_quiet_call_is_kept(self):
        pcm, out = through(self.call(None, (3, 2, -22), (8, 2, -40), (14, 2, -30)))
        for start in (3, 8, 14):
            self.assertGreater(share(pcm, out, start, start + 2), .999)

    def test_a_soft_voice_over_a_fan_is_kept(self):
        seconds = 20
        x = np.random.default_rng(4).standard_normal(seconds * RATE) * 10 ** (-40 / 20)     # a fan: loud, but even
        for start in (4, 12):
            x[start * RATE:(start + 2) * RATE] += tone(2, -36, 3)
        pcm, out = through(x)
        self.assertGreater(share(pcm, out, 4, 6), .9)
        self.assertGreater(share(pcm, out, 12, 14), .9)
        self.assertLess(share(pcm, out, 8, 11), .05)

    def test_people_behind_the_caller_are_held_back_and_the_caller_is_not(self):
        pcm, out = through(self.call(-37, (4, 2, -22), (12, 2, -22)))
        self.assertGreater(share(pcm, out, 4, 6), .95)
        self.assertGreater(share(pcm, out, 12, 14), .95)
        self.assertLess(share(pcm, out, 7, 11.8), .1)
        self.assertLess(share(pcm, out, 15, 20), .1)

    def test_a_weaker_voice_on_the_same_phone_is_still_heard(self):
        # the daughter speaks, then holds the phone to her father, who is much softer
        pcm, out = through(self.call(-45, (4, 3, -20), (9, 3, -30)))
        self.assertGreater(share(pcm, out, 9, 12), .85)

    def test_a_room_that_was_noisy_before_the_first_word(self):
        pcm, out = through(self.call(-37, (12, 2, -22)))
        self.assertLess(share(pcm, out, 1.5, 11.8), .1)         # or it would talk over the greeting
        self.assertGreater(share(pcm, out, 12, 14), .95)

    def test_a_room_that_gets_loud_in_the_middle_of_the_call(self):
        x = self.call(None, (4, 2, -22))
        x[8 * RATE:] = self.call(-37, (3, 2, -22), seconds=12)
        pcm, out = through(x)
        self.assertGreater(share(pcm, out, 11, 13), .95)
        self.assertLess(share(pcm, out, 13.5, 20), .1)

    def test_a_voice_as_faint_as_the_talk_around_it_is_noticed_and_let_in(self):
        for room, faint in ((-40, -40), (-50, -50), (-40, -38)):
            asked = []
            gate = background.NearestVoice(lambda: asked.append(gate.steps))
            pcm, out = through(self.call(room, (6, 4, faint), (13, 4, faint)), gate)
            self.assertEqual(len(asked), 1, (room, faint))      # once: not again within half a minute
            self.assertLess(asked[0], 1000)
            self.assertGreater(share(pcm, out, 13, 17), .99)    # what they say after "Can you hear me?" is heard

    def test_talk_in_the_room_alone_is_not_a_faint_caller(self):
        for level in (-30, -37, -45, -50):
            asked = []
            through(crowd(40, level), background.NearestVoice(lambda: asked.append(1)))
            through(tone(40, level, 5, 3.7) + tone(40, level, 6, 4.4, 2), background.NearestVoice(lambda: asked.append(2)))
            self.assertEqual(asked, [], level)

    def test_a_caller_who_is_heard_is_not_asked(self):
        asked = []
        through(self.call(-37, (4, 2, -22), (12, 2, -22)), background.NearestVoice(lambda: asked.append(1)))
        through(self.call(None, (3, 2, -50), (9, 3, -58)), background.NearestVoice(lambda: asked.append(1)))
        self.assertEqual(asked, [])

    def test_a_long_answer_is_not_cut(self):
        pcm, out = through(self.call(-40, (3, 14, -22)))
        self.assertGreater(share(pcm, out, 3, 17), .95)

    def test_it_settles_again_when_the_room_gets_quiet(self):
        gate = background.NearestVoice()
        through(self.call(-37, (4, 2, -22)), gate)
        through(self.call(None, seconds=12), gate)
        pcm, out = through(self.call(None, (2, 2, -45), seconds=6), gate)
        self.assertGreater(share(pcm, out, 2, 4), .95)

    def test_frames_of_any_size_come_back_the_same_size(self):
        x = self.call(-37, (4, 2, -22))
        for chunk in (160, 441, 960, 2400):
            pcm, out = through(x, chunk=chunk)
            self.assertEqual(len(pcm), len(out))


if __name__ == "__main__":
    unittest.main()
