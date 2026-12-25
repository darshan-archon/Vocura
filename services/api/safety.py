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
    r"(?=(?:just |only |please )+(?:tell me|book|cancel|move|check) \S|(?:bas|sirf|बस|सिर्फ|सिर्फ़) (?:\S+ ){1,4}(?:bata|batao|bataiye|बता|बताओ|बताइए)\b)"))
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
