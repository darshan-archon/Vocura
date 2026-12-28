"""Everyday caller phrasing for booking: clinic names as people say them, plain booking requests, natural
confirmations, and day or time-of-day words.

Safety: nothing here weakens screening. Urgent, staff and clinical wording is handled before these helpers run
(routing.handoff_reason, safety.DISTRESS). A request bypasses the intent model only when every word comes from a
closed booking vocabulary that has no symptom, clinical or distress words, so free speech with anything else in it
still goes through the model.
"""
import re
import unicodedata
from datetime import date, timedelta

import spoken_time


def spelling(text):
    # Same folding as hindi.spelling: nukta dropped, chandrabindu read as anusvara.
    return unicodedata.normalize("NFD", text).replace("़", "").replace("ँ", "ं")


def fold(words):
    words = re.sub(r"\bcheck ups?\b", "checkup", words)
    words = re.sub(r"\b(?:doctor|docter|dr)\b", "dr", words)
    return spelling(words)


# Everyday names per department code (Vocura's own clinics use their id). Matched as whole words in the folded
# caller text. Body-part words appear only inside a department phrase ("skin dr"), never alone.
CLINIC_ALIASES = {
    "eye": ["eye clinic", "eye dr", "eye specialist", "eye checkup", "eyes?",
            # Speech recognition often hears "eye clinic" as "I clinic", or as one word, "iClinic".
            "i clinic", "iclinic", "i drs?", "i doctors", "i specialist", "i checkup", "i check up", "i department", "i appointment", "i test",
            "ophthalmolog\\w*", "optometrist",
            "netra", "aankh\\w*", "आंख[\u0900-\u097f]*", "नेत्र",
            "आई (?:डॉक्टर|डॉ|स्पेशलिस्ट|क्लिनिक|चेकअप|विभाग)"],
    "general": ["general medicine", "general physician", "general dr", "general checkup", "family dr", "physician",
                "gp", "general", "medicine", "samanya", "सामान्य", "जनरल", "मेडिसिन", "फिजिशियन"],
    "child": ["paediatrics?", "pediatrics?", "paediatrician", "pediatrician", "child specialist", "child dr",
              "children'?s dr", "kids dr", "baby dr", "bal rog", "बाल रोग", "बच्चों के डॉ", "बच्चों के डॉक्टर",
              "शिशु रोग"],
    "bone": ["orthopaedics?", "orthopedics?", "orthopaedic", "orthopedic", "ortho", "bone dr", "bone specialist",
             "bones?", "haddi", "हड्डी", "हड्डियों", "ऑर्थो"],
    "ent": ["ent", "e n t", "ear nose (?:and )?throat", "ent specialist", "naak kaan gala", "kaan naak gala",
            "नाक कान गला", "कान नाक गला", "ईएनटी"],
    "skin": ["dermatology", "dermatologist", "skin", "twacha", "त्वचा",
             "चर्म रोग", "स्किन"],
}
# Boundaries by lookaround: \b fails after a Devanagari vowel sign, which is not a word character to `re`.
ALIAS_RE = {clinic: re.compile(r"(?<![\w\u0900-\u097f])(?:" + "|".join(spelling(a) for a in names) + r")(?![\w\u0900-\u097f])")
            for clinic, names in CLINIC_ALIASES.items()}


def whole(word):
    return rf"(?<![\w\u0900-\u097f]){re.escape(word)}(?![\w\u0900-\u097f])"


def surnames(row):
    names = [spelling(row[2].lower()).split()[-1]]
    if len(row) > 4 and row[4]:
        names.append(spelling(row[4]).split()[-1])
    return names


def mentioned_clinics(rows, words):
    """Clinic rows (id, department, clinician[, department code, clinician in Hindi]) the caller named: the doctor
    by surname when one is named, otherwise every clinic of the department named by its name or an everyday alias."""
    text = fold(words)
    doctors = [row for row in rows if any(re.search(whole(n), text) for n in surnames(row))]
    if doctors:
        return doctors
    found = []
    for row in rows:
        alias = ALIAS_RE.get(row[3] if len(row) > 3 and row[3] else row[0])
        if re.search(whole(spelling(row[1].lower())), text) or (alias and alias.search(text)):
            found.append(row)
    return found


