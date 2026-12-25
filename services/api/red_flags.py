"""Signs that mean an emergency only together: burning in the chest AND sweating, a black stool AND giddiness.

The fixed rules in routing.py and safety.py know phrases. People do not speak in phrases: they say the two halves in any
order, with a fee or the parking in between, in three ways of writing. Here each sign is a small group of words in English,
Hindi and Hindi in Latin letters, and a rule names the signs that have to be there together. No model is asked, so this
works when the model is slow, down, or has been led away by the ordinary half of the sentence.

A sign that is plainly denied ("no sweating", "पसीना नहीं") does not count, and neither does a thing of the past ("snake
bite last year, I need the insurance paper"): those go on to the model's screen as before. It can only add an alarm.
CLINICAL REVIEW NEEDED before real use: every sign and every rule."""
import re

from speech_rules import surface

_B, _E = r"(?<![\w\u0900-\u097f])(?:", r")(?![\w\u0900-\u097f])"


def _words(text):
    return "|".join(text.split("\n")).replace(" | ", "|").strip()


SIGN = {name: _words(words) for name, words in {
    "chest": r"chest|heart|seen[ae]|chh?aa?ti|dil|सीन[ाे]|छाती|दिल",
    "trouble": r"pain\w*|hurt\w*|ach\w+|burn\w*|pressure|tight\w*|heav(?:y|iness)|squeez\w*|crush\w*|jalan|jal|dard|dabaa?v|bhaa?ri\w*|jakdan|ghabraa?hat|"
               r"जलन|जल|दर्द|दबाव|भारी\S*|जकड़न|घबराहट",
    "with_heart": r"sweat\w*|jaw|left (?:arm|shoulder|hand)|breathless\w*|(?:short|out) of breath|clammy|pas+ee?n\w*|pas[iy]n\w*|jabd\w*|jabr\w*|"
                  r"ba[ay]+(?:en|e|a|i|in)? (?:haa?th|baazu|kandh\w*)|saa?ns|पसीन\S*|जबड़\S*|बा(?:एँ|एं|यें|यां|याँ|या) (?:हाथ|बाजू|बाज़ू|कंध\S*)|सां?स|साँस",
    "stool": r"stools?|motions?|potty|poop|latrine|toilet|tatti|मल|पॉटी|पोटी|लैट्रिन|लेट्रिन|टट्टी|शौच|मोशन",
    "black": r"black|tar(?:ry)?|kaal[aie]|maroon|काल[ाीे]|blood\w*|bleed\w*|khoo?n|खून|ख़ून",
    "losing": r"gidd\w*|dizz\w*|light ?headed|faint\w*|weak\w*|pale|collaps\w*|chakkar|kamzor\w*|behosh\w*|चक्कर|कमज़?ोर\S*|बेहोश\S*|पील[ाीे]",
    "vomit": r"vomit\w*|threw up|throwing up|ulti\w*|उल्टी\S*|उलटी\S*|कै",
    "blood": r"blood|khoo?n|खून|ख़ून",
    "birth": r"deliver(?:y|ed)|childbirth|gave birth|giving birth|c[- ]?section|ca?esa?rean|bach+a hone ke baad|prasav|डिलीवरी|डिलिवरी|प्रसव|बच्चा होने के बाद|सिजेरियन|ऑपरेशन से बच्चा",
    "bleeding": r"pads?|bleed\w*|blood|clots?|khoo?n|thakk\w*|पैड|खून|ख़ून|ब्लीडिंग|थक्क\S*",
    "a_lot": r"soak\w*|every (?:\w+ ){0,2}(?:hour|minutes?)|heav(?:y|ily)|a lot|lots|clots?|flood\w*|non ?stop|not stopping|har (?:\S+ ){0,2}(?:ghant\w*|minat|minute)|aadh\w* ghant\w*|"
             r"bahut|zyada|ruk nahi|bhar|हर (?:\S+ ){0,2}(?:घंट\S*|मिनट)|आध\S* घंट\S*|बहुत|ज़?्?यादा|रुक नहीं|भर|भीग\S*|थक्क\S*",
    "venomous": r"snakes?|cobras?|vipers?|kraits?|scorpions?|saa?mp|saa?n?p|naag|bich+h?[uo]o?|सांप|साँप|साप|नाग|बिच्छू|बिच्छु",
    "bite": r"bit|bites?|bitten|biting|stung|sting(?:s|ing)?|kaa?t\w*|das\w*|dank|daa?ns\w*|काट\S*|डस\S*|डंस\S*|डंक\S*",
    "expecting": r"pregnan\w*|expecting|garbh\w*|(?:months?|weeks?|mahine|hafte)(?: (?:ki|ka|se))? (?:along|pregnant|pet se)|गर्भ\S*|प्रेग्नें\S*|पेट से",
    "not_moving": r"(?:baby|child|kicks?|bach+a|bachcha)(?: \w+){0,3} (?:not|isn't|hasn't|stopped|no|nahi|nahin|nhi)(?: \w+){0,2} (?:mov\w*|kick\w*)|no (?:movement|kicks?)|"
                  r"(?:hil|ghoom|hal ?chal)(?: \w+){0,2} (?:nahi|nahin|nhi|band)|(?:हिल|घूम|हलचल|हरकत)(?: \S+){0,2} (?:नहीं|नही|बंद)",
    "cough": r"cough\w*|phlegm|sputum|spit\w*|froth\w*|foam\w*|kha+n?si|balgam|jhaa?g|खांसी|खाँसी|बलगम|झाग",
    "bloody": r"blood\w*|pink\w*|gulabi|khoo?n|खून|ख़ून|गुलाबी",
    "farm": r"pesticides?|insecticides?|weed ?killers?|herbicides?|fertili[sz]ers?|rat(?: ?kill\w*| poison)|sulph?as|celphos|paraquat|keet ?naa?shak|urea|"
            r"(?:khet|fasal|kisaan|kisan|crops?|farm|field|kee?d\w*|chuh\w*)(?: (?:wal[aie]|ki|ka|ke|me|mein|spray|marne|maarne|m[ae]r\w*)){0,3} (?:spray|dawa\w*|medicine|chemical|powder|poison|zah?ar|goli\w*)|"
            r"कीटनाशक|सल्फास|सेल्फास|यूरिया|(?:खेत|फसल|फ़सल|कीड़\S*|चूह\S*)(?: (?:वाल[ाीे]|की|का|के|में|मारने|स्प्रे)){0,3} (?:दवा\S*|स्प्रे|पाउडर|ज़?हर|गोली\S*)",
    "swallowed": r"dr[aiu]nk(?:ing)?|swallow\w*|ate|eaten|consumed|ingested|had some|took|taken|pee? (?:li|liya|lee|gay[aie])|pi (?:li|liya|lee|gay[aie])|kha (?:li|liya|lee|gay[aie])|nigal\w*|gatak\w*|"
                 r"पी (?:ली|लिया|लीं|गय[ाे]|गई)|खा (?:ली|लिया|लीं|गय[ाे]|गई)|निगल\S*|गटक\S*",
    "blade": r"knife|knives|dagger|sword|chaa?k+[uo]o?|chh?ur[aie]|talwar|bullet|gun ?shot|iron rod|saria|चाकू|चाकु|छुर[ाीे]|तलवार|सरिया|गोली लग\S*",
    "trunk": r"stomach|tummy|abdomen|belly|chest|neck|throat|back|side|ribs?|groin|thigh|pet|gard?an|gala|gale|peeth|seen[ae]|chh?aa?ti|jaangh|"
             r"पेट|गर्दन|गल[ाे]|पीठ|सीन[ाे]|छाती|जांघ|जाँघ|पसली",
}.items()}
FIND = {name: re.compile(_B + words + _E, re.I) for name, words in SIGN.items()}

