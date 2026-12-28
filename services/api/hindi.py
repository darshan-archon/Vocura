"""Hindi speech commands and reviewed translations of receptionist replies."""
import re
import unicodedata
from pathlib import Path
from string import Formatter
from natural import SPOKEN_APPOINTMENT
from safety import DENIAL, DISTRESS
from speech_rules import DENIED, mixed_urgent, review_only, surface as clean


# The local recognizer sometimes fuses the postposition into the next
# consonant ("सीने मिद्दर्द"). Still require both chest and pain, including
# when checking a negation before looking for a separate positive cue.
CHEST = r"(?:सीने|छाती) *(?:म[ेिी]ं? *)?"
PAIN = r"(?:द्)?दर्द"
DENIED_CUE = re.compile(CHEST + r"(?:कोई )?" + PAIN + r" (?:नहीं|नही) है")
# A denied cue ("seene mein dard bhi nahi hai", "सीने में दर्द भी नहीं") is not a warning; the model still screens the rest.
NOT_AFTER = rf"(?!{DENIED})"
URGENT = re.compile(
    CHEST + r"(?:ते[ज़ज] )?" + PAIN + NOT_AFTER + r"|(?:सांस|साँस) (?:नहीं|नही|लेने में (?:तकलीफ|दिक्कत|परेशानी))|"
    r"(?:घबरा (?:रहा|रही|गया|गई)|घबराई हुई|घबराया हुआ|घबराहट|बहुत डर|डर लग|बेहोश|आपातकाल|इमरजेंसी|तुरंत मदद)|"
    r"(?:saans|sans) nahi|(?:seene|chest) (?:mein|me) dard" + NOT_AFTER + r"|ghabrahat|bahut dar|dar lag")
