import re
import unicodedata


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
# Asking for a person in any wording: a person next to a talk or connect word, or a refusal to talk to a machine.
# These are rules on purpose. A caller who wants a human must never depend on the model understanding them.
_PERSON = (r"(?:staff|receptionist|reception|front desk|help ?desk|human(?: being)?|person|people|someone|somebody|anyone|anybody|"
           r"operator|agent|representative|manager|supervisor|nurse)\b")
_MACHINE = r"\b(?:machine|robots?|bots?|computer|recording|ai)\b"
_KISI = (r"(?:kisi|insaa?n|aadmi|vyakti|staff|kar(?:a)?mchari|receptionist|reception|nurse|operator|manager|"
         r"किसी|इंसान|इन्सान|आदमी|व्यक्ति|स्टाफ|कर्मचारी|रिसेप्शनिस्ट|रिसेप्शन|नर्स|ऑपरेटर|मैनेजर)")
_YANTRA = r"(?:machine|robot|bot|computer|मशीन|रोबोट|कंप्यूटर|कम्प्यूटर)"
_NAHI = r"(?:nahi|nahin|nhi|नहीं|नही)"
SPEAK_TO_PERSON = re.compile(unicodedata.normalize("NFC", "|".join((
    rf"\b(?:speak|talk|chat) (?:(?:directly|only) )?(?:to|with) (?:(?!dr\b|doctor)\w+ ){{0,3}}?{_PERSON}",
    rf"\b(?:connect|transfer|put|pass|hand|forward|switch) (?:me|us|this call|my call|the call) (?:(?:through|over|on) )?(?:to|with) (?:\w+ ){{0,3}}?{_PERSON}",
    r"\b(?:get|give|find|bring) me (?:(?:a|an|the|some|any|real|actual|live) )*(?:human|person|receptionist|operator|agent|representative)\b(?! (?:to push|to help|who))",
    r"\b(?:want|need|prefer|like) (?:(?:a|an|the|some|real|actual|live) )*(?:human(?: being)?|receptionist|operator|live agent|representative)\b",
    r"\b(?:want|need|prefer|like) (?:a |an )?(?:real |actual |live )?person\b(?=$| please| not | instead| on )",
    r"\b(?:person|human|someone|somebody|anyone|anybody)(?: \w+){0,3} (?:i|we) (?:can|could) (?:speak|talk) (?:to|with)\b",
    r"\b(?:someone|somebody|anyone|anybody|human|person)(?: from(?: \w+){1,2})? (?:please )?(?:speak|talk) (?:to|with) (?:me|us)\b",
    r"\b(?:can|could|may|let|have|get) (?:\w+ ){0,2}?(?:a|the|any) (?:nurse|doctor) (?:please )?(?:to )?(?:speak|talk) (?:to|with) (?:me|us)\b",
    r"^(?:(?:a|an|the|real|actual|live) )*(?:person|human(?: being)?|operator|receptionist|representative|agent|customer care)(?: please)?$",
    rf"\b(?:don't|do not|dont|not|never|hate|stop|won't) (?:(?:want|like|going|to|wanna|even) )*(?:speak|talk)(?:ing)? (?:to|with) (?:(?:a|an|the|this|your) )*{_MACHINE}",
    r"(?<!are )(?<!you're )(?<!is )(?<!this )(?<!it's )(?<!i'm )(?<!am )\bnot (?:a |an )(?:robots?|bots?|recording)\b",
    r"(?:^|\b(?:please|stop) )no (?:more )?(?:robots?|bots?|recording)\b",
    # Hindi and Hinglish: "किसी से बात करनी है", "staff wale se baat karao", "मशीन से बात नहीं करनी"
    rf"(?:^| ){_KISI}(?: (?!{_NAHI}|doctor|dr\b|डॉ)\S+){{0,3}} (?:se|से)(?: (?!{_NAHI})\S+){{0,2}} (?:baat|बात) (?:kar(?:a|wa|va|ni|na)|ho sak|kar sak|करा|करव|करनी|करना|हो सक|कर सक)"
    rf"(?!\S*(?: \S+)? {_NAHI})(?!\S* (?:zaroori|ज़रूरी|जरूरी))",
    rf"(?:^| ){_KISI}(?: (?!{_NAHI})\S+){{0,2}} (?:se|से) (?:milwa|jod|connect|मिलवा|मिला द|जोड़|कनेक्ट)",
    r"(?:^| )(?:insaa?n|aadmi|staff|receptionist|nurse|इंसान|आदमी|स्टाफ|कर्मचारी|नर्स)(?: (?:wale|वाले))? (?:ko|को) (?:(?:phone|call|फ़ोन|फोन|कॉल) )?(?:bula|do\b|de do|dijiye|बुला|दो|दे दो|दीजिए)",
    rf"(?:^| ){_YANTRA} (?:se|से) (?:(?:baat|बात) )?{_NAHI}(?= (?:kar(?:ni|na)|baat|करनी|करना|बात)| *$)",
))))
_REFUSED = re.compile(r"(?:(?<!why )(?:don't|do not|dont)|didn't|not|never|no need|won't|without|needn't|do i)"
                      r"(?: (?:want|need|wish|have|like|really|going|to|even|please|you|anyone|ever)){0,4} $")