# Words that may surround a bare clinic answer such as "the eye clinic please" or "general medicine with dr rao".
CHOICE_FILLER = re.compile(spelling(
    r"\b(?:the|a|an|please|i|i'd|i'll|want|would|like|need|take|go|with|in|at|for|of|to|and|appointment|book|see|"
    r"ok|okay|yes|yeah|um+|uh+|hmm+|clinic|department|dr|sir|madam|ji|instead|one|that|then)\b"
    r"|(?<![\u0900-\u097f])(?:में|का|की|के|से|मुझे|है|चाहिए|अपॉइंटमेंट|डॉक्टर|डॉ|क्लिनिक|विभाग|हां|जी|कृपया|वाला|वाले)(?![\u0900-\u097f])"))


def clinic_choice(words):
    """The single clinic a short answer names ("Eye clinic", "general medicine please", "Dr Shah"), else None."""
    text = fold(words)
    found = [clinic for clinic, pattern in ALIAS_RE.items() if pattern.search(text)]
    if len(found) != 1:
        return None
    rest = ALIAS_RE[found[0]].sub(" ", text)
    rest = CHOICE_FILLER.sub(" ", " " + rest + " ")
    return found[0] if not rest.strip() else None


# Closed vocabulary of plain booking requests. Deliberately no symptom, body-state, medicine or urgency words.
ROUTINE_VOCAB = frozenset(spelling(w) for w in """
i we me my our you your i'd i'll i'm we'd can could may might would will shall like want wanna need needs to a an the please kindly
hi hello hey namaste good morning afternoon evening noon ok okay yes yeah sir madam ma'am ji just only also some any
book booking booked get have take make schedule fix arrange reserve give see meet visit consult consultation
appointment appointments slot slots time timing dr clinic department specialist physician checkup general medicine
eye eyes ophthalmologist ophthalmology family gp paediatrics pediatrics paediatrician pediatrician
orthopaedics orthopedics orthopaedic orthopedic ortho dermatology dermatologist ent skin bone bones children kids for with at in on of from by today tomorrow day after next this
coming week weekend monday tuesday wednesday thursday friday saturday sunday mother father mom mum dad son daughter
wife husband child kid baby brother sister grandmother grandfather grandma grandpa parents myself someone is it
possible there available earliest soon soonest as early late and or one
mujhe hame humein mera meri mere milna milne dikhana dikhane karna karwana chahiye hai ka ke ki se mein kal aaj subah
shaam dopahar aankh aankhon liye appointment karni karwani karvana lena leni parson
मुझे हमें मैं मेरे मेरी मेरा अपने अपनी को के की का से में पर है हैं हो चाहिए चाहता चाहती करना करनी करवाना करवानी कराना
लेना लेनी मिलना मिलने दिखाना दिखाने दिखवाना बुक अपॉंटमेंट अपॉइंटमेंट अपॉइंटमेन्ट अपोइंटमेंट डॉक्टर डॉ डाक्टर क्लिनिक विभाग आँख आंख
आँखों आंखों नेत्र सामान्य जनरल मेडिसिन फिजिशियन कल आज परसों सुबह दोपहर शाम कृपया प्लीज जी हाँ हां एक माँ मां मम्मी पिता
पापा बेटे बेटा बेटी पत्नी पति दादी दादा नानी नाना भाई बहन लिए वाले वाला शाह राव चेकअप जांच हड्डी हड्डियों त्वचा
स्किन बच्चों बच्चे शिशु ईएनटी विशेषज्ञ मॉर्निंग आफ्टरनून आफ्टरनुन टुमारो टुमॉरो
सोमवार मंगलवार बुधवार गुरुवार शुक्रवार शनिवार रविवार मंडे ट्यूसडे वेडनेसडे थर्सडे फ्राइडे सैटरडे संडे
""".split())
BOOKING_SIGNAL = frozenset(spelling(w) for w in """
book booking appointment appointments consult consultation see meet visit schedule slot slots checkup dr physician
specialist clinic ophthalmologist gp milna milne dikhana dikhane appointment बुक अपॉंटमेंट अपॉइंटमेंट अपॉइंटमेन्ट अपोइंटमेंट मिलना
मिलने दिखाना दिखाने दिखवाना चेकअप जांच डॉक्टर डॉ डाक्टर क्लिनिक
""".split())