PERSON = re.compile(r"(?:स्टाफ|कर्मचारी|नर्स|इंसान|इन्सान|रिसेप्शन) से (?:बात|जोड़|मिल)|किसी इंसान से")
COMMANDS = {
    "cancel my appointment": ("मेरा अपॉइंटमेंट रद्द करें","मेरा अपॉइंटमेंट कैंसल कर दो","मेरी बुकिंग रद्द करें",
                              "mera appointment cancel kar do","meri booking cancel karo"),
    "is dr shah available": ("क्या डॉक्टर शाह उपलब्ध हैं", "क्या डॉ शाह खाली हैं"),
    "is dr rao available": ("क्या डॉक्टर राव उपलब्ध हैं", "क्या डॉ राव खाली हैं"),
    "which slots are available": ("कौन से स्लॉट खाली हैं",),
    "book an appointment with dr shah": ("डॉक्टर शाह के साथ अपॉइंटमेंट बुक करें", "नेत्र क्लिनिक में अपॉइंटमेंट बुक करें"),
    "book an appointment with dr rao": ("डॉक्टर राव के साथ अपॉइंटमेंट बुक करें", "जनरल मेडिसिन में अपॉइंटमेंट बुक करें"),
    "option one": ("पहला विकल्प",), "option two": ("दूसरा विकल्प",), "option three": ("तीसरा विकल्प",),
    "speak to staff": ("स्टाफ","कर्मचारी"),
    "what time": ("कितने बजे","समय क्या है"), "repeat": ("फिर से बताइए","फिर से बताएं",
        "फिर से बताइय","फिर से बताइये","फिर से बताइए जी"),
    "join waitlist": ("प्रतीक्षा सूची में जोड़ें",), "waitlist status": ("प्रतीक्षा सूची की स्थिति",),
    "accept waitlist offer": ("प्रतीक्षा सूची का प्रस्ताव स्वीकार करें",),
    "decline waitlist offer": ("प्रतीक्षा सूची का प्रस्ताव अस्वीकार करें",),
    "new patient": ("मैं नया मरीज हूँ","मैं नया मरीज़ हूं","मैं नई मरीज हूं","नया मरीज","नया पंजीकरण","रजिस्ट्रेशन करना है"),
    "existing patient": ("मैं पहले से पंजीकृत हूं","मैं पुराना मरीज हूं"),
    "first consultation": ("पहली सलाह","पहली बार","पहला परामर्श","पहली मुलाकात","पहली मुलाक़ात"),
    "referral": ("रेफरल","रेफ़रल","रिफरल","रेफर किया है"),
    "yes": ("हां","हाँ","जी हां","जी हाँ","हाँ चाहिए"),
    "no": ("नहीं","नही","जी नहीं","नहीं चाहिए"),
    "yes confirm": ("हाँ पक्का करें","हां पक्का करें","पुष्टि करें","पुष्टी करें","पुष्टि करे","पुष्टी करे","हाँ पुष्टि करें","हाँ पुष्टी करें","जी हां पुष्टि करें",
                    "हां कन्फर्म","हां कंफर्म","कन्फर्म करें","कंफर्म करें","haan confirm","हां confirm",
                    "हाँ मैं पुष्टि करता हूँ","हाँ मैं पुष्टि करती हूँ"),
    "cancel": ("रद्द करें","कैंसल करें"), "change details": ("जानकारी बदलें","बदलाव करें"),
    "book the next available appointment": ("अपॉइंटमेंट चाहिए","अपॉइंटमेंट लेना है","मुझे अपॉइंटमेंट चाहिए","appointment chahiye","appointment book","अगला अपॉइंटमेंट बुक करें","अगला अपॉइंटमेंट बुक कीजिए","अपॉइंटमेंट बुक करें","अगला समय बुक करें","अगला स्लॉट बुक करें"),
    "save my intake": ("मेरा पंजीकरण सहेजें","मेरा पंजीकरण सेव करें"),
    "resume my intake": ("मेरा पंजीकरण जारी रखें","पंजीकरण जारी रखें","अधूरा फॉर्म पूरा करें"),
    "check my appointment": ("मेरा अपॉइंटमेंट बताएं","मेरी बुकिंग बताएं"),
    "reschedule": ("मेरा अपॉइंटमेंट बदलें","समय बदलें","समय बदले","अपॉइंटमेंट बदलें"),
    "what should i bring": ("मुझे क्या लाना है","मुझे क्या लाना चाहिए","कौन से दस्तावेज लाऊं"),
    "where do i check in": ("मुझे कहां जाना है","चेक इन कहां है"),
    "reminder status": ("मेरे रिमाइंडर की स्थिति क्या है", "रिमाइंडर स्टेटस", "my reminder status", "what is my reminder status"),
    "read my messages": ("मेरे संदेश पढ़ें","मेरे मैसेज पढ़ें","मेरा रिमाइंडर बताएं"),
    "check me in": ("मेरा चेक इन करें","चेक इन करें","मैं पहुंच गया हूं","मैं पहुंच गई हूं"),
    "queue status": ("कतार में मेरा नंबर क्या है","मेरे आगे कितने मरीज हैं","कतार की स्थिति"),
    "visit status": ("मेरी विजिट की स्थिति","मेरी बारी कब है"),
    "follow up": ("फॉलो अप","मेरी मुलाकात का फॉलो अप"),
    "request a callback": ("मुझे वापस फोन करें","मुझे वापस फ़ोन करें","कॉलबैक चाहिए"),
    "cancel callback": ("कॉलबैक रद्द करें",),"no follow up": ("फॉलो अप नहीं चाहिए",),
    "bill status": ("मेरा बिल बताएं","बिल की स्थिति क्या है","मेरे बिल की स्थिति क्या है"),
    "report status": ("मेरी रिपोर्ट कहां है","रिपोर्ट की स्थिति क्या है","मेरी रिपोर्ट कहाँ है"),
}


def spelling(text):
    # Treat common ASR spelling variants alike for command matching only.
    return unicodedata.normalize("NFD",text).replace("़","").replace("ँ","ं")


ALIASES = {spelling(clean(phrase)): command for command, phrases in COMMANDS.items() for phrase in phrases}
PHRASES = [
    (re.compile(r"(?:please |i (?:want|need) to |can you (?:please )?)?cancel (?:my|the) (?:appointment|booking|visit)(?: please)?"), "cancel my appointment"),
    (re.compile(r"मैं (?:एक )?(?:नया|नई) (?:मरीज|पेशेंट) हूं"), "new patient"),
    (re.compile(r"(?:यह|ये) (?:मेरी|मेरा) (?:पहली मुलाकात|पहला परामर्श) है"), "first consultation"),
    (re.compile(r"(?:मुझे )?(?:डॉक्टर ने )?रेफर किया (?:गया )?है"), "referral"),
    # These homophones can start a verified search only. Never use fuzzy
    # matching for numbers, access codes or confirmation.
    # The recognizer can also double the vowel sign ("बदलेें").
    (re.compile(r"(?:(?:मेरा|मेरी) )?(?:समय|अपॉइंटमेंट) (?:बदल|बडल)\u0947{1,2}\u0902?"), "reschedule"),
    # Spoken Hindi often loses the nasal mark on "haan" and "karein". Require
    # all three affirmative words, with no extra words or negative qualifiers.
    (re.compile(r"(?:जी )?हां? पुष्ट[िी] करें?"), "yes confirm"),
    (re.compile(r"(?:जी )?हां (?:प्लीज )?(?:confirm|कन्फर्म|कंफर्म|पुष्टि) (?:कर दो|करें|कीजिए)"), "yes confirm"),
    (re.compile(r"(?:कृपया )?(?:मुझे )?(?:अगला |एक )?(?:अपॉइंटमेंट|अपॉइंटमेन्ट|अपॉइंटमेंट स्लॉट|appointment) "
                r"(?:बुक|book) (?:कर दो|करना है|करें|कीजिए|कर दीजिए)"), "book the next available appointment"),
    (re.compile(r"(?:कृपया )?(?:मेरा )?(?:अपॉइंटमेंट|appointment) (?:रीशेड्यूल|रीशेड्यूल कर दो|बदल दीजिए|बदलना है)"), "reschedule"),
]

