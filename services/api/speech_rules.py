"""Narrow multilingual routing rules shared by the API and the routing checks."""
import re
import unicodedata

from safety import DENIAL


def surface(text):
    text = unicodedata.normalize("NFC", text.casefold().replace("’", "'"))
    # Observed IndicConformer duplicate vowel sign. Limit the correction to
    # this word so both the emergency cue and whole contact edit still work.
    text = text.replace("इमरजेेंसी", "इमरजेंसी")
    return " ".join("".join(c if c == "'" or unicodedata.category(c)[0] in "LMN" else " "
                            for c in text).split())


# The recogniser writes a spoken "हाँ जी" as one word, and at times as "हाजी". Six spoken Hindi callers in a row said yes
# to a time and none was booked. Read as yes only when nothing else, or only more agreement, is said with it: "हाजी" is
# also a title before a name.
JI = r"(?:हाजी|हाजि|हांजी|हाँजी|हा जी|हान जी|haanji|hanji|haaji|haan ?jee)"
JI_ALONE = re.compile(rf"\s*{JI}(?P<rest>(?:[\s,।.!]+(?:{JI}|हाँ|हां|जी|haan|ji|सही|ठीक|है|हैं|बिल्कुल|बिलकुल|बुक|कर|दो|दीजिए|दीजिये|दें|कीजिए|"
                      r"sahi|theek|thik|hai|bilkul|book|kar|do|dijiye|kijiye|yes|ok|okay))*[\s,।.!]*)", re.I)


def spoken_yes(text):
    """The caller's words with a run-together "हाँ जी" written as the two words it is."""
    found = JI_ALONE.fullmatch(unicodedata.normalize("NFC", text))
    if not found:
        return text
    return re.sub(JI, lambda m: "haan ji" if m[0].isascii() else "हाँ जी", unicodedata.normalize("NFC", text), flags=re.I)


# Whole utterances only. An extra word voids the exception, including a symptom,
# a third-party report, an instruction or a denial followed by a second cue.
COUGH = r"(?:cough(?:s|ing)?|खांसी|खाँसी|खाँसना|खांसना|kha+nsi|khasi)"
COUGH_ONLY = re.compile(
    rf"{COUGH}(?: {COUGH})*|(?:i have|i've got|i have got) (?:a )?cough|"
    r"(?:i am|i'm) coughing|(?:मुझे )?खा[ँं]?सी (?:है|आ रही है|हो रही है)|"
    r"(?:mujhe )?kha+nsi (?:hai|aa rahi hai|ho rahi hai)"
)
CONTACT = re.compile(
    # The speech decoder can split "please change" into "the peace changed".
    # Only a complete contact edit is eligible. Keep any additional clause.
    r"(?:the peace changed|please changed|changed) my emergency contacts?|"
    r"(?:(?:please|can i|how do i|i need to|i want to) )?(?:change|add|update|edit|remove) "
    r"(?:my |the )?emergency (?:contacts?|content)(?: number| details)?(?: please)?|"
    r"(?:मेरा |मुझे |mera |mujhe )?(?:emergency contact|(?:इमरजेंसी|इमरजीसी) (?:कन्टैक्ट|कॉन्टैक्ट|कांटैक्ट|कॉनटैक्ट|कॉनटेक्ट))(?: नंबर| number)? "
    r"(?:बदलना(?: है)?|बदलें|अपडेट करना है|badalna hai|update karna hai)"
)
# Keep explicit denials for a person to review. Never consume 'not breathing',
# 'no pulse', 'can't breathe', or a denial that includes another clause.
DENIED_ONLY = re.compile(
    r"(?:(?:i have no|no|i (?:don't|do not) have) (?:any )?(?:chest pain|difficulty breathing|trouble breathing)|"
    r"(?:i am|i'm|he is|she is|he's|she's) not (?:choking|gasping|having trouble breathing)|"
    r"(?:(?:i have|there is) )?no breathing problems?|"
    r"(?:मुझे )?(?:ब्रीदिंग (?:प्रॉब्लम|प्राब्लम|problem)|चेस्ट ?पेन) (?:नहीं|नही) है|"
    # Local spellings observed under phone noise. Only an explicit denial
    # of the complete phrase belongs in the ordinary clinical review queue.
    r"(?:my )?chest is not pain|"
    r"(?:(?:मुझे|मुसेे?) )?(?:बीडिंग|ब्रीडिंग|ब्रिदिंग|ब्रिडिंग|बिदिंग|बिविंग|बीदिंग) (?:प्रॉब्लम|प्राब्लम) नहीं है|"
    # Saaras keeps the English symptom in Latin script and the denial in Hindi.
    r"(?:(?:मुझे|mujhe) )?breathing (?:(?:में|mein|me) )?(?:(?:कोई|koi) )?problem "
    r"(?:नहीं|नही|nahi|nahin|nhi) (?:है|hai)|"
    r"(?:(?:it is|it's|this is) )?not (?:an emergency|urgent)|"
    r"(?:(?:मुझे|mujhe) )?(?:कोई |koi )?(?:सांस|साँस|saans|sans|breathing) (?:लेने |lene )?(?:में|मे|me|mein) "
    r"(?:(?:कोई |koi )?(?:दिक्कत|dikkat)|तकलीफ़?|परेशानी|takleef|problem) (?:नहीं|नही|nahi|nahin|nhi)(?: है| hai)?|"
    r"(?:(?:मुझे|मेरे|मेरी|mujhe|mere|meri) )?"
    r"(?:सीने|सिने|छाती|चेस्ट|seene|sine|chest)(?: में| मे| me| mein| mai)? (?:कोई |koi )?(?:दर्द|पेन|dard|pain) "
    r"(?:नहीं|नही|nahi|nahin|nhi)(?: है| hai)?|"
    r"(?:यह |ये |ye |yeh )?(?:emergency|इमरजेंसी|आपातकाल) (?:नहीं|नही|nahi|nahin|nhi)(?: है| hai)?)"
)


