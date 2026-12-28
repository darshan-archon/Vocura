"""Optional CPU recognizer for public Hindi-selected openings."""
import hashlib
import logging
import os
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


# A count in a long narrative used to reject an entire bilingual
# transcription. Never introduce digit sequences, codes, dates, scheduling
# details or quantities tied to treatment. This is only for public openings.
SENSITIVE = re.compile(
    r"\b(?:appointments?|book\w*|schedule\w*|slots?|visits?|change|move|register\w*|reference|"
    r"patient|code|mrn|phone|mobile|number|address|id|age|dob|birth|born|date|time|am|pm|"
    r"today|tomorrow|morning|afternoon|evening|noon|tonight|at|years?|months?|weeks?|minutes?|"
    r"monday|tuesday|wednesday|thursday|friday|saturday|sunday|doctor|dr|emergency|pain|"
    r"medicine|mg|ml|tablets?|pills?|dose\w*|blood|sugar|pressure|oxygen|percent|hours?|days?)\b|"
    r"अपॉ|अपाइ|बुक|मिलना|डॉक्टर|डॉ |तारीख|बजे|वक्त|समय|कॉल|फोन|मोबाइल|नंबर|कोड|"
    r"आज|कल |सुबह|दोपहर|शाम|महीन|सप्ताह|मिनट|"
    r"पता|जन्म|उम्र|साल|स्लॉट|मरीज|दवा|दर्द|गोली|खून|ब्लड|ऑक्सीजन|बुखार|घंट|दिन|प्रतिशत", re.I)
SHORT_ACTION = re.compile(
    r"\b(?:yeah|okay|ok|sure|correct|agreed?|book|do it|go ahead|move|change|verify|one|two|"
    r"nope|yep|yup|all right|right|i do|accept|proceed|approve|"
    r"three|four|five|six|seven|eight|nine|zero|haan|nahi|nahin)\b", re.I)


def protected(text, original):
    markers = COMMAND.findall(text)
    if not markers:
        return False
    if not all(m.isdecimal() for m in markers) or len(text.split()) < 10:
        return True
    if not re.fullmatch(r"[^\d]*(?<!\S)[0-9]{1,2}(?!\S)[^\d]*", text):
        return True
    return bool(SENSITIVE.search(original) or SENSITIVE.search(text))


# Direct Hindi greetings and time requests are already complete. Preserve
# them without a second model. No consent, credentials or slot selection.
# A caller may clarify the intended operation several turns after the
# opening. Share the exact language boundary, never a fuzzy command.
_VISIT_REQUEST = (
    r"(?:(?:मुझे |मेरा |मेरी |मुझे अपनी )?(?:जनरल मेडिसि?न (?:में |का |की )?)?"
    r"अ?पॉ(?:इ?ं्?ट(?:्ट)?|इन्ट)मे{1,2}ं?ट (?:चाहि(?:ए|ये)|बुक करन[ाी] है|"
    r"र[िी] ?शेड्यूल करन[ाी] है|का समय बदलना है|की तारीख बदलनी है))"
)
DIRECT_HINDI = re.compile(_VISIT_REQUEST + "|" +
    r"(?:नमस्ते|नमस्कार|हैलो|हेलो)(?: जी| हैलो| हेलो)?|"
    r"(?:आज|कल) (?:सुबह|दोपहर|शाम)(?: में)?(?: चाहिए)?|"
    r"(?:जी )?(?:फिर से बोलिए|फिर से बताइए|दोबारा बताइए)|"
    r"मुझे (?:सांस|साँस) नहीं आ रही है|मेरे सीने में दर्द है")