# Closed request grammar. These start existing flows, never confirm an offer,
# spend a code or select a person, time or clinic. Do not drop trailing words.
VISIT = rf"(?:appointment|{SPOKEN_APPOINTMENT}|अपॉइंटमेन्ट|अपॉइंटमें|अपॉइंटमैंट|बुकिंग|booking)"
MOVE_WORD = r"र[िी] ?शेड्य[ूु]ल"
# A clipped "re" can be joined to the preceding noun (ट्र) as
# well as separated by whitespace. Neither supplies unambiguous consent.
CLIPPED_MOVE = r"(?: र|्?र) शेड्य[ूु]ल"
UNRESOLVED_MOVE = re.compile(rf"(?:(?<!\S){MOVE_WORD}|(?<!\S)र शेड्य[ूु]ल|ट्?र शेड्य[ूु]ल)(?!\S)")
PLEASE = r"(?:(?:please|प्लीज|प्लीज़|कृपया|kripya) )?"
OWNER = r"(?:(?:i want to|i need to|मुझे|मुझी|mujhe|मेरा|मेरी|mera|meri|my|अपना|apna|अपनी|apni|एक|ek|an) ){0,2}"
DO = r"(?:kar do|karo|karna hai|karni hai|karwana hai|kar dijiye|karein|करना है|करनी है|कर दो|कर दीजिए|कर दीजिये|करें|करो|करवानी है|करवाना है)"
MIXED_REQUESTS = [
    # The recognizer can format the article "ek" as 1. This full phrase only
    # requests an offer. Never strip a number from a choice or a confirmation.
    (r"1 appointment book (?:करनी है|करना है|karni hai|karna hai)", "book the next available appointment"),
    (rf"{VISIT} (?:book|बुक) {DO}", "book the next available appointment"),
    (rf"{VISIT} (?:chahiye|चाहिए|लेना है|lena hai)", "book the next available appointment"),
    # Requests for an existing visit are not requests for a new slot.
    # Match both scripts at word boundaries, including a single greeting.
    # Local ASR can hear मेरी as बेरी. Only accept it in the full
    # appointment-time question, never substitute a caller's name.
    (rf"(?:बेरी )?{VISIT} (?:कब|kab|कितने बजे|kitne baje) (?:है|hai)", "check my appointment"),
    (rf"{VISIT} (?:reschedule|{MOVE_WORD}|शिफ्ट|shift|change|चेंज) {DO}", "reschedule"),
    (rf"(?:{VISIT}|time|समय|samay|टाइम) (?:बदलना है|बडलना है|वदलना है|बदल दीजिए|badalna hai|badal do|badal dijiye)", "reschedule"),
    (rf"{VISIT} (?:cancel|कैंसल|कैंसिल|रद्द) {DO}", "cancel my appointment"),
    (rf"{VISIT} (?:का |ka )?(?:time|टाइम|समय|status|स्टेटस) (?:बताएं|बताओ|batao|bataye|kya hai|क्या है)", "check my appointment"),
    # A short ASR fragment in a request to speak to someone can only
    # connect staff, never select a person, book or provide information.
    # The same noun elsewhere may refer to a symptom. Only accept it as a
    # person within this complete request to speak to someone.
    (r"(?:न|नस|नर्?स)(?: जी)? से बात (?:करनी है|करवाएं|करा दो)", "speak to staff"),
    (r"(?:staff|स्टाफ|receptionist|रिसेप्शन|nurse|नर्स) (?:से|se) (?:baat|बात) (?:करनी है|karni hai|karao|karwa do|कराओ|कराएं)", "speak to staff"),
]
GREETING = r"(?:(?:hello|hi|namaste|हेलो|हैलो|नमस्ते)(?: जी| ji)? )?"
PHRASES += [(re.compile(GREETING + PLEASE + OWNER + expression + r"(?: please| प्लीज)?"), command)
            for expression, command in MIXED_REQUESTS]

