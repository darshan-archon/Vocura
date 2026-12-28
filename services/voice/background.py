"""Keeps the people around a caller out of the call.

In a waiting room the recogniser hears the television and the next family too. It took their talk for the caller still
speaking, so the caller's own question was never answered: eighteen seconds passed on a test call with four people
talking in the background, and then the caller hung up.

The nearest voice is the loudest one. This follows the level of the room between the caller's words and lets through only
what stands clearly above it. In a quiet room every word stands above it, so all of them pass. It has no idea what is
being said, sends nothing anywhere and adds no delay.

A voice as faint as the talk around it does not stand above the room, so it was held back without a word. A crowd alone
puts at most 10 of a second's 100 steps clearly above its own level, such a voice more than 20. When that happens twice
within three seconds the filter opens for a while, and the call asks "Can you hear me?" (worker.faint_voice): somebody who
answers is heard, and when nobody does, staff are asked to help. In a quiet room a weak voice always passes.

What it cannot do: tell a television from a caller before the caller has spoken, or hold back a person who is nearly as
loud as the caller. The listener for urgent sounds (acoustics.py) has its own copy of the sound, without this.
"""
from __future__ import annotations

from collections import deque

import numpy as np
from livekit import rtc

STEP = 0.010            # seconds measured at a time
BLOCK, SOONER = 100, 30  # steps: one reading of the room a second, and the first one after 0.3 s
MEMORY = 3              # readings: the quietest second of the last three is the room
ABOVE_ROOM = 6.0        # dB a sound must stand above the talk in the room
STEADY = 1.5            # dB between the loud and the soft parts of a second: less than this is a fan or an engine, not people
ABOVE_STEADY = 2.5      # dB: a steady noise says nothing, so a soft voice only just above it is let through
IN_A_CROWD = 7.0        # dB: but whatever comes this close to the caller's own level always passes
ONE_OTHER = 14.0        # dB: the same with no crowd around, when the softer voice may be the patient taking the phone
ONE_VOICE = 11.0        # dB between the loud and the soft parts of a second: one near voice has gaps, a crowd fills them
AUDIBLE_ROOM = -55.0    # dBFS: a room quieter than this is left alone
HOLD = 28               # steps kept open after the last loud one: the soft end of a word, the gap between two
FAINT, MISSED = 3.0, 16  # dB above the room, and steps in a second: somebody is speaking and is being held back
OPEN, REST = 1500, 3000  # steps the filter then stays open for, and before it may do that again
FADE = 0.010            # seconds to open or close, so nothing clicks


class NearestVoice(rtc.FrameProcessor):
    def __init__(self, on_faint=None):
        self._enabled = True
        self.on_faint = on_faint
        self.steps, self.opened, self.missed, self.recent = 0, -REST, 0, deque(maxlen=3)
        self.block, self.readings, self.crowd = [], deque(maxlen=MEMORY), deque(maxlen=10)
        self.room, self.voice, self.power, self.hold, self.gain = -90.0, None, 0.0, 0, 0.0
        self.steady = False     # the room's noise is even: no words in it to keep out

    @property
    def enabled(self):
        return self._enabled

    @enabled.setter
    def enabled(self, value):
        self._enabled = value

    def _close(self):
        pass

    def threshold(self):
        """dBFS a sound has to reach, or None when the room is quiet enough to leave alone."""
        if self.room < AUDIBLE_ROOM:
            return None
        limit = self.room + (ABOVE_STEADY if self.steady else ABOVE_ROOM)
        return limit if self.voice is None else min(limit, self.voice - (IN_A_CROWD if any(self.crowd) else ONE_OTHER))

    def read(self):
        """What the last second says about the room and about the caller."""
        soft, most, loud = (float(x) for x in np.percentile(self.block, (20, 80, 90)))
        self.block = []
        near = loud - soft >= ONE_VOICE
        self.crowd.append(not near and most >= AUDIBLE_ROOM)
        self.readings.append((most, loud - soft < STEADY))
        if near and most >= self.room + ABOVE_ROOM / 2:
            # a voice near the phone. It may be a softer person than before, so the level follows downwards too
            self.voice = loud if self.voice is None or loud > self.voice else self.voice + (loud - self.voice) * 0.5
        self.room, self.steady = min(self.readings)
        self.recent.append(self.missed >= MISSED)
        self.missed = 0
        if sum(self.recent) >= 2 and self.steps - self.opened >= REST:
            self.opened = self.steps
            self.recent.clear()
            if self.on_faint:
                self.on_faint()

    def hear(self, power):
        """One step's mean power (0 to 1). True when it is let through."""
        self.power += (power - self.power) * 0.45                       # about 20 ms: a click is not a voice
        level = 10 * np.log10(self.power + 1e-9)
        self.steps += 1
        self.block.append(level)
        if len(self.block) >= (BLOCK if self.readings else SOONER):
            self.read()
        if not self.readings:
            return False        # the first 0.3 s of a call: half a word of the room's talk came through here as "Dr Neha"
        limit = self.threshold()
        if limit is None or level >= limit:
            self.hold = HOLD
            return True
        self.hold -= 1
        self.missed += self.hold <= 0 and level >= self.room + FAINT
        return self.hold > 0 or self.steps - self.opened < OPEN

    def _process(self, frame):
        if not self._enabled:
            return frame
        pcm = np.frombuffer(frame.data, dtype=np.int16).reshape(-1, frame.num_channels)
        step = max(1, int(frame.sample_rate * STEP))
        fade = 1 / max(1, int(frame.sample_rate * FADE))
        gains = np.ones(len(pcm), dtype=np.float32)
        for start in range(0, len(pcm), step):
            part = pcm[start:start + step].astype(np.float32) / 32768
            target = 1.0 if self.hear(float(np.mean(part * part))) else 0.0
            ramp = self.gain + np.sign(target - self.gain) * fade * np.arange(1, len(part) + 1)
            gains[start:start + step] = np.clip(ramp, 0, 1) if target != self.gain else target
            self.gain = float(gains[min(start + step, len(pcm)) - 1])
        if gains.min() == 1.0:
            return frame
        out = (pcm * gains[:, None]).astype(np.int16)
        return rtc.AudioFrame(data=out.tobytes(), sample_rate=frame.sample_rate, num_channels=frame.num_channels,
                              samples_per_channel=frame.samples_per_channel)