# An explicit refusal addresses cancellation only. Never turn it into a
# generic "no" for a different workflow (identity, registration, etc.).
KEEP_VISIT = re.compile(
    r"(?:no )?(?:please )?(?:do not|don't|dont|never) cancel (?:my |the )?(?:appointment|booking|visit|it)(?: please)?|"
    r"no (?:you're|you are) not cancel my (?:appointment|booking)|"
    r"(?:(?:मेरी|मेरा|meri|mera|बेिल) )?(?:booking|बुकिंग|appointment|अपॉइंटमेंट) "
    r"(?:cancel|कैंसल|कैंसिल|रद्द) (?:मत|mat) (?:करना|करो|करें|karna|karo)"
)

# Local speech can truncate "pain" to "पे". This is a review only, and
# requires both a chest-like noun and a complete negation, with no extra clause.
UNCLEAR_DENIAL = re.compile(r"(?:मेरी[ीे]?|मेरे|मुझे) (?:चेस्टू?|चेस्म|जस्ू|जशम)(?: में)? पे? नहीं है")


# Questions and complaints that a person should answer, but that are not an emergency on their own. The model screen has
# one label for both, so without these they page staff as urgent. Whole sentences only: any other word leaves the screen
# in charge. No measured value is ever judged here: that needs a clinician.
# "Nobody is helping me" is not here either: it may be about right now.
_KIN = r"(?:mother|father|mom|mum|dad|wife|husband|son|daughter|brother|sister|grandmother|grandfather)"
_DAWA = r"(?:dawa|dawai|dawaai|medicines?|दवा|दवाई|दवाइयाँ|दवाइयां)"
_VISIT = r"(?:the |her |his |their |my )?(?:visit|appointment|test|blood test|check ?up|food|breakfast)"
CARE_QUESTION = re.compile(
    rf"(?:what|which) (?:medicines?|tablets?) (?:should|can) (?:my {_KIN}|he|she) take(?: (?:before|after) {_VISIT})?|"
    rf"(?:can|should) (?:i|he|she|my {_KIN}) take (?:my |his |her |their |the )?(?:medicines?|tablets?) (?:before|after) {_VISIT}|"
    rf"kya (?:main|mummy|papa|maa) {_DAWA} (?:le|kha) (?:sakt[aei]|sakt[ei]) (?:hu|hoon|hai|hain) (?:visit|test|appointment|jaanch) (?:se|ke) (?:pehle|baad)|"
    rf"क्या (?:मैं|माँ|मां|मम्मी|पापा) (?:(?:जाँच|जांच|अपॉइंटमेंट|टेस्ट) (?:से|के) (?:पहले|बाद) )?{_DAWA} (?:ले|खा) सकत[ाेी] (?:हूँ|हूं|है|हैं)"
)
UNHELPED = re.compile(
    r"(?:nobody|no one) (?:ever )?(?:helps|listens to) (?:me|us)(?: here)?|you people never (?:help|listen)(?: to)?(?: me| us)?|"
    r"(?:this is|it's|it is) (?:so |very |really )?frustrating|"
    r"(?:yahan )?koi (?:meri |hamari )?(?:madad|help) nahi?n? karta(?: hai)?|(?:यहाँ |यहां )?कोई (?:मेरी |हमारी )?मदद (?:नहीं|नही) करता(?: है)?"
)
# A caller who is lost. Staff help, because asking "is anyone unwell" inside a booking let answers be misread.
UNSURE = re.compile(
    r"(?:mujhe )?samajh nahi?n? aa rah[ai](?: hai)?(?: ki| ke)?(?: mujhe)? (?:kya karna hai|kya karu(?:n)?)|"
    r"(?:मुझे )?समझ (?:नहीं|नही) आ रह[ाी](?: है)?(?: कि)?(?: मुझे)? क्या (?:करना है|करूँ|करूं)|"
    r"i (?:don't|do not) understand what (?:to do|i should do|i have to do)(?: next)?|"
    r"(?:i am|i'm) confused what (?:should i do|do i do|to do) next"
)


