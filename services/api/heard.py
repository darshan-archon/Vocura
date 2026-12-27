"""Words that the local speech recognition writes wrong, put right before a turn is read (calls of 27 December 2026).

Only whole words of the desk itself (an appointment, a department, a place in the hospital) are put right, never a symptom, a
name, a number, a yes or a no. The urgent rules read the original words first (`main.clear_words`), and the transcript keeps
them. A sentence that is only half understood is not completed here."""
import re
import unicodedata
from difflib import SequenceMatcher

_W = "ऀ-ॿ"


def _word(pattern):
    return re.compile(rf"(?<![\w{_W}])(?:{pattern})(?![\w{_W}])", re.I)


APPOINTMENT = "अपॉइंटमेंट"
WORDS = [(_word(pattern), right) for pattern, right in (
    # "अप्पॉइंटमेंट", "अपॉइटमेंट", "पॉइंटमेंट". "अपार्टमेंट" and "डिपार्टमेंट" have an "र" and stay.
    (r"अ?प(?:्प)?[ॉोा]?[इयंँन्]*ट(?:्ट)?म[ेैंँ]*न?्?ट", APPOINTMENT),
    (r"(मेरा|मेरी|अपना)्?ॉ[इयंँन्]*टम[ेैंँ]*न?्?ट", rf"\1 {APPOINTMENT}"),
    (r"हेल्?प?[ -]?(?:पेस|डेस्?|डेक्स|डेस्क)", "हेल्प डेस्क"),
    (r"help desc?(?:ope|k)?", "help desk"),
    (r"स[ेैाॅ]*ं?म?्?पल|सेैपल", "सैंपल"),
    (r"(?:एस|एक्स|एक)[ -](?:र|रे|और)(?= (?:और )?(?:अल्ट्रा|अड्र))", "एक्स-रे"),
    (r"अ(?:ल्ट्रा|ड्र)साउ?[ंन]?ड|अड्रसंड", "अल्ट्रासाउंड"),
    (r"विडि?यो|वीडीयो", "वीडियो"), (r"क[ैॉ]ल(?= (?:पर|से|में))", "कॉल"),
    (r"र[िे]?कॉ?र्ड", "रिकॉर्ड"), (r"(?:बेल|बील)(?= की रसीद)", "बिल"),
    (r"(?:बाक|बेग|बैक)(?= कहीं रख)", "बैग"), (r"मेडिकल (?:लॉ|ला|का) (?=सर्टिफ)", "मेडिकल "),
    (r"blood (?:to )?(?:bunk|blank|pank|banks?)", "blood bank"),
    (r"(?<=\bmy )recipe", "receipt"),
    (r"(?<=\bvisiting )(?:hou?r|h?ours?|hers|h?ar[ts]?s?|hearts?|are|hawks|awards|powers|towers|houses?)(?=\W*$)", "hours"),
    # The first real phone call, 27 December: "I need to book an apartment." Only where the caller books, moves or cancels it.
    (r"((?:book|schedule|reschedule|cancel) (?:an?|my|the|another) )(?:apartment|department|ointment)s?", r"\1appointment"),
    (r"((?:make|need|want|change|move|postpone) (?:an?|my|another) )apartments?(?! (?:number|building|key|address))", r"\1appointment"),
    (r"apartment(?= (?:book|cancel|change|reschedule|chahiye|lena|leni|badal))", "appointment"),
    (r"अपार्टमेंट(?= (?:बुक|चाहिए|कैंसल|कैंसिल|रद्द|बदल|लेना|लेनी))", APPOINTMENT),
    (r"general (?:world|word|reward)(?=\W*$| (?:room|please))", "general ward"),
)]
# "कहा" for "कहाँ" where only a place can be meant
WHERE = _word(r"(?<!ने )कहा(?= (?:है|हैं|होता|होते|होती|मिलेगा|मिलेगी|मिलता))")
# A mark that belongs to no letter: what is left when the first sound was cut off
LOOSE = re.compile(rf"(?<![{_W}])[\u093e-\u094d]+(?=[क-ह])")
CUT_APPOINTMENT = re.compile(rf"(?<![{_W}])्?पॉ[इयंँन्]*टम[ेैंँ]*न?्?ट(?![{_W}])")
ENDING = re.compile(rf"(?<=[क-ह])्(?![{_W}])")  # "डॉक्टर्"


def repair(text):
    text = unicodedata.normalize("NFC", text)
    text = ENDING.sub("", CUT_APPOINTMENT.sub(APPOINTMENT, text))
    text = LOOSE.sub("", text)
    for pattern, right in WORDS:
        text = pattern.sub(right, text)
    return WHERE.sub("कहाँ", text)


# --- The answer to "which department would you like?"

ILL = _word(r"रोग")
DIVISION = re.compile(r"(?<=रोग )(?:(?:हु|वि|बि|भि|हि) ?)(?:बाग|भाग|बाघ)")
DEPARTMENTS = ("हड्डी रोग विभाग", "नेत्र रोग विभाग", "बाल रोग विभाग", "त्वचा रोग विभाग")


def department(text):
    """The department that "हड्डे रोग विभाग" or "अड्डी रोग हु बाग" names, or None. Only a whole answer that sounds almost the
    same as one name and clearly less like the others: "हृदय रोग" is no "हड्डी रोग"."""
    said = " ".join(re.sub(r"[.,?!।]", " ", repair(text)).split())
    said = DIVISION.sub("विभाग", said)
    if not ILL.search(said) or not 2 <= len(said.split()) <= 5:
        return None
    full = said if len(said.split()) > 2 else said + " विभाग"
    scores = sorted(((SequenceMatcher(None, full, name).ratio(), name) for name in DEPARTMENTS), reverse=True)
    own = SequenceMatcher(None, said.split()[0], scores[0][1].split()[0]).ratio()
    return scores[0][1] if scores[0][0] >= 0.75 and own >= 0.6 and scores[0][0] - scores[1][0] >= 0.08 else None


