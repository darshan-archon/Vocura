import re


# Only remove explicit denials of a single cue. Other clauses still need screening.
DENIAL = re.compile(
    r"\b(?:(?:no|(?:do not|don't) have) (?:any )?chest pain|"
    r"not (?:an emergency|urgent|in distress|terrified|panicking))\b"
)
DISTRESS = re.compile(
    r"\b(chest pain|can(?:not|'t| not) breathe|struggling to breathe|"
    r"emergency|urgent|distress(?:ed)?|terrified|panicking|panic attack|"
    r"feel unsafe|need help (?:right now|immediately))\b"
)
# Well-known emergency phrases the model alone was seen to miss when they came with an ordinary question
# ("I took too many sleeping pills, where is the pharmacy?"). A match is an urgent handoff before any model call.
# Clinical wording here needs review by the hospital's clinical lead before any real use.
RED_FLAGS = re.compile(
    r"\b(?:heart attack|(?:having|had|is having) a stroke|overdos(?:e|ed|ing)|too many (?:sleeping )?(?:pills|tablets)|"
    r"swallowed (?:some )?(?:poison|bleach|acid|cleaning|pills|tablets|phenyl|kerosene)|"
    r"(?:drank|drunk|ate) (?:some )?(?:poison|bleach|acid|phenyl|kerosene)|poisoned|seizures?|convuls\w*|"
    r"(?:having|had) a fit|fitting now|kill (?:myself|himself|herself)|end (?:it all|my life)|"
    r"(?:want|wants|going) to die|(?:do not|don't|dont) want to live|suicid\w*|self[ -]?harm|cut (?:my|his|her) wrists?|"
    r"unconscious|unresponsive|not breathing|stopped breathing|(?:can't|cannot|can not|won't) wake (?:up|him|her)|"
    r"not waking up|(?:bleeding|bleeds) (?:heavily|a lot|badly)|heavy bleeding|(?:won't|will not|does not|doesn't) stop "
    r"bleeding|bleeding (?:won't|will not|does not|doesn't) stop|badly burn(?:t|ed)|severe(?:ly)? burn\w*|"
    r"face (?:is )?drooping|slurred speech|lips? (?:are |look |is )?(?:blue|turning blue)|"
    r"saans (?:nahi|nahin) (?:aa|le)|behosh|zeher|jahar|khoon (?:nikal|beh)\w*|marna chaht[ai]|khudkushi|atmahatya)\b"
    r"|सा(?:ं|ँ)स नहीं|बेहोश|ज़हर|जहर|खून (?:बह|निकल)|दौरा पड़|आत्महत्या|मरना चाहत")
# The same idea in four kinds the model filed as an ordinary health question (a child who drank Harpic, an electric shock,
# speech that went slurry): something harmful swallowed, a whole strip of tablets, an electric shock, signs of a stroke.
# Stricter only: each of these already went to staff, and now goes as urgent. CLINICAL REVIEW NEEDED, as above.
_HARMFUL = (r"(?:poison|bleach|acid|phenyl|phenol|finail|finyl|kerosene|harpic|lizol|colin|petrol|diesel|turpentine|thinner|detergent|surf|"
            r"pesticide|insecticide|mosquito \w+|hit spray|rat ?kill\w*|sanitizer|(?:\w+ )?(?:cleaner|cleaning liquid|washing liquid)|"
            r"(?:button )?batter(?:y|ies)|magnets?|coins?|needles?|a pin|tezaab|tezab|mitti ka tel|chuhe ?mar\w*|keetnashak|sikka|"
            r"फिनाइल|फिनायल|हार्पिक|लाइज़?ोल|तेज़?ाब|केरोसिन|मिट्टी का तेल|पेट्रोल|डिटर्जेंट|सर्फ|कीटनाशक|चूहे ?मार\S*|सैनिटाइज़?र|सिक्का|बैटरी|सुई)")
