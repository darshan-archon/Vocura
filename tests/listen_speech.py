"""Export the 72 public evaluation inputs for private noncommercial listening."""
import wave

from check_indian_speech import CACHE, cases


def main():
    root = CACHE / "listening"
    for case, pcm in cases():
        language = case["id"].split("-")[0]
        folder = root / {"en":"Indian English", "hi":"Hindi", "mix":"Hinglish"}[language]
        folder.mkdir(parents=True, exist_ok=True)
        destination = folder / (case["id"] + ".wav")
        if destination.exists():
            with wave.open(str(destination),"rb") as audio:
                if audio.readframes(audio.getnframes()) != pcm:
                    raise ValueError(f"Existing file differs from fixture: {destination.name}")
            continue
        with destination.open("xb") as file, wave.open(file, "wb") as audio:
            audio.setparams((1,2,16000,0,"NONE","NONE"))
            audio.writeframes(pcm)
    print(root)


if __name__ == "__main__":
    main()
