"""Count prompts on the same human recordings, independent of transcription."""
from collections import Counter
import json
from pathlib import Path

from acoustics import Classifier, Pattern, WINDOW, HOP
from check_acoustics import telephone
from providers import model_directory
from score_speech import read_pcm


def check(model, audio):
    seen = set()
    pattern = Pattern()
    for pos in range(0, len(audio)-WINDOW*2+1, HOP*2):
        scores, db = model.measure(audio[pos:pos+WINDOW*2])
        cue = pattern.sample(scores, db, pos/32000)
        if cue:
            seen.add(cue)
    return seen


if __name__ == "__main__":
    root = Path("/sample")
    model = Classifier(model_directory() / "yamnet.tflite")
    for key in ("hi", "mix"):
        cases = json.loads((root / (key+".json")).read_text(encoding="utf-8"))
        summary = {"original": Counter(), "mulaw": Counter()}
        for entry in cases:
            pcm = read_pcm(root / (entry["id"] + ".audio"))
            for name, data in (("original",pcm), ("mulaw",telephone(pcm))):
                summary[name]["clips"] += 1
                cues = check(model, data)
                summary[name]["prompted"] += bool(cues)
                summary[name].update(cues)
        print(json.dumps({"set": key, **summary}), flush=True)