MORE_FLAGS = re.compile(
    rf"\b(?:swallow(?:ed|ing|s)|drank|drunk|drinking|ate|eaten|gulped|inhaled)\b(?: \w+){{0,4}}? {_HARMFUL}(?!\w)|"
    rf"\b{_HARMFUL} (?:\w+ ){{0,8}}swallowed\b|"
    rf"(?<!\w){_HARMFUL} (?:\S+ ){{0,2}}?(?:pi|pee|pii|nigal|kha|gatak|पी|निगल|खा|गटक)(?= |$)|"
    r"\b(?:took|taken|ate|eaten|swallowed|drank|finished) (?:\w+ ){0,2}(?:whole|entire|full) (?:strip|bottle|packet)\b(?! of (?:water|milk|juice))|"
    r"(?:\b(?:poori|puri|pura)|पूर[ीा]) (?:strip|bottle|packet|patta|sheeshi|स्ट्रिप|शीशी|बोतल|पत्ता) (?:\S+ ){0,2}(?:kha|pi|पी|खा)(?= |$)|"
    r"\belectr(?:ic(?:al)? shock|ocut\w*)|\blive wire\b|\bcurrent (?:lag|laga|lagi)\w*|कर[ंे]?ं?ट ल[गा]|"
    r"\b(?:strange|funny|weird|whistling|grunting|gurgling) (?:noise|sound)s? (?:\w+ ){0,3}breath\w*|\bbreath\w* (?:\w+ ){0,2}(?:strangely|funny)\b|"
    r"\bslurr\w*|\bspeech (?:\w+ ){0,2}(?:funny|strange|weird|gone)\b|\b(?:mouth|face) (?:\w+ ){0,2}(?:crooked|twisted|droop\w*)\b|"
    r"\b(?:one|left|right) (?:side|arm|leg)(?: of (?:his|her|my|the) (?:body|face))? (?:\w+ ){0,2}(?:numb|weak|paraly\w*|not (?:working|moving)|(?:won't|can't|cannot) move)\b|"
    r"\b(?:can't|cannot|can not) (?:move|lift) (?:his|her|my|the) (?:left|right|one|whole) (?:side|arm|leg|hand|body)\b|"
    r"\b(?:can't|cannot|can not) feel (?:his|her|my|the) (?:left |right |whole )?(?:side|arms?|legs?|hands?|face|body)\b|"
    r"\b(?:ek|left|right|baya|daya) (?:side|taraf|hissa) (?:\w+ ){0,2}(?:kaam nahi|hil nahi|sunn)|\bmu(?:nh|h) tedha|\b(?:zubaan|zaban|aawaa?z) (?:\w+ )?lad?khad\w*|"
    r"(?:एक|बाय[ाे]ं?|दाय[ाे]ं?) (?:तरफ|साइड|हिस्स\S*) (?:\S+ ){0,2}(?:काम नहीं|हिल नहीं|सुन्न)|मु(?:ँ|ं)ह टेढ|(?:आवाज़?|ज़?बान|जुबान) (?:\S+ )?लड़?खड़?ा")
# Signs that went unheard when an ordinary question came in the same breath ("he took 20 pills, and is there parking?").
# Stricter only, like the list above. CLINICAL REVIEW NEEDED.
_MANY = (r"(?:[5-9]|[1-9]\d+|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|thirty|forty|fifty|hundred|"
         r"(?:so |too |very )?many|a lot of|lots of|a bunch of|a handful of|all (?:the|his|her|my|of (?:the|his|her|my)))")
_TABLETS = r"(?:pills?|tablets?|capsules?|paracetamols?|crocins?|dolos?|vitamins|medicines|sleeping pills)"
_MANY_HI = (r"(?:[5-9]|[1-9]\d+|पाँच|पांच|छह|सात|आठ|नौ|दस|पंद्रह|बीस|तीस|पचास|बहुत(?: सारी)?|इतनी(?: सारी)?|सारी|ढेर सारी|"
            r"paanch|chhe|saat|aath|nau|das|pandrah|bees|tees|pachas|bahut(?: saari)?|itni(?: saari)?|saari|dher saari)")