# A plain request about an appointment the caller already has: closed words only, like ROUTINE_VOCAB.
CHANGE_VOCAB = ROUTINE_VOCAB | frozenset(spelling(w) for w in """
reschedule rescheduling change move shift postpone prepone cancel check confirm when what where is was my existing current
upcoming different another other earlier later date
badalna badalni badal kab cancel karna
अपना अपनी बदलना बदलनी बदल बदलें बदलवाना शिफ्ट रद्द कैंसल कब है कितने बजे टाइम समय तारीख दिन करना करवाना
""".split())
CHANGE_SIGNAL = frozenset(spelling(w) for w in """
reschedule rescheduling change move shift postpone prepone cancel check when badalna badalni badal kab
बदलना बदलनी बदल बदलें बदलवाना शिफ्ट रद्द कैंसल कब
""".split())
APPOINTMENT_WORDS = frozenset(spelling(w) for w in "appointment appointments booking visit अपॉइंटमेंट अपॉइंटमेन्ट अपोइंटमेंट".split())


def routine_change(words):
    """True for a plain request to check, move or cancel an appointment, every word from a closed vocabulary."""
    tokens = fold(words).split()
    return (bool(tokens) and all(t in CHANGE_VOCAB for t in tokens) and any(t in CHANGE_SIGNAL for t in tokens)
            and any(t in APPOINTMENT_WORDS for t in tokens))


# A plain question about the hospital itself (where a clinic is, what to bring, which doctors there are): closed
# words only, so a symptom or worry in it ("where do I go for chest pain") still goes to screening.
QUESTION_VOCAB = CHANGE_VOCAB | frozenset(spelling(w) for w in """
what where which who how should do does must bring carry prepare preparation ready reach find go floor block building
located location room wing ground first second third here hospital things documents papers anything else all are there
kinds types doctors departments clinics specialists sees see
क्या कहाँ कहां किधर कौन से कैसे लाना लाऊं लाऊँ लेकर ले कर आना आऊं साथ तैयारी मंजिल विभाग रोग बाल डॉक्टर हैं है कुछ बैठते
kya kahan kahaan kidhar kaun laana lana laun
""".split())
QUESTION_SIGNAL = frozenset(spelling(w) for w in """
what where which who how kya kahan kahaan kidhar kaun क्या कहाँ कहां किधर कौन कैसे
""".split())


def plain_question(words):
    """True for a question about the hospital whose every word is from a closed vocabulary."""
    tokens = fold(words).split()
    return bool(tokens) and all(t in QUESTION_VOCAB for t in tokens) and any(t in QUESTION_SIGNAL for t in tokens)


# A short reply with nothing in it to screen: thanks or an acknowledgement, a time or a day, or a number. Measured on
# real calls (Dec 2026), lines like "Thank you", "11 AM" and a spoken mobile number each waited 4 to 11 seconds for
# the safety model although they contain no free speech. Every word must come from this closed list.
REPLY_VOCAB = frozenset(spelling(w) for w in """
thank thanks you very much so ok okay alright all right fine great good nice perfect bye goodbye that's thats that
is it all nothing else no not now sir madam ma'am ji please and hmm hm um uh accha acha achha theek thik hai haan han
shukriya dhanyavad dhanyavaad bas yes yeah sure
at on the in around about by or maybe how what this next coming after day today tomorrow morning afternoon evening noon
am pm a m p m o'clock oclock half past quarter to
one two three four five six seven eight nine ten eleven twelve fifteen thirty forty fifty zero oh double triple
monday tuesday wednesday thursday friday saturday sunday
baje sadhe saadhe subah shaam dopahar aaj kal parson
धन्यवाद शुक्रिया ठीक है अच्छा बस जी हाँ हां नहीं ओके बाय बहुत
बजे साढ़े सवा पौने सुबह दोपहर शाम आज कल परसों को पर
एक दो तीन चार पांच छह सात आठ नौ दस ग्यारह बारह शून्य
सोमवार मंगलवार बुधवार गुरुवार शुक्रवार शनिवार रविवार
""".split())


def plain_reply(words):
    """True for thanks, an acknowledgement, a time, a day or a number, and nothing else."""
    tokens = re.sub(r"(\d)(am|pm)\b", r"\1 \2", fold(words)).split()
    return bool(tokens) and all(t in REPLY_VOCAB or t.isdigit() or re.fullmatch(r"\d{1,2}[:.]\d{2}", t) for t in tokens)