# Whole public requests only. A complete Hindi reading can skip the
# language probe, never server checks, identity or confirmation.
# A read-only place question may be slower than a short reply. Keep
# its native text intact for the API, including disfluencies. This rule
# cannot supply an answer, a time, a personal detail or a tool argument.
PUBLIC_FACILITY = re.compile(
    r"(?:(?:अस्पताल|हॉस्पिटल) में )?"
    r"(?:रिसेप्शन के लिए )?"
    r"(?:(?:विज़िटर |विजिटर |गाड़ी की )?पार्किंग|फ़?(?:ॉ?ा|ॉ)र्मेसी|कैं?्?टीन|लिफ़?्ट|शौचालय|टॉयलेट|बाथरूम|दवा की दुकान)"
    r" (?:(?:की )?लोकेशन )?(?:कहाँ|कहां|किधर)(?: पर)? (?:स्थित |आती |आता )?(?:है|हैं)(?: कृपया बताइए)?|"
    r"(?:(?:(?:विज़िटर |विजिटर )?पार्किंग )?(?:का |की |के )?(?:शुल्क|चार्ज|फीस) (?:कितना|कितनी|क्या) है|"
    r"(?:फ़?ॉ?ार्मेसी|कैं?्?टीन|दवा की दुकान) का रास्ता (?:कहाँ|कहां|किधर) है|"
    r"(?:कैं?्?टीं?ग|कैन्टीन|पार्किंग|दवा की दुकान) (?:का समय )?(?:कब|कितने समय में) (?:खुलता|खुलती|बंद होता|बंद होती) है|"
    r"(?:फ़?ार्मेसी|[थह]ार्?मेसी) कितनी बजाव[ूो] रही हैं|"
    r"(?:दवा की दुकान|फ़?ार्मेसी|कैंटीन) (?:सुबह|दोपहर|शाम) से (?:कब )?तक खुलती है|"
    r"(?P<place>फ़?ॉ?ार्मेसी|[थह]ार्?मेसी|कैं?्?टीन|दवा की दुकान) "
    r"(?:(?:की बात पर (?:आप )?|के बारे में )(?P=place) )?"
    r"(?:की |के )?(?:कितनी|कितना|कितने) (?:बजे|बजा|बजाव|समय) "
    r"(?:प्राप्त |में )?(?:होती|होता|खुलती|खुलता|बंद होती|बंद होता) है)")


DIRECT_FOLLOWUP = re.compile(_VISIT_REQUEST + "|" +
    # Short, fully accounted public turns. No numbers, modifiers,
    # confirmations or free-form suffixes may use this path.
    r"(?:हेलो|हैलो|हलो|नमस्ते)(?: (?:हेलो|हैलो|हलो|नमस्ते|जी))?|"
    r"ध[ा]?न्य[वर]ा[दध] अलविदा|"
    r"(?:हैल|हैो) (?:हैलो|हेलो)|"
    r"(?:धन्यवाद |शुक्रिया )?अलवेदा|"
    # Public hours questions with an intact subject and no extra clause.
    r"(?:फार्मेसी|फ़ार्मेसी|दवा की दुकान|कैं?्?टीन|कैफेटेरिया) "
    r"(?:(?:कब|कितने बजे) (?:बंद होती|बंद होता|खुलती|खुलता) है|"
    r"कब तक (?:खुली रहती|खुला रहता) है|के खुलने का समय क्या है)|"
    r"(?:(?:प्लीज|प्लीज़) )?(?:पहला|पहले|दूसरा|दूसरे|तीसरा|तीसरे|फ़?र्सस?्ट|फ़?र्सट|सेकंड|थर्ड)"
    r"(?: वाल[ेा])? डॉक्टर(?: प्लीज| प्लीज़)?|"
    r"(?:मोबाइल|फ़?ोन) न(?:ं|म्)बर क्यों चाहि(?:ए|ये)|"
    r"(?:जी )?(?:एक बार )?(?:फिर से|दोबारा) (?:बोलिए|बताइए|बताइय|बताइये)|"
    r"रिपीट प्लीज़?|(?:धन्यवाद|शुक्रिया) अलविदा")