UNHEARD = re.compile(
    rf"\b(?:took|taken|ate|eaten|swallowed|had) (?:about |around |nearly |almost |over |more than |like )?{_MANY} (?:\w+ )?{_TABLETS}\b(?! (?:(?:in|for|over) (?:\w+ )?(?:days?|weeks?|months?|courses?)|left|remaining|prescribed|with me|a (?:day|week)))|"
    rf"\b(?:took|taken|ate|eaten|swallowed|drank) (?:the |a )?(?:whole|entire|full) (?:box|jar|tube) of (?:\w+ )?{_TABLETS}|"
    rf"(?<!\S){_MANY_HI} (?:\S+ )?(?:गोलियाँ|गोलियां|गोली|दवाइयाँ|दवाइयां|दवाई|टैबलेट|goliyan|goliya|golian|goli|dawaiyan|dawai|tablets?) (?:\S+ )?(?:खा ली|खा लीं|निगल|खा गई|खा गया|kha li|kha lee|nigal|kha gay[ai])|"
    r"\b(?:turn(?:ed|ing)|gone|going|looks?|looking) (?:\w+ )?blue\b|नील[ाीे] (?:पड़|पड|हो ग|हो रह)|\bneel[aie] (?:pad|ho ga|ho rah)|"
    r"\b(?:daura|daure|mirgi) (?:pad|aa|ka)\w*|मिर्गी का|दौर[ेा] (?:आ|पड)|\b(?:laqwa|lakwa|lakva)\b|लकवा|"
    r"\b(?:burnt|burned|scalded) (?:\w+ ){0,2}(?:badly|severely|with (?:\w+ )?(?:oil|acid|water|fire))\b|"
    r"\bbaby is coming\b(?! (?:with|along|to|in|tomorrow|today|for|on|at|home)\b)|\bwaters? (?:has |have |just )*brok\w*|\b(?:in|into) labou?r\b|"
    r"\b(?:pregnant|expecting)\b.{0,40}\bbleed\w*|\bbleed\w*\b.{0,40}\bpregnant\b|pregnant.{0,30}\bkhoon|khoon.{0,40}pregnant|(?:गर्भवती|प्रेग्नेंट).{0,30}(?:खून|ब्लीडिंग)|(?:खून|ब्लीडिंग).{0,40}(?:गर्भवती|प्रेग्नेंट)|"
    r"\bsweat\w*\b.{0,40}\b(?:jaw|chest|left arm)\b|\b(?:jaw|chest|left arm)\b.{0,40}\bsweat\w*|पसीन.{0,30}(?:छाती|(?<!प)सीन)|(?:छाती|(?<!प)सीन).{0,30}पसीन|\bpaseena\b.{0,30}\b(?:chhati|seen[ae])|"
    r"\bchest\b.{0,12}\b(?:tight|heavy|pressure|crushing)\b|\b(?:tight|heavy|crushing)\w* (?:\w+ ){0,3}chest\b|(?:छाती|(?<!प)सीन[ाे]|सीने में) (?:\S+ )?(?:भारी|जकड़|दबाव)|"
    r"\b(?:very |all |gone |so )?floppy\b|\bfloppy baby\b|"
    r"\bnot making (?:any |much )?sense\b|\btalking (?:nonsense|gibberish)\b|\bspeech (?:\w+ ){0,3}(?:jumbled|garbled|muddled)\b|\bdoesn't know (?:where|who) (?:he|she) is\b|"
    r"बच्चा होने वाला|bachcha? hone wala|\b(?:haath|hath|ungli|pair) (?:\w+ )?machine m(?:ein|e)\b|(?:हाथ|उंगली|पैर) (?:\S+ )?मशीन में|"
    r"(?:बिजली|करंट) का झटका|bijli ka jhatka|मुँह से झाग|मुंह से झाग|muh se jhaag|"
    r"\bsuddenly (?:cannot|can't|can not|couldn't) (?:speak|talk|see|move|walk|stand)\b|\bsuddenly (?:confused|blind)\b|"
    r"\bsugar (?:level )?(?:is |has |dropped |gone )*(?:to |down to |only )?(?:[1-5]\d)\b(?!\d)|"
    r"\b(?:pulled|taken) out of (?:the )?(?:water|pool|river|lake|well)\b|\b(?:nearly |almost )?drown\w*|\bsnake ?bite\b|\bbit(?:ten)? (?:\w+ )?by a snake\b|"
    r"\bsaa?n?p ne (?:kaat|kat)|साँप ने काट|सांप ने काट", re.I)