# A question about the hospital's facilities and opening times: where to park, whether the pharmacy is open on
# Sunday, is there an ATM. Closed words only, and it must name a facility, so "where do I go for chest pain" or
# "what should I take for fever" still goes to screening. The approved guide answers it (knowledge.py).
FACILITY_VOCAB = QUESTION_VOCAB | REPLY_VOCAB | frozenset(spelling(w) for w in """
can i we leave keep put stand get buy use pay find there any an inside outside near nearby around close closest open opens
opened closed close closes timings hours hour time times working days holiday holidays sunday sundays weekend
parking park car cars vehicle vehicles bike scooter two wheeler auto taxi cab toilet toilets washroom washrooms restroom
restrooms bathroom bathrooms water drinking canteen cafeteria cafe food tea coffee atm cash machine pharmacy chemist
lift lifts elevator elevators stairs wheelchair wheelchairs ramp entrance entry exit gate main lobby visiting visitor
visitors opd reception counter desk billing wifi charging mobile phone prayer room
gaadi gadi parking toilet pani paani canteen khana chai lift kahan kidhar khula khuli band milega milegi hai kya
पार्किंग गाड़ी गाडी कार बाइक शौचालय टॉयलेट वॉशरूम पानी पीने कैंटीन खाना चाय एटीएम फार्मेसी केमिस्ट लिफ्ट सीढ़ी
व्हीलचेयर रैंप गेट प्रवेश लॉबी ओपीडी रिसेप्शन काउंटर खुला खुली खुलता खुलती बंद मिलेगा मिलेगी रविवार छुट्टी
""".split())
FACILITY_SIGNAL = frozenset(spelling(w) for w in """
parking park car cars vehicle bike scooter toilet toilets washroom washrooms restroom restrooms bathroom bathrooms water
canteen cafeteria cafe food tea coffee atm pharmacy chemist lift lifts elevator elevators stairs wheelchair ramp
entrance exit gate lobby visiting opd wifi charging prayer timings hours open opens closed
gaadi gadi pani paani khana chai khula khuli
पार्किंग गाड़ी गाडी कार बाइक शौचालय टॉयलेट वॉशरूम पानी कैंटीन खाना चाय एटीएम फार्मेसी केमिस्ट लिफ्ट सीढ़ी व्हीलचेयर
रैंप गेट लॉबी ओपीडी खुला खुली खुलता खुलती
""".split())


def facility_question(words):
    """True for a question about a hospital facility or its opening times, every word from a closed vocabulary."""
    tokens = fold(words).split()
    return (bool(tokens) and all(t in FACILITY_VOCAB for t in tokens) and any(t in FACILITY_SIGNAL for t in tokens)
            and (any(t in QUESTION_SIGNAL for t in tokens) or any(t in {"is", "are", "can", "does", "do", "क्या", "kya"} for t in tokens)
                 or len(tokens) <= 3))


# The local CTC can omit इ, leave a stray halant, or double a
# consonant or vowel sign. Keep the rest of the command intact.
SPOKEN_APPOINTMENT = r"अ?पॉ(?:इ?ं्?ट(?:्ट)?|इन्ट)मे{1,2}ं?ट"


def routine_booking(words):
    """True for a plain request to book or see a doctor, every word of it from the closed booking vocabulary."""
    # A greeting can precede a complete request. Keep the entire rest of
    # the utterance subject to the closed vocabulary and safety checks.
    words = re.sub(r"^(?:नमस्ते|हेलो|हैलो|हैेलो|हाय|नमस्कार) ", "", words)
    words = re.sub(rf"(?<!\S){SPOKEN_APPOINTMENT}(?!\S)", "अपॉइंटमेंट", words)
    # Observed local pronunciation error. Only normalize this department
    # pair in the booking whitelist, never the transcript or safety screen.
    words = re.sub(r"(?<!\S)जनरल मेडिसम(?!\S)", "जनरल मेडिसिन", words)
    words = re.sub(r"(?<!\S)अपॉइंटमेंट चाह दे$", "अपॉइंटमेंट चाहिए", words)
    # An opening "please" can arrive as "fees". The rest must still be a complete booking request.
    words = re.sub(r"^fees (?=book )", "please ", words)
    # A clipped doctor consonant only in a request for an appointment.
    words = re.sub(r"(?<!\S)डॉपटर (का|की) अपॉइंटमेंट(?!\S)", r"डॉक्टर \1 अपॉइंटमेंट", words)
    # "kal" sometimes arrives as "kya". The complete request is clear
    # but its date is not. Never introduce a day that was not recognized.
    if words == "मुझे क्या डॉक्टर का अपॉइंटमेंट चाहिए":
        return True
    tokens = fold(words).split()
    return bool(tokens) and all(t in ROUTINE_VOCAB for t in tokens) and any(t in BOOKING_SIGNAL for t in tokens)


