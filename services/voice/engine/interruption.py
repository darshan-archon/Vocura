"""Decides which words become a caller turn, and whether the caller had really heard the latest reply when they began.

LiveKit stops playback after 0.32 s of speech (worker.py). There is no list of acknowledgements ("yes" and "hmm"
interrupt too) and no transcript-based echo filter (echo is left to the browser's cancellation).
"""
from typing import NamedTuple


class Turn(NamedTuple):
    utterance_id: str
    text: str
    interrupted: bool  # speech began before the current reply had finished playing


class Utterance:
    def __init__(self, turn_id, number, reply, interrupted):
        self.id, self.number, self.reply, self.interrupted = turn_id, number, reply, interrupted
        self.closed = False


class Interruption:
    def __init__(self, playback):
        self.playback = playback
        self.utterances = {}  # recognizer id -> its latest utterance
        self.finals = set()  # (recognizer id, text) already taken

    def speech(self, utterance_id):
        """Call when speech is detected. True if this began a new utterance."""
        before = self.utterances.get(utterance_id)
        return self._open(utterance_id) is not before

    def final(self, utterance_id, text):
        """The Turn to submit, or None for an exact repeat or an empty final. Words under an id that is already
        finished are still the caller's words: they go on under a new id."""
        key = utterance_id, text
        if key in self.finals:
            return None
        utterance = self._open(utterance_id)
        self.finals.add(key)
        utterance.closed = True
        if not text.strip():
            return None
        # Judged again here: a reply may have arrived while the caller was talking, even one that has since finished.
        interrupted = (utterance.interrupted or not self.playback.heard
                       or utterance.reply is not self.playback.reply)
        self.playback.stop()
        return Turn(utterance.id, text, interrupted)

    def _open(self, utterance_id):
        # Judged at the first signal: a reply that finishes while the caller is talking was still talked over.
        utterance = self.utterances.get(utterance_id)
        if utterance is None or utterance.closed:
            number = utterance.number + 1 if utterance else 0
            turn_id = f"{utterance_id}+{number}" if number else utterance_id
            utterance = self.utterances[utterance_id] = Utterance(turn_id, number, self.playback.reply,
                                                                  not self.playback.heard)
        return utterance