# --- Plain requests in words that the closed lists of natural.py do not have. Every word must fit, so nothing else can be in the
# sentence: no person, day, illness, "if" or "don't". What comes out is the desk's own wording of the same request.
def _set(words):
    return frozenset(unicodedata.normalize("NFD", word).replace("़", "").replace("ँ", "ं") for word in words.split())


_VISIT = _set("appointment appointments booking visit apointment अपॉइंटमेंट")
_MOVE = _set("""change changed changing move moved moving shift shifted postpone postponed reschedule rescheduled different
    badalna badalni badalwana badhana badhani बदलना बदलनी बदल बदलवाना बदलवानी बढ़ाना बढ़ानी बढ़ा चेंज शिफ्ट दूसरे""")
_CANCEL = _set("cancel cancelled canceled cancelling radd raddh रद्द कैंसल कैंसिल केंसल कैंसिल्ड")
_BOOK = _set("book need want take make lena leni chahiye lagana lagani laga dikhana लेना लेनी चाहिए लगाना लगानी लगा दिखाना बुक")
_REST = _set("""you i i'd i'm i've we my our me the a an it its please kindly could can can't cannot will won't would have has to be able need needs want like
    on for of that this day date time come another ok okay hello hi so ji sir madam now then and doctor doctor's dr number
    mujhe mujhko mera meri mere apna apni apne ko ka ki ke hai hain kar karna karni karo karwana karwani do dijiye dijiyega de dena din tarikh samay aage
    kripya ek doosre dusre number
    मुझे मुझको मेरा मेरी मेरे अपना अपनी अपने को का की के है हैं कर करना करनी करो करवाना करवानी कीजिए दो दीजिए दीजिएगा दे देना दिन तारीख समय टाइम आगे डेट
    कृपया एक जी नमस्ते डॉक्टर नंबर था थी""")


def wish(text):
    """"book", "move" or "cancel" for a sentence that asks for exactly that and says nothing else. Else ""."""
    words = unicodedata.normalize("NFD", text.lower()).replace("़", "").replace("ँ", "ं").replace("’", "'")
    words = re.sub(rf"[^\w'{_W}]+", " ", words).split()
    said = set(words)
    if not 2 <= len(words) <= 14 or said - (_VISIT | _MOVE | _CANCEL | _BOOK | _REST):
        return ""
    visit = bool(said & _VISIT)
    if said & _CANCEL:
        return "cancel" if (visit or "come" in said and said & {"can't", "won't", "cannot"}) and not said & _MOVE else ""
    if said & _MOVE:
        return "move" if visit or {"can't", "come"} <= said else ""
    doctor = said & _set("doctor dr डॉक्टर")
    return "book" if (visit and said & _BOOK or doctor and said & _set("dikhana दिखाना")
                      or doctor and said & _set("number नंबर") and said & _set("lagana लगाना lagani लगानी")) else ""


SAY = {"book": ("book an appointment", "अपॉइंटमेंट बुक करना है"), "move": ("move my appointment", "अपॉइंटमेंट बदलना है"),
       "cancel": ("cancel my appointment", "अपॉइंटमेंट रद्द करना है")}
# "Yes, confirm" as the phone line gives it back ("Yes, can some."). Too unclear to book: the offer is read once more.
ALMOST_YES = re.compile(r"(?!.*\bconfirm)(?:(?:yes|yeah|ya|s),? )?(?:can|con|come|gone|kan|cone|calm)[ -]?(?:some|sum|firm|form|from|fun|farm|film|foam|them|firms|forms|come)", re.I)
REFUSED = re.compile(r"(?:(?:no|nahi|nahin|नहीं|नही|जी नहीं) )?(?:(?:book|confirm|बुक|पुष्टि|कन्फर्म|कन्फ़र्म|पक्का) )?(?:mat|मत) (?:karo|kijiye|karna|करो|कीजिए|करना|करिए)|"
                     r"(?:book|confirm|बुक|पुष्टि|कन्फर्म|पक्का) (?:nahi|nahin|नहीं)(?: (?:karna|करना|करनी)(?: hai| है)?)?|nahi|nahin|(?:kuch|कुछ) (?:nahi|nahin|नहीं)", re.I)
HOLD_ON = re.compile(r"(?:(?:haan|हाँ|हां|ji|जी|abhi|अभी|thoda|थोड़ा|ek minute|एक मिनट) )?(?:ruko|rukiye|ruk jao|रुको|रुकिए|रुकिये|रुक जाइए)", re.I)
THAT_DAY = re.compile(r"((?:आज|कल|परसों|(?:सोम|मंगल|बुध|गुरु|शुक्र|शनि|रवि)वार)(?: (?:सुबह|दोपहर|शाम))?) (?:का|को)(?: भी)? (?:देखिए|देखो|देखें|देख लीजिए|बताइए|बताओ)", re.I)


def plain(text, offered, free):
    """The desk's own words for the same thing, or the text itself. offered: a time is on offer. free: nothing is under way."""
    said = text.strip(" .,!?।")
    if day := THAT_DAY.fullmatch(said):
        return day[1]
    hindi = said[:1] > "z"
    if offered:
        if ALMOST_YES.fullmatch(said):
            return "maybe"
        if REFUSED.fullmatch(said):
            return "नहीं" if hindi else "no"
        if HOLD_ON.fullmatch(said):
            return "रुकिए" if hindi else "wait"
    if free and (asked := wish(said)):
        return SAY[asked][hindi]
    return text