# What follows "doctor" when no name does: "doctor ko dikhana hai", "डॉक्टर से मिलना है", "a doctor who sees children"
AFTER_DOCTOR = frozenset(spelling(w) for w in """ko se ke ka ki ne hai hain ho hoga honge chahiye chaiye kaun kab kahan kahaan aaj kal hi bhi sahab saab
sahib ji ya aur mil milega milenge milna dikhana dekhte baithte aate karte who whom that which is are was for in at on of to from with about here there
please can could will would should today tomorrow now or and but first soon again if because since any either not
instead rather then actually sorry though too anyway maybe sometime urgently badly nearby myself
को से के का की ने है हैं हो होगा होंगे चाहिए कौन कब कहाँ कहां आज कल ही भी साहब जी या और मिल मिलेगा मिलेंगे मिलना दिखाना देखते बैठते आते करते""".split())


def unknown_doctor(words, matches):
    """A 'dr <name>' whose name is not one of the named clinics' doctors ("dr smith"); 'dr tomorrow' is not a name."""
    known = {word for row in matches for word in spelling(row[2].lower()).replace("doctor ", "").replace("dr ", "").split()}
    # \w leaves out the Hindi vowel signs: "को" was read as "क" and taken for a name
    for name in re.findall(r"\bdr ([\w\u0900-\u0963]+)", fold(words)):
        if name not in ROUTINE_VOCAB and name not in known and name not in AFTER_DOCTOR:
            return True
    return False


NAMED_PLACE = re.compile(r"\bappointment (?:with|at|in|for) (?:the |a |an )?(\w+)|\bbook (?:a |an |the )?(\w+) appointment\b")


def names_unknown_place(words):
    """True when the caller asks for a place or specialty outside the booking vocabulary ("a cardiology appointment"),
    but not for "an appointment in the morning" or "an appointment for my mother"."""
    for match in NAMED_PLACE.finditer(fold(words)):
        if (match.group(1) or match.group(2)) not in ROUTINE_VOCAB:
            return True
    return False


# Replies to an offer that has just been read out.
AFFIRM = re.compile(
    r"(?:(?:yes|yeah|yep|yup|sure|ok|okay|alright|all right|fine|haan|han|ha|ji|ji haan|correct|right|perfect|great|good)"
    r"(?: please| sir| madam| ji)?[ ,]*)*"
    r"(?:(?:please |yes |ok |okay )?(?:book|confirm|take|reserve) (?:it|that|this|the slot|this slot|that slot|that one|this one|that time|"
    r"this time|the appointment|that appointment|me in)(?: please| for me)?|(?:please )?go ahead(?: please)?(?: and (?:book|confirm) (?:it|that))?(?: please)?|do it|that'?s fine|that works|"
    r"sounds good|works for me|that is fine|please book|book please)?"
)
AFFIRM_WORD = re.compile(r"\b(?:yes|yeah|yep|yup|sure|ok|okay|alright|fine|haan|han|ji|book|confirm|go ahead|works|good)\b")
AFFIRM_HINDI = re.compile(spelling(
    r"(?:जी )?(?:हां|हाँ|ठीक है|सही है|बिल्कुल)(?: जी)?(?: (?:बुक|confirm|कन्फर्म|कंफर्म|पक्का|पुष्टि) (?:कर दो|कर दीजिए|कर दीजिये|करें|कीजिए|करिए|कर दें))?"
    r"|(?:बुक|कन्फर्म|कंफर्म|पक्का) (?:कर दो|कर दीजिए|कर दीजिये|करें|कीजिए|करिए|कर दें)|(?:ठीक है|हां) (?:कर दो|कर दीजिए)"
    r"|(?:ji )?haa?n(?: ji)? (?:pakka|confirm|book) (?:kar do|kar dijiye|kar den|karein|karo|kijiye)"))