NUMBERS = dict(zip("शून्य एक दो तीन चार पांच छह सात आठ नौ".split(),"0123456789"))
NUMBERS.update({"जीरो":"0","ज़ीरो":"0","पाँच":"5","छः":"6","छह":"6","छे":"6"})


def unclear_schedule(words):
    # A clipped "re-" can leave "schedule". Ask, without silently starting a
    # booking or treating the fragment as proof of an existing appointment.
    if re.fullmatch(GREETING + PLEASE + OWNER + VISIT + CLIPPED_MOVE + " " + DO, spelling(words)):
        return True
    return bool(re.fullmatch(
        r"my (?:appointment|booking) (?:will )?schedule|"
        r"(?:मेरी|मेरा) (?:अपॉइंटमेंट|बुकिंग)(?:री[ीि]?)? (?:शेड्यूल|स से डूल) कर दो", words))


def normalize_turn(text):
    words = clean(text)
    words = re.sub(r"\b(request (?:a )?|cancel )call back\b", r"\1callback", words)
    if review_only(words):
        return words
    if (mixed_urgent(words) or URGENT.search(DENIED_CUE.sub(" ", words))
            or DISTRESS.search(DENIAL.sub(" ", words))):
        return "urgent"
    if PERSON.search(words):
        return "speak to staff"
    # Observed local segmentation of appointment. Keep all surrounding
    # words and run this only after the full warning and human checks.
    words = words.replace("अप पॉइं्टमेंट", "अपॉइंटमेंट")
    key = spelling(words)
    if key in ALIASES:
        return ALIASES[key]
    for pattern, command in PHRASES:
        if pattern.fullmatch(key):
            return command
    name = re.fullmatch(r"मेरा नाम (.+?) है", words)
    if name:
        return "call me " + name[1]
    words = re.sub(r"मेरा (?:मरीज|मरीज़) नंबर है", "my patient number is", words)
    words = words.replace("और मेरा कोड है", "and my return code is").replace("मेरा कोड है","my return code is")
    words = words.translate(str.maketrans("०१२३४५६७८९","0123456789"))
    return " ".join(NUMBERS.get(word,word) for word in words.split())


VALUES = {
    "Eye clinic":"नेत्र क्लिनिक", "Dr Shah":"डॉ शाह",
    "General medicine":"जनरल मेडिसिन", "Dr Rao":"डॉ राव",
    "Reached patient":"मरीज से बात हुई","Left message":"संदेश छोड़ा गया",
    "Unable to reach patient":"मरीज से संपर्क नहीं हो सका","Referred to reception":"रिसेप्शन को भेजा गया","Passed to another staff member":"स्टाफ के दूसरे सदस्य को सौंपा गया",
    "Photo ID and appointment confirmation":"फोटो पहचान पत्र और अपॉइंटमेंट की पुष्टि",
    "Photo ID, appointment confirmation and referral letter":"फोटो पहचान पत्र, अपॉइंटमेंट की पुष्टि और रेफरल पत्र",
    "Photo ID, appointment confirmation and previous visit summary":"फोटो पहचान पत्र, अपॉइंटमेंट की पुष्टि और पिछली मुलाकात का सारांश",
    "Write down questions from your previous visit":"पिछली मुलाकात से जुड़े अपने प्रश्न लिख लें",
    "Have your referral details ready for reception":"रिसेप्शन के लिए रेफरल का विवरण तैयार रखें",
    "Have your patient number ready if you have one":"अगर आपके पास मरीज नंबर है तो उसे तैयार रखें",
    "Main lobby, outpatient reception desk for General medicine":"मुख्य लॉबी में जनरल मेडिसिन का बाह्य रोगी रिसेप्शन डेस्क",
    "Main lobby, outpatient reception desk for Eye clinic":"मुख्य लॉबी में नेत्र क्लिनिक का बाह्य रोगी रिसेप्शन डेस्क",
    "first consultation":"पहली सलाह","referral":"रेफरल","requested":"चाहिए","not requested":"नहीं चाहिए",
    "billing":"बिल","report":"रिपोर्ट","Settled":"भुगतान हो चुका है","Payment due":"भुगतान बाकी है",
    "Processing":"प्रक्रिया जारी है","Ready for collection":"लेने के लिए तैयार है","In progress":"चल रही है",
    "Confirmation":"पुष्टि","Reminder":"अनुस्मारक","Time changed":"समय में बदलाव",
    "Monday":"सोमवार","Tuesday":"मंगलवार","Wednesday":"बुधवार","Thursday":"गुरुवार","Friday":"शुक्रवार",
    "Saturday":"शनिवार","Sunday":"रविवार","January":"जनवरी","February":"फ़रवरी","March":"मार्च",
    "April":"अप्रैल","May":"मई","June":"जून","July":"जुलाई","August":"अगस्त","September":"सितंबर",
    "October":"अक्टूबर","November":"नवंबर","December":"दिसंबर","AM":"पूर्वाह्न","PM":"अपराह्न",
    "What to bring":"क्या लाएँ","Where to check in":"कहाँ जाएँ",
}