# (what it may be, the signs that must all be there, how many words they may lie apart)
RULES = (
    ("heart", ("chest", "trouble", "with_heart"), 24),
    ("bleeding inside", ("stool", "black", "losing"), 24),
    ("vomiting blood", ("vomit", "blood"), 5),
    ("bleeding after a birth", ("birth", "bleeding", "a_lot"), 24),
    ("baby not moving", ("expecting", "not_moving"), 24),
    ("blood or froth coughed up", ("cough", "bloody"), 5),
    ("venomous bite", ("venomous", "bite"), 7),
    ("farm chemical", ("farm", "swallowed"), 8),
    ("deep wound", ("blade", "trunk"), 8),
)
STABBED = re.compile(_B + r"(?:was|been|got|is|he's|she's|has been) stabbed|stabbed (?:in|him|her|me|by|my)|stab wounds?" + _E, re.I)
NOT_STABBED = re.compile(_B + r"(?:(?:nobody|no ?one|none of (?:us|them)|not|wasn't|isn't|hasn't|never)(?: (?:was|is|has|been|got|being|actually|really)){0,2}) stabbed" + _E, re.I)
_NO = r"(?:no|without|denies|nor|not (?:having|any)|(?:do|does|did)(?:n't| not) (?:have|feel)(?: any)?|isn't|is not|not)"
_NAHI = r"(?:nahi|nahin|nhi|नहीं|नही)"
PAST = re.compile(_B + r"(?:years?|months?) (?:ago|back)|(?:last|previous) (?:year|month)|(?:in|since) (?:19|20)\d\d|in (?:my|his|her) childhood|long ago|"
                  r"(?:saal|sal|mahine|mahin\w*) (?:pehle|pahle)|pich+h?l?e (?:saal|sal|mahine)|bachpan|"
                  r"(?:साल|महीने|महीनों) पहले|पिछले (?:साल|महीने)|बचपन" + _E, re.I)