# Seven more ways to say yes, approved by the owner on 27 December 2026. Whole replies only. "हा" is how "हाँ" is often written
# down, "करे" is "करें", and "दो" may have become a 2.
AFFIRM_ALSO = re.compile(spelling(
    r"(?:हाँ|हा) (?:पुष्टि कर|पक्का करे|बुक करें?|कॉन्फ्रम|यही ठीक है)|जी (?:हाँ|हा) बुक कर (?:दो|2)|haan theek hai book karo"))
ORDINAL = [
    re.compile(r"(?:the |option |number )?(?:first|1st|one|1)(?: one| option| slot| time)?(?: please)?|पहला(?: वाला)?(?: विकल्प)?|(?:पहला|पहले वाला) (?:समय|स्लॉट|टाइम)(?: (?:पर|स्लॉट|है|ही))*(?: बुक(?: (?:कर|करो|करें|कर दो|कर दीजिए))?)?"),
    re.compile(r"(?:the |option |number )?(?:second|2nd|two|2)(?: one| option| slot| time)?(?: please)?|दूसरा(?: वाला)?(?: विकल्प)?"),
    re.compile(r"(?:the |option |number )?(?:third|3rd|three|3)(?: one| option| slot| time)?(?: please)?|तीसरा(?: वाला)?(?: विकल्प)?"),
]
OPTION_WORDS = ("option one", "option two", "option three")


def offer_reply(words):
    """Map a natural reply to a pending offer onto the receptionist's own commands, else None."""
    text = spelling(words.strip())
    if not text:
        return None
    for index, pattern in enumerate(ORDINAL):
        if pattern.fullmatch(text.removesuffix(" instead")):
            return OPTION_WORDS[index]
    if text == "yes confirm to book":  # the words of the prompt itself, "Say yes confirm to book"
        return "yes confirm"
    if (AFFIRM.fullmatch(text) and AFFIRM_WORD.search(text)) or AFFIRM_HINDI.fullmatch(text) or AFFIRM_ALSO.fullmatch(text):
        return "yes confirm"
    return None


def hindi_word(word):
    return rf"(?<![\u0900-\u097f]){word}(?![\u0900-\u097f])"


WEEKDAYS = "monday tuesday wednesday thursday friday saturday sunday".split()


# Only for scheduling. Do not reinterpret dates of birth, names, codes,
# confirmations or the text presented to safety screening.
SCHEDULE = {
    spelling(alias): day
    for aliases in ("सोमवार मंगलवार बुधवार गुरुवार शुक्रवार शनिवार रविवार",
                    "मंडे ट्यूसडे वेडनेसडे थर्सडे फ्राइडे सैटरडे संडे")
    for alias, day in zip(aliases.split(), WEEKDAYS, strict=True)
}
SCHEDULE.update({"टुमारो": "tomorrow", "टुमॉरो": "tomorrow", "आफ्टरनून": "afternoon",
                 "आफ्टरनुन": "afternoon"})


_DAY = (r"(?:day after tomorrow|tomorrow|today|parson|kal|aaj|" + spelling("परसों|कल|आज") + "|" + "|".join(WEEKDAYS) +
        r"|\d{1,2}(?:st|nd|rd|th))")