def compile_catalog():
    entries = []
    for line in Path(__file__).with_name("hindi_replies.txt").read_text(encoding="utf8").splitlines():
        if not line.strip():
            continue
        source, target = line.split(" | ")
        pattern = "".join(re.escape(literal) + (f"(?P<{field}>.+?)" if field else "")
                          for literal,field,_,_ in Formatter().parse(source))
        fixed = sum(len(literal) for literal,_,_,_ in Formatter().parse(source))
        entries.append((re.compile(pattern),target,"{" in source,source,fixed))
    # A sentence with nothing to fill in is matched before any pattern: "{clinic} has {doctors}." also fits
    # "The schedule has changed." and would leave it half in English. Among patterns the one with the most words of its
    # own goes first, or "Dr Rao has no free time on Thursday." is taken for a list of the doctors in a clinic.
    return ([(pattern, target) for pattern, target, *_ in sorted(entries, key=lambda e: (e[2], -e[4]))],
            {source: target for _, target, open_, source, _ in entries if not open_ and re.search(r"[.!?] ", source)})


CATALOG, PASSAGES = compile_catalog()


DEVANAGARI, LATIN = re.compile("[\u0900-\u097f]"), re.compile("[A-Za-z]")


# Names the hospital keeps only in English ("Dr Leela Krishnan", "Block A, floor 1"). They are said as they are; any
# other English inside a Hindi reply still means the reply was not checked.
NAMES = set()


def leftover_english(sentence):
    for name in sorted(NAMES, key=len, reverse=True):
        sentence = sentence.replace(name, " ")
    return LATIN.search(sentence)


def localize(reply):
    sentences = []
    for passage, target in PASSAGES.items():    # two sentences reviewed as one
        reply = reply.replace(passage, target)
    for sentence in re.split(r"(?<=[.!?।॥])\s+", reply.strip()):
        if not sentence:
            continue
        if DEVANAGARI.search(sentence) and not leftover_english(sentence):
            sentences.append(sentence)  # already Hindi, from a reviewed Hindi knowledge row
            continue
        for pattern, template in CATALOG:
            match = pattern.fullmatch(sentence)
            if match:
                fields = match.groupdict()
                for field,value in fields.items():
                    if field in {"slot","new"}:
                        date = re.fullmatch(r"(\w+) (\w+) (\d{2}) at (\d{2}:\d{2}) (AM|PM)",value)
                        if date:
                            day,month,number,time,period = date.groups()
                            value = f"{VALUES.get(day,day)}, {int(number)} {VALUES.get(month,month)}, {VALUES[period]} {time} बजे"
                    elif field == "born":
                        number, month, year = value.split(" ")
                        value = f"{number} {VALUES.get(month, month)} {year}"
                    elif field in {"second", "third"}:
                        time, _, period = value.partition(" ")
                        value = f"{VALUES.get(period, period)} {time} बजे"
                    elif field == "day":
                        date = re.fullmatch(r"(\w+) (\w+) (\d{2})", value)
                        if date:
                            day, month, number = date.groups()
                            value = f"{VALUES.get(day, day)}, {int(number)} {VALUES.get(month, month)}"
                    elif field in {"departments", "doctors"}:
                        names = re.split(r", | or | and ", value)
                        joiner = " या " if " or " in value else " और "
                        value = ", ".join(VALUES.get(n, n) for n in names[:-1]) + joiner + VALUES.get(names[-1], names[-1]) if len(names) > 1 else VALUES.get(value, value)
                    elif field != "name":
                        value = VALUES.get(value,value)
                    fields[field] = value
                sentences.append(template.format(**fields))
                break
        else:
            sentences.append("इस उत्तर की हिंदी भाषा में पुष्टि नहीं हो सकी। सहायता के लिए कहें, स्टाफ से बात कराएँ।")
    return " ".join(sentences)