NOW = re.compile(_B + r"now|again|today|tonight|since|just|still|ab|abhi|aaj|phir|fir|dobara|अब|अभी|आज|फिर|दोबारा" + _E, re.I)


FINE = re.compile(_B + r"(?:(?:and|but|i am|i'm|he is|he's|she is|she's|is|am|now|all|fully|completely|totally|perfectly|quite|ab|sab|bilkul|अब|सब|बिल्कुल) )*"
                  r"(?:fine|okay|ok|well|recovered|theek|thik|ठीक)(?: (?:now|hai|hain|hoon|hu|है|हैं|हूँ|हूं))*" + _E, re.I)
FIGURE = re.compile(_B + r"(?:almost|nearly|practically) (?:had|got|have|gave (?:me|us)|giving (?:me|us)|gives (?:me|us)) (?:a |an )?(?:\w+ )?heart ?attack|dying to|"
                    r"(?:traffic|queue|line|wait\w*|bill|fees?|price|heat) (?:\w+ ){0,2}(?:kill\w*|heart ?attack)" + _E, re.I)


# "Do you treat snake bites?", "if someone is stabbed, do you take them?": about the hospital, with no patient in it.
IN_GENERAL = re.compile(r"(?:(?:hello|hi|please|just|asking|wanted to know|tell me) )*(?:(?:do|does|can|will) (?:you|the hospital|this hospital|your hospital) |is there |are there |"
                        r"(?:if|suppose|supposing|when|say) (?:someone|somebody|anyone|a person|a patient) |in case of |kya aap |क्या आप |(?:agar|maan lo) kisi |(?:अगर|मान लो) किसी )")
SOMEBODY = re.compile(_B + r"i|i'm|i've|me|my|we|our|he|she|he's|she's|him|her|his|they|them|this|mera|mere|meri|mujhe|hum\w*|us|usko|usne|wo|woh|isko|ise|now|just|abhi|"
                      r"मेरा|मेरे|मेरी|मुझे|हम\S*|उस\S*|वह|वो|इस\S*|अभी" + _E, re.I)


def not_now(said):
    """Plainly a thing of the past that is over, or a manner of speaking. Only the extra checks below ask this: the model
    has already read the whole sentence by then, and the older fixed rules have had their say."""
    from not_now import TODAY
    text = surface(said)
    if FIGURE.search(text) or IN_GENERAL.match(text) and not SOMEBODY.search(text):
        return True
    rest = FINE.sub(" ", text)
    return bool(PAST.search(rest) and not NOW.search(rest) and not TODAY.search(PAST.sub(" ", rest)))


def _denied(name):
    return re.compile(_B + _NO + r" (?:any )?(?:" + SIGN[name] + r")" + _E + "|" + _B + SIGN[name] + r") (?:(?:bhi|भी|bilkul|बिल्कुल|to|तो) )?" + _NAHI + r"(?![\w\u0900-\u097f])", re.I)


DENIED = {name: _denied(name) for name in ("with_heart", "losing", "bleeding", "blood", "bite", "trouble", "swallowed", "black", "bloody", "cough")}


def _places(name, text):
    if name in DENIED:
        text = DENIED[name].sub(lambda m: " ".join("-" for _ in m[0].split()), text)
    return [len(text[:m.start()].split()) for m in FIND[name].finditer(text)]


def _together(signs, text, apart):
    places = [_places(name, text) for name in signs]
    if not all(places):
        return False
    return any(all(any(abs(p - first) <= apart for p in found) for found in places[1:]) for first in places[0])


def found(said):
    """What the words may mean when several signs come together, or ""."""
    text = surface(said)
    if not_now(said):
        return ""
    if STABBED.search(NOT_STABBED.sub(" ", text)):
        return "deep wound"
    return next((name for name, signs, apart in RULES if _together(signs, text, apart)), "")