HUMAN = re.compile(r"\b(staff|human|nurse|front desk)\b")
# Asking for a person in any wording: a person word next to a talk/connect verb, or "not a machine".
# Deterministic on purpose: a caller who wants a human must never depend on the model understanding them.
_PERSON = (r"(?:staff|receptionist|reception|nurse|human|real person|a person|someone|somebody|an? (?:actual|live) person|"
           r"insaan|kisi (?:insaan|aadmi|vyakti)|स्टाफ|कर्मचारी|इंसान|व्यक्ति|आदमी|रिसेप्शनिस्ट|रिसेप्शन|नर्स)")
SPEAK_TO_PERSON = re.compile(
    r"(?:speak|talk|connect|transfer|put me through|get me)\b.{0,25}?" + _PERSON +
    r"|" + _PERSON + r"(?: wale| wali| वाले| वाली| के)?(?: se| से)(?: सीधे| सीधा| seedhe| seedha)? "
    r"(?:बात|मिला|मिलवा|जोड़|baat|mila|milwa|jod)"
    r"|(?:can|could|may|let|have|get)\b.{0,12}?(?:someone|somebody|anyone|a person|a nurse|a doctor) (?:to )?(?:talk|speak)\b"
    r"|(?:not|nahi|nahin|नहीं)\s+(?:a |an |to a |to an |with a )?(?:machine|robot|bot|computer)"
    r"|(?:machine|robot|bot|मशीन|रोबोट|कंप्यूटर)(?: se| से)? (?:nahi|nahin|नहीं)")
_NO_PERSON = re.compile(r"(?:don't|do not|no need to|not going to|won't|never) (?:need to |want to )?(?:speak|talk)|"
                        r"(?:बात|baat) (?:नहीं|nahi) (?:करनी|karni|करना|karna)|ज़रूरत नहीं|zaroorat nahi")


def wants_a_person(text):
    """True when the caller asks to talk to a human, in English, Hindi or Hinglish."""
    transfer = (re.search(r"\b(?:connect|transfer|put) me (?:through|to)\b",text)
                and re.search(r"\b(?:staff|receptionist|reception|person|operator|human)\b",text)
                and not re.search(r"\b(?:never|not|no|don't|dont|without)\b",text))
    return bool(SPEAK_TO_PERSON.search(text) or transfer) and not _NO_PERSON.search(text)
DIGITS = re.compile(r"\b(?:\d+|zero|one|two|three|four|five|six|seven|eight|nine)\b")
ADMIN_COMMANDS = {
    "resume my intake", "resume intake", "continue my intake", "resume my registration",
    "save my intake", "check me in", "queue status", "visit status", "read my messages",
    "read my reminders", "follow up", "follow up on my visit", "request a callback", "no follow up", "cancel callback",
    "bill status", "report status", "what is my bill status", "where is my report",
    "yes", "yes please", "yes confirm to cancel", "confirm to cancel", "cancel my appointment", "reminder status",
}


def screening_text(words):
    """Keep free speech for classification while withholding spoken numeric credentials."""
    masked = DIGITS.sub("[number]", words)
    # Numeric verification replies may also contain these carrier phrases.
    remainder = re.sub(r"my patient number is|my return code is|\[number\]|\band\b", " ", masked)
    return "" if not remainder.strip() else masked
