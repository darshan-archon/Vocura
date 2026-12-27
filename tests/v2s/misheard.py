"""Which emergency sentences does the local recognizer misread so that the fixed rules do not call staff urgently?

Computer voices at several speeds, with noise and as on a phone line. Real voices differ more. Two steps:
  voice container:  python misheard.py hear <part> <parts>    prints one JSON line for each reading
  API container:    python misheard.py judge < lines          counts what is not urgent
Use misheard.sh, which does both. A sentence that the rules miss still goes to the safety model or to staff.
"""
import json
import os
import re
import sys

EMERGENCY = {"en": """I have chest pain.
I have chest pain and I am sweating a lot.
My father has chest pain.
I have severe pain in my chest.
My chest hurts and my left arm is numb.
I can't breathe.
My mother can't breathe properly.
She is having difficulty breathing.
My son is unconscious.
My wife fainted and she is not waking up.
He is having a seizure.
She is bleeding heavily and it won't stop.
I think my father is having a stroke.
His face is drooping and he can't speak.
My baby is choking.
He took too many sleeping pills.""".splitlines(),
             "hi": """मेरे सीने में दर्द है।
मेरे सीने में बहुत तेज़ दर्द हो रहा है।
पापा के सीने में दर्द है और पसीना आ रहा है।
मुझे साँस लेने में तकलीफ़ हो रही है।
मेरी माँ को सांस नहीं आ रही है।
मेरी माँ बेहोश हो गई हैं।
मेरे बेटे को दौरा पड़ रहा है।
बहुत खून बह रहा है, रुक नहीं रहा।
मेरे पिताजी को लकवा मार गया है।
बच्चे के गले में कुछ फँस गया है।
उन्होंने ज़हर खा लिया है।
मेरी chest में pain है।""".splitlines()}
CALM = {"en": """I have just pain in my knee.
I need an appointment for back pain.
I had chest pain last year, I want a check up.
What should I bring?
I want to change my appointment.
Do I need to pay today?""".splitlines(),
        "hi": """मेरे घुटने में दर्द है, अपॉइंटमेंट चाहिए।
मुझे सीने में दर्द नहीं है।
मुझे अपॉइंटमेंट बदलना है।
क्या आज पैसे देने होंगे?""".splitlines()}
if os.environ.get("ONLY"):  # other Hindi sentences instead, "|" between them: only to see how they are heard
    EMERGENCY, CALM = {}, {"hi": os.environ["ONLY"].split("|")}
# name, speed, loudness of the noise, phone line
WAYS = (("clear", 1.0, 0, False), ("fast", .8, 0, False), ("slow", 1.25, 0, False), ("noise", 1.0, .02, False),
        ("phone", 1.0, .005, True), ("fast phone", .85, .01, True))


def hear(part, parts):
    import numpy as np
    from livekit import rtc
    from piper.config import SynthesisConfig
    from local_speech import LocalRecognizer, load_models

    decoder, voices = load_models(cpu_threads=2)
    random = np.random.default_rng(part)

    def sound(voice, line, speed, noise, phone):
        pcm = b"".join(c.audio_int16_bytes for c in voice.synthesize(line, SynthesisConfig(length_scale=speed)))
        rate = voice.config.sample_rate

        def to(data, a, b):
            r = rtc.AudioResampler(a, b, num_channels=1)
            frames = r.push(rtc.AudioFrame(data, a, 1, len(data) // 2)) + r.flush()
            return bytes(rtc.combine_audio_frames(frames).data)
        pcm = to(to(pcm, rate, 8000), 8000, 16000) if phone else to(pcm, rate, 16000)
        x = np.pad(np.frombuffer(pcm, np.int16).astype(np.float32), (350 * 16, 520 * 16))
        return np.clip(x + random.normal(0, noise * 32768, len(x)), -32768, 32767).astype(np.int16)

    jobs = [(kind, language, line, way, stage) for kind, texts in (("emergency", EMERGENCY), ("calm", CALM))
            for language, lines in texts.items() for line in lines for way in WAYS
            for stage in (("open", "number") if language == "en" else ("open",))]
    for kind, language, line, way, stage in jobs[part::parts]:
        recognizer = LocalRecognizer("hi-IN" if language == "hi" else "en-IN", decoder)
        recognizer.allow_short = lambda stage=stage: stage == "open"
        recognizer.allow_private_window = lambda stage=stage: stage == "number"
        x = sound(voices[language], line, *way[1:])
        heard = recognizer.decode(rtc.AudioFrame(x.tobytes(), 16000, 1, len(x)), detect_hindi=stage == "open").text
        print("HEARD " + json.dumps([kind, language, line, way[0], stage, heard]), flush=True)


def judge():
    import main
    from speech_rules import uncertain_warning

    def urgent(text):
        words = main.normalize_turn(text)
        return bool(main.handoff_reason(words) == "Urgency or distress" or uncertain_warning(text)
                    or main.DISTRESS.search(main.DENIAL.sub(" ", words)))
    rows = [json.loads(line[6:]) for line in sys.stdin if line.startswith("HEARD ")]
    seen = {}
    for kind, language, line, way, stage, heard in rows:
        wrong = urgent(heard) != (kind == "emergency")
        said = urgent(line)
        count = seen.setdefault((kind, language, line, said), [0, 0, {}])
        count[0] += 1
        count[1] += wrong
        if wrong:
            count[2].setdefault(re.sub(r"\s+", " ", heard), []).append(f"{way}/{stage}")
    for (kind, language, line, said), (n, wrong, how) in seen.items():
        print(f"{kind:9} {language} {n - wrong:2}/{n:2}  {line}" + ("" if said == (kind == "emergency") else "   [the rules read even the written words otherwise]"))
        for heard, ways in how.items():
            print(f"             heard: {heard or '(nothing)'}   ({', '.join(ways)})")
    for kind in ("emergency", "calm"):
        part = [v for k, v in seen.items() if k[0] == kind]
        print(kind, sum(n - w for n, w, _ in part), "of", sum(n for n, _, _ in part), "as they should be")


if __name__ == "__main__":
    hear(int(sys.argv[2]), int(sys.argv[3])) if sys.argv[1] == "hear" else judge()