HINDI_CUES = frozenset("""
मुझे मेरा मेरी मेरे मैं हम आप तुम ये वह वो है हैं था थी थे क्या क्यों कैसे कहाँ कहां भी और में को का की के
नहीं हूं हूँ अच्छा हां हाँ जी ठीक तो तक से पर जब बहुत करना रहा रहे रही चाहिए जाता अभी उसमें फिर कुछ चलो
वाला वाले कल सुबह शाम दोपहर नमस्ते बताओ बताइए बुकिंग डॉक्टर अपॉइंटमेंट अपाइंटमेंट अस्पताल
""".split())

# Require some phonetic evidence before starting another CPU recognizer.
# English consonant clusters and loan sounds often appear in Indic CTC.
LOAN_SOUND = re.compile(
    r"ॉ|ै|्[टडसफथपकरल]|[टडफ]्|(?<!\S)(?:आई|आइ|आय|वट|व्हाट|वाट|द|इट|यू|यूज|"
    r"माई|वी|आईम|माय|हाउ|हू|आर|ऑफ|प्लीज|प्लीज़|थैंक|यस|हेल्प|नो|गुड|मॉर्निंग|मिस)(?!\S)")


def speech_threads():
    """Honor a one-thread worker budget across the local speech sessions."""
    return 1 if os.getenv("VOCURA_DECODER_THREADS")=="1" else 2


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
            num_threads=speech_threads(), provider="cpu", max_active_paths=4,
            decoding_method=("modified_beam_search" if os.getenv("VOCURA_MIXED_BEAM","1")=="1"
                             else "greedy_search"))

    def transcribe(self, audio):
        # One stream per utterance. Supply decoder lookahead *after*
        # endpointing without asking the patient to wait through silence.
        import numpy as np
        stream = self.model.create_stream()
        # Two fewer 560 ms encoder steps on short turns. Input already
        # includes the VAD tail. Never truncate the caller's samples.
        tail = 7680 if len(audio) < 48000 else 25600
        # Shift the streaming encoder's frame alignment by 160 ms for
        # longer mixed speech only. Feed zeros offline, never delay capture.
        lead = 2560 if len(audio) >= 48000 else 0
        stream.accept_waveform(16000, np.pad(audio, (lead, tail)))
        stream.input_finished()
        while self.model.is_ready(stream):
            self.model.decode_stream(stream)
        return self.model.get_result(stream).strip()


def public_reading(model, audio, original):
    """None resumes ordinary language detection. Never use for verification."""
    if DIRECT_HINDI.fullmatch(original):
        return original
    if not original or KEEP.search(original):
        return None
    if len(audio) < 48000:
        native = HINDI_CUES.intersection(original.split())
        if native:
            # A brief phrase can contain both languages. Preserve short
            # native replies unless there is also a clear English sound.
            if len(native) > 1 or len(original.split()) < 3 or not LOAN_SOUND.search(original):
                return original
        elif not LOAN_SOUND.search(original):
            return None
    try:
        text = model.transcribe(audio)
    except Exception as exc:
        logging.warning("Hinglish decode unavailable (%s)", type(exc).__name__)
        return None
    if not text or len(text) > 3000 or protected(text, original):
        return None
    if len(audio) < 48000:
        # Require two English words for a full switch, or two matching
        # Hindi anchors for an English word inside a mixed sentence.
        if original == text.rstrip(".!?।") and len(text.split()) >= 2:
            return original
        if SHORT_ACTION.search(text):
            return None
        if not text.isascii():
            # Accept a mixed switch only if the surrounding Hindi words
            # agree and the second model supplied an English word.
            candidate, prior = text.split(), original.split()
            hindi = [(i, w) for i, w in enumerate(candidate) if not w.isascii()]
            if (not re.search(r"[a-zA-Z]{3}", text) or len(hindi) < 2
                    or len(candidate) != len(prior)
                    or any(prior[i] != w for i, w in hindi)):
                return None
        elif len(re.findall(r"[a-zA-Z]+", text)) < 2:
            return None
    elif len(text.split()) < 3:
        return None
    # Some transducer outputs include non-speech tokens. Never speak or
    # execute those. A truncated fragment needs the usual second reading.
    if "<" in text or len(text.replace(" ", "")) * 2 < len(original.replace(" ", "")):
        return None
    return text