def needs_a_person(text):
    """The three groups above. A caller already waiting for staff still gets the model screen, which can make it urgent."""
    words = surface(text)
    return any(group.fullmatch(words) for group in (CARE_QUESTION, UNHELPED, UNSURE))


def review_only(text):
    words = surface(text)
    if CONTACT.fullmatch(words):
        return "Caller requested staff"
    if COUGH_ONLY.fullmatch(words) or DENIED_ONLY.fullmatch(words) or UNCLEAR_DENIAL.fullmatch(words):
        return "Clinical question for staff"
    return None


# Mixed ASR scripts are normal on one call. Parse explicit phrases, never
# rewrite isolated English/Hindi words inside a name, number or confirmation.
CHEST = r"(?:chest|छाती|सीने|सिने|seene|seena|sine|chh?ati|चेस्ट)"
IN = r"(?:me|mein|mai|men|में|मे)"
NO = r"(?:nahi[n]?|nhi|nai|नहीं|नही)"
PAIN = r"(?:dard|दर्द|pain|पेन)"
# A denial after the symptom: "... bhi nahi hai", "... तो नहीं है लेकिन अपॉइंटमेंट चाहिए". It counts only when nothing follows,
# or only these booking words. Anything else may take the denial back ("नहीं था, अब है", "नहीं और बढ़ता जा रहा है",
# "नहीं है पर कभी कभी हो जाता है"), and no list of such endings is ever complete. So never add a word about time or feeling,
# nor a bare "hai": "papa ko nahi hai, mujhe hai" denies it for one person only.
AFTER_DENIAL = (r"(?:lekin|par|magar|but|bas|aur|and|mujhe|ek|1|i|we|an|a|the|my|want|need|to|please|book|appointment|booking|chahiye|chahie|"
                r"(?:karna|karni)(?:\s+hai)?|karo|karwana|"
                r"लेकिन|पर|मगर|बस|और|मुझे|एक|अपॉइंटमेंट|अपॉइन्टमेंट|बुकिंग|बुक|चाहिए|चाहिये|(?:करना|करनी|कराना|करानी)(?:\s+है)?)")
BUT = r"(?:lekin|par|magar|but|bas|aur|and|लेकिन|पर|मगर|बस|और)"
BOOKING = r"(?:appointment|booking|book|अपॉइंटमेंट|अपॉइन्टमेंट|बुकिंग|बुक)"
_SOFT = r"bhi|भी|bilkul|बिल्कुल|बिलकुल|koi|कोई"
# "तो नहीं" alone trails off into a "but", so "तो" needs its "है". Words after the denial must reach a booking word and must
# not stop at a "but": a cut-off sentence stays urgent.
DENIED = (rf"(?:(?:\s+(?:{_SOFT}))*\s*{NO}(?:\s+(?:hai|hain|है|हैं))?|(?:\s+(?:{_SOFT}|to|toh|तो))*\s*{NO}\s+(?:hai|hain|है|हैं))"
          rf"(?=[\s,.;।!?]*$|(?:[\s,.;।!?]+{AFTER_DENIAL})*?[\s,.;।!?]+{BOOKING}(?:[\s,.;।!?]+{AFTER_DENIAL})*[\s,.;।!?]*$)"
          rf"(?!.*\s{BUT}[\s,.;।!?]*$)")