def wants_a_person(words):
    """True when the caller asks to talk to a human, in English, Hindi or Hinglish. `words` is speech_rules.surface()."""
    return any(re.search(_MACHINE, m.group()) or not _REFUSED.search(words[:m.start()].rstrip() + " ")
               for m in SPEAK_TO_PERSON.finditer(words))


# "I don't want to talk to staff, just tell me ...": the word "staff" is refused here, not asked for. Only this closed
# opening is taken off, and only before a new request. The rest gets every check a sentence of its own would get.
_NOT_STAFF = re.compile(unicodedata.normalize("NFC",
    r"(?:(?:please )?no staff|(?:i )?(?:don't|do not|dont) (?:want|need) (?:to (?:talk|speak) (?:to|with) )?(?:the |any )?staff|"
    rf"(?:mujhe |मुझे )?(?:staff|स्टाफ) (?:se|से) (?:baat|बात) {_NAHI} (?:karni|करनी)(?: hai| है)?)(?: please)? "
    r"(?=(?:just |only |please )+(?:tell me|book|cancel|check) \S|(?:bas|sirf|बस|सिर्फ|सिर्फ़) (?:\S+ ){1,4}(?:bata|batao|bataiye|बता|बताओ|बताइए)\b)"))
_ANY_PERSON = re.compile(unicodedata.normalize("NFC", rf"\b{_PERSON}|(?:^| ){_KISI}|\b(?:matron|doctor|dr|sister)\b|डॉक्टर"))


def without_refused_staff(words):
    """What is left after "I don't want to talk to staff", or None. `words` is speech_rules.surface()."""
    match = _NOT_STAFF.match(words)
    rest = match and words[match.end():]
    # "..., just tell the manager": a person is still asked for, so the whole sentence keeps its usual meaning
    return rest if rest and not _ANY_PERSON.search(rest) else None


# A request for a person with nothing else in it. Any other word may be a symptom that no screen has read,
# and only a plain request may be taken back by the caller (handoff_recovery.py). "2" is "दो" after normalize_turn.
PLAIN_REQUEST = frozenset(unicodedata.normalize("NFC", """hello hi hey ok okay yes sorry please kindly just can could may would will you i i'd i'll
    want need like prefer to with a an the some any real actual live speak talk connect transfer put get give let me us through over on someone
    somebody anyone person human being staff member receptionist reception desk front operator agent representative manager nurse now call this my
    mujhe kisi insaan insan aadmi asli wale wali ko se baat karni karna hai karao karwa karwao kara do dijiye bula ji namaste jod milwa
    मुझे किसी इंसान आदमी असली स्टाफ कर्मचारी नर्स रिसेप्शन रिसेप्शनिस्ट ऑपरेटर मैनेजर वाले वाली को से सीधे बात करनी करना है कराओ कराइए कराएँ कराएं करवा करवाइए करा
    दो दीजिए दें बुला बुलाइए जोड़ जी नमस्ते कृपया प्लीज़ प्लीज हेलो हैलो हाँ हां मिलवा 2""").split())


_NO_MACHINE = re.compile(unicodedata.normalize("NFC",
    r"\b(?:i )?(?:don't|do not|dont) (?:want|like) (?:to )?(?:speak|talk)(?:ing)? (?:to|with) (?:a |an |the |this )?(?:machine|robot|bot|computer|recording|ai)\b|"
    r"\b(?:stop )?(?:no (?:more )?|not (?:a |an ))(?:robots?|bots?|recording)\b|"
    rf"(?:^| ){_YANTRA} (?:se|से) (?:(?:baat|बात) )?{_NAHI}(?: (?:karni|karna|करनी|करना))?(?= |$)"))


def plain_request(words):
    return bool(words) and all(word in PLAIN_REQUEST for word in _NO_MACHINE.sub(" ", words).split())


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
