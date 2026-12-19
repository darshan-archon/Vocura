"""Optional CPU recognizer for longer, public Hindi-selected utterances."""
import hashlib
import logging
import re


URL = ("https://huggingface.co/addyo07/nemotron-3.5-0.6b-hinglish/resolve/"
       "8b1551880be47ea6f91fe79c0028d0a0d65b1a59/model/onnx")
CHECKSUMS = {
    "tokens.txt": "729cc103155bafa785f9cd45746cd41cabe97eab7182fc04d594129587958f8a",
    "encoder.int8.onnx": "6b7ff9126913652c19a52efb986e608dabd6c7befb83efb0867d13ebeb073c43",
    "decoder.int8.onnx": "adc5e8b5e801eb84b6b84db421ff47bbcaaf6fee9f2084723494e8afeb751b61",
    "joiner.int8.onnx": "6f902ab82d16ce6be454f98ef332fad19452d5333d7b9c5371485ba5fa0c324f",
}

# Do not replace a potential warning, denial, request for staff or a
# transactional phrase heard on the existing Hindi path. Only the server
# may decide urgency or execute a workflow.
KEEP = re.compile(
    r"सां?स|साँस|श्वास|ब्रीद|दम घुट|छाती|सीने|चेस्ट|बेहोश|खून|ब्लीड|दौरा|दौरे|झटके|लकवा|"
    r"स्ट्रोक|होश|गिर ग|उठ नहीं|मरना|आत्महत्या|अचानक|तेज़?|बहुत दर्द|सूज|इमरज|अर्जेंट|"
    r"आपात|तुरंत|नर्स|स्टाफ|कर्मचारी|इंसान|मदद|प्रॉब्लम|दिक्कत|तकलीफ|"
    r"नहीं|नही |मत |रद्द|कैंसल|पुष्टि|कन्फर्म|कंफर्म|ओटीपी|मोबाइल|नंबर|जन्म|\d")
COMMAND = re.compile(r"\b(?:yes|confirm|cancel|reschedule|otp|pin|no|not|don't)\b|पुष्टि|कैंसल|रद्द|\d", re.I)


class MixedSpeech:
    def __init__(self, root):
        import sherpa_onnx
        for name, expected in CHECKSUMS.items():
            with (root / name).open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() != expected:
                    raise ValueError("Unexpected Hinglish model checksum")
        self.model = sherpa_onnx.OnlineRecognizer.from_transducer(
            encoder=str(root / "encoder.int8.onnx"), decoder=str(root / "decoder.int8.onnx"),
            joiner=str(root / "joiner.int8.onnx"), tokens=str(root / "tokens.txt"),
            num_threads=2, provider="cpu", decoding_method="greedy_search")

    def transcribe(self, audio):
        # One stream per utterance. Supply decoder lookahead *after*
        # endpointing without asking the patient to wait through silence.
        import numpy as np
        stream = self.model.create_stream()
        stream.accept_waveform(16000, np.pad(audio, (0, 25600)))
        stream.input_finished()
        while self.model.is_ready(stream):
            self.model.decode_stream(stream)
        return self.model.get_result(stream).strip()


def public_reading(model, audio, original):
    """None resumes ordinary language detection. Never use for verification."""
    if not original or KEEP.search(original):
        return None
    try:
        text = model.transcribe(audio)
    except Exception as exc:
        logging.warning("Hinglish decode unavailable (%s)", type(exc).__name__)
        return None
    if not text or len(text.split()) < 3 or len(text) > 3000 or COMMAND.search(text):
        return None
    # Some transducer outputs include non-speech tokens. Never speak or
    # execute those. A truncated fragment needs the usual second reading.
    if "<" in text or len(text.replace(" ", "")) * 2 < len(original.replace(" ", "")):
        return None
    return text