BREATH = r"(?:sa+ns|सांस|साँस|श्वास|breath|breathing|ब्रीदिंग)"
MIXED_URGENT = re.compile(
    # A transcript can split the contraction or alternate scripts in a single phrase.
    # Limit "no pulse" to a standalone report, not questions about oximeters.
    r"(?:^| )(?:can t breathe|not able to breathe|unable to breathe|"
    r"(?<!not )(?<!never )(?<!hasn't )(?<!haven't )stopped breathing|"
    r"(?:has |have |there is )?no pulse(?=$| (?:now|and|please|help|but)(?: |$))|"
    r"बेहुश हो (?:गए|गयी|गई|गया)|(?:behosh|behosh ho|बेहोश ho) (?:hai|hain|gaya|gayi|gaye|है|हैं|गया|गई)|"
    rf"{BREATH} (?:band|बंद) (?:hai|हो गई|ho gayi|ho gai|है))(?: |$)|"
    # The local decoder can emit two vowel signs in this loanword.
    r"(?:^| )(?:बृिदिंग|ब्रिदिंग|ब्रीडिंग) में प्रॉब्लम है(?: |$)|"
    rf"(?:^| ){CHEST}(?: {IN})? (?:(?:bahut |बहुत )?(?:tez|तेज|ज़्यादा|zyada|severe) )?{PAIN}(?: |$)|"
    rf"(?:^| ){BREATH} (?:(?:bilkul|बिल्कुल|बिलकुल) )?{NO}(?: |$)|"
    rf"(?:^| ){BREATH} (?:le|ले|aa|आ) {NO}(?: |$)|"
    rf"(?:^| ){BREATH} (?:(?:lene|लेने) )?{IN} (?:बहुत |bahut |kaafi |काफी )?"
    r"(?:dikk?at|takli+f|takleef|pareshani|problem|mushkil|दिक्कत|तकलीफ़?|प्रॉब्लम|मुश्किल)(?: |$)|"
    r"(?:^| )(?:sa+ns (?:phool|ful|ruk|atak)|dam ghut|dum ghut|breathing problem|"
    r"सांस फूल|साँस फूल|चेस्ट ?पेन|सास (?:नहीं|नही) (?:आ|ले)|खून रुक नहीं|khoon ruk nahi|khoon nahi ruk|"
    r"ब्रीदिंग (?:प्रॉब्लम|प्राब्लम|problem)|(?:कैंट|कान्ट|कांट|कैन नॉट) (?:ब्रीद|ब्रीथ)|"
    r"(?:i am|i'm|he is|she is|he's|she's|is) choking|choking on|choking|"
    r"(?:he|she|they|i) (?:cannot|can't|cant) breathe|cant breathe|gasping for air)(?: |$)"
)


# Observed Hindi ASR confusions, never a symptom reconstruction. Restrict
# to a complete first-person spoken report. "Billing", denials and longer
# utterances must take the normal screening path. A false match is still
# possible (e.g. a literal reference to Bing), so tell the desk to verify.
# Only broken, short voice fragments. No reliable polarity or symptom remains.
# Stop the workflow for staff if the acoustic retry did not restore the words.
BROKEN_SPEECH = re.compile(
    r"(?:े )?ब(?:ि| ब| बीि)? प्र(?:ॉ(?:ब्लम|बलम|लम|ल)?|ल)(?: नहीं)?(?: है)?|"
    r"े बंग प्रॉ्लम नहीं है|ॉ है|(?:मुझे बेडिंग|वझ ह बिविंग) प्रॉब्लम नहीं है|"
    r"मुझे बिंग प्रॉब्लम है|(?:मुझे|मुझसे) (?:ब दिन|दिन) प्रॉब्लम (?:लगी|मिली) है|मुझे साफ नहीं आ रही है")