_HALF = r"(?:mornings?|afternoons?|evenings?|noon|subah|shaam|dopahar|" + spelling("सुबह|मॉर्निंग|दोपहर|शाम") + ")"
_L, _R = r"(?<![\w\u0900-\u0963])", r"(?![\w\u0900-\u0963])"
_UNIT = rf"(?:{_DAY}s?(?: {_HALF})?|{_HALF})"
RULED_OUT = re.compile(
    # "not tomorrow", but not "why not tomorrow?"
    rf"{_L}(?<!why )(?<!if )not (?:(?:on|for|in|this|by|the) )*(?P<a>{_UNIT}){_R}|"
    # "I can't come tomorrow", but not "I can't make it, tomorrow is better"
    rf"{_L}(?:can't|cannot|can not|won't|couldn't|don't want|do not want|not able to|unable to)(?: (?!wait|if|but|and|so|is|are|then)[a-z']+){{0,4}}? "
    rf"(?:(?:on|in|the|this) )*(?P<b>{_UNIT}){_R}(?! (?:is|would|will|works?|suits?|please|instead|better|maybe|may|might|could)\b)|"
    # "tomorrow doesn't work", "mornings are difficult"
    rf"{_L}(?P<c>{_UNIT}) (?:isn't|is not|doesn't|does not|won't|will not|don't|do not|are not|aren't|(?:is|are) (?:no good|not|bad|difficult|hard|busy|tough|too \w+)){_R}|"
    # "I'm busy tomorrow"
    rf"{_L}(?:i'm|i am|we're|we are|i'll be|i will be|we'll be|he's|she's|they're) (?:busy|away|out|travelling|traveling|working|not free|not available|not around|not here) "
    rf"(?:(?:on|in|the|this) )*(?P<e>{_UNIT}){_R}|"
    # "कल नहीं", "kal nahi", "सोमवार को मुश्किल है"
    rf"{_L}(?P<d>{_UNIT}) (?:(?:ko|ke din|mein|me|wala|to|" + spelling("को|के दिन|में|वाला|तो") + r") )*(?:nahi|nahin|mat|mushkil|" + spelling("नहीं|नही|मत|मुश्किल") + rf"){_R}")
_ASKS = re.compile(r"\?|(?<![\w\u0900-\u0963])(?:kya|" + spelling("क्या") + r")(?![\w\u0900-\u0963])")


def set_aside(words):
    """(what is left, what was ruled out): "not tomorrow, on Friday" leaves Friday, "शाम नहीं, सुबह" leaves the morning.
    Whichever day came first used to win, so the very day a caller had turned down was looked up again."""
    text = " ".join(SCHEDULE.get(w, w) for w in fold(words).split())
    out = []

    def drop(m):
        unit = m["a"] or m["b"] or m["c"] or m["d"] or m["e"]
        out.append(unit)
        return " | "
    left = RULED_OUT.sub(drop, text)
    if out and _ASKS.search(text) and not re.search(_L + _UNIT + _R, left) and not re.search(r"\bnot\b|n't\b", text):
        return text, []                 # "कल नहीं है क्या?" asks whether there is a time tomorrow
    if out and re.search(_L + _HALF + _R, left) and not re.search(_L + _DAY + _R, left):
        for unit in out:                # "कल शाम नहीं, सुबह": still tomorrow
            day = re.match(_DAY, unit)
            if day and day[0] != unit:
                left = f"{day[0]} {left}"
    return " ".join(left.replace("|", " ").split()), out


def names_a_time(text):
    return bool(re.search(_L + _UNIT + _R, text))


def when(words, today):
    """The day and half of the day asked for, whatever else was turned down in the same breath."""
    left, out = set_aside(words)
    if out:
        found = _when(left, today)
        if any(found):
            return found
    return _when(words, today)


def _when(words, today):
    """(day, period) a booking request names: a date, today/tomorrow/day after tomorrow/a weekday, and morning/afternoon.
    A clock time ("at 4 pm") settles the half of the day too; the time itself is spoken_time.clock."""
    text = " ".join(SCHEDULE.get(w, w) for w in fold(words).split())
    day = spoken_time.calendar_day(words, today)
    if day:
        pass
    elif re.search(r"\bday after tomorrow\b|\bparson\b|" + hindi_word("परसों"), text):
        day = today + timedelta(days=2)
    elif re.search(r"\btomorrow\b|\bkal\b|" + hindi_word("कल"), text):
        day = today + timedelta(days=1)
    elif re.search(r"\btoday\b|\baaj\b|" + hindi_word("आज"), text):
        day = today
    else:
        for index, name in enumerate(WEEKDAYS):
            if re.search(rf"\b{name}\b", text):
                ahead = (index - today.weekday()) % 7
                day = today + timedelta(days=ahead or 7) if re.search(rf"\bnext {name}\b", text) else today + timedelta(days=ahead)
                break
    period = None
    if re.search(r"\bmorning\b|\bsubah\b|" + hindi_word("(?:सुबह|मॉर्निंग)"), text):
        period = "morning"
    elif re.search(r"\b(?:afternoon|evening|noon)\b|\b(?:dopahar|shaam)\b|" + hindi_word("(?:दोपहर|शाम)"), text):
        period = "afternoon"
    return day, period or spoken_time.period(spoken_time.clock(words))