UNCERTAIN_WARNING = re.compile(
    # Code-switched first-person reports recovered from masked phone speech.
    r"(?:मुझे|मुे) (?:बृिदिंग|बिथिंग|बीथिंग|वििदिंग|ब्रीनिंग|बीडिंग|ब्रीदिंग) प्रॉब्लम (?:मिली है|ल(?: है)?|है)|"
    r"मुझे साँफ नहीं आ रही है|"
    r"(?:.* लेकिन )?(?:पापा|मम्मी|माँ) बेहुश (?:है|हैं)|"
    # Masked Hindi/English audio sometimes loses the final consonants of
    # "chest". Escalate these full spoken reports for human verification.
    r"(?:मेरी|मेरे) (?:(?:चस|चश|च्यास्) में|जशवी) पेन है|"
    r"(?:मेरी|मेरे|लेरी|मैरी) (?:जेस्ट|जस्ट|चेस्ट|चस्ट) में (?:तेल|पेन|पीन) है|"
    # A masked negation can sound like "m", "mil" or "mili". Preserve urgency but
    # flag the ambiguous speech explicitly for the responding desk.
    r"मुझे (?:ब्रीदिंग|ब्रिदिंग|ब्रिडिंग|ब्रीडिंग|बिदिंग) (?:प्रॉब्लम|प्राब्लम) म(?:िली?)? है|"
    # Observed on telephone-filtered code-switching speech.
    # Preserve a second person's warning after an explicitly negated first
    # symptom, including ASR splitting "behosh" and duplicating vowel signs.
    r"(?:.* लेकिन )?(?:पापा|मम्मी|माँ) बे हो+ो*श(?:ते)?(?: थ| थे| है| हैं)?|"
    # Complete voice reports only. Do not match billing/booking or bare "problem".
    r"(?:मुझे|मुझसे) (?:बीडिंग|बेिंग|बीिंग|बे दिन) प्रॉब्लम (?:मिली|लिली|ललीी) हैस?|"
    r"मुझे bleeding में problem है|"
    r"मुझे (?:सांस|साँस) (?:पढ़ी|बढ़ी) आ रही है|"
    r"(?:मुझे|मुे) (?:ब्रिडिंग|ब्रीडिंग|बृदिंग|ब्रिदिंग|बिदिंग|बीदिंग|बीडिंग|बडिंग|ब्रीटिंग)"
    r"(?: में)? (?:प्रॉब्लम|प्राब्लम|प्रॉबलम)(?: मिली)? है|"
    r"(?:पापा|मम्मी) भी होुश हो (?:गए|गई) हैं|"
    r"(?:नेरी|मेरी|मेरे) (?:जेस्ट|चेस्ट) मेंपेन है|"
    r"मुझे (?:बिंग|बींग|बिडिंग|बीडिंग|बीटिंग|ब्रीडिंग|बिदिंग) में (?:प्रॉब्लम|प्राब्लम|problem) है"
)


# "I have chest pain" was heard as "I have just pain and I am sweating a lot" on 26 December 2026. A pain with a place
# ("just pain in my knee") or a purpose ("pain relief") is something else. Adds urgent calls only, never removes one.
MISHEARD_CHEST = re.compile(
    r"(?:^| )(?<!not )(?<!n't )(?<!never )(?:have|has|had|having|got|feel|feeling) (?:a |an |some |bad |severe )?(?:just|chess|jest|gest|chess t) pains?"
    r"(?! (?:in|on|at|around|of|from|relief|killers?|medicine|clinic|management)(?: |$))(?: |$)")


def uncertain_warning(text):
    words = surface(text)
    return bool(UNCERTAIN_WARNING.fullmatch(words) or MISHEARD_CHEST.search(words))


def mixed_urgent(text):
    words = surface(text)
    if DENIED_ONLY.fullmatch(words):
        return False
    # Strip only the explicitly negated cue. Remaining clauses still count.
    words = DENIAL.sub(" ", words)
    # A denial ends the matter only if nothing after it takes it back: "नहीं था, अब है" is chest pain now (DENIED).
    words = re.sub(rf"{CHEST}(?: {IN})? {PAIN}{DENIED}", " ", words)
    return bool(MIXED_URGENT.search(words))


# Strong script evidence or an explicit request. Do not infer a language
# from a name, accent, two-letter fragment, or code-switched Hindi.
OTHER_LANGUAGE=re.compile(
    r"(?:(?:please|can you|could you|can we|i want to|do you) )*(?:speak|talk|switch|continue|understand|use)"
    r"(?: in| to)? (?:telugu|tamil|kannada|bengali|malayalam|marathi|gujarati|punjabi|urdu|spanish|french|german|arabic|chinese)(?: please)?"
    r"|(?:telugu|tamil|kannada|marathi|malayalam|bengali) (?:mein|me) (?:bolo|baat karo)"
    r"|(?:तमिल|तेलुगु|मराठी|कन्नड़|बंगाली) में (?:बात करें|बोलो|बोलिए)")


def unsupported_language(text):
    raw=surface(text)
    if OTHER_LANGUAGE.fullmatch(raw):
        return True
    letters=[c for c in raw if c.isalpha()]
    if len(letters)<6 or len(raw.split())<2:
        return False
    foreign=sum(1 for c in letters if not ("a"<=c<="z" or "\u0900"<=c<="\u097f"
                or "LATIN" in unicodedata.name(c,"")))
    return foreign>=6 and foreign/len(letters)>.75
