"""Compositional office language for small, closed administrative turns.

A frame describes the topic, never identity, permission, or a safety verdict.
Use whole-turn coverage, including words on either side of an aside. An
unexplained token leaves the existing open-language screens in charge.
"""
from dataclasses import dataclass
import re

from speech_rules import surface
import spoken_time


def vocabulary(text):
    return frozenset(surface(text).split())


LINK = vocabulary("""a an the my i'm i me with for of in on at to by you is are was this that there it have has
    could would can should will do did does please thanks thank and also just now already again first before
    ji main mai mera meri mere mujhe kya ye yeh wo hai hain hoon hun ka ki ke ko se liye mein me par aur
    ab abhi bhi bas hi pehle phir fir ek baar bar wala wali wahi yahi yahan hai tha
    मैं मेरी मेरा मेरे मुझे अपनी अपना अपने क्या वह ये यह इस इसी यही है हूँ हैं था के की का को के लिए से में पर और भी
    जी अभी फिर पहले एक बार ही तो बस तक कृपया वाला वाली""")
VISIT = vocabulary("""visit appointment slot choice booking booked doctor doctor's dr name day date time selected latest
    appt doctor naam samay waqt din tarikh tareekh kitne baje booking
    समय दिन नाम डॉक्टर तारीख तारीख़ बजे अपॉइंटमेंट अपॉइन्टमेंट अपॉइंटमेन्ट मुलाकात बुकिंग तय नया नई""")
READ = vocabulary("""read back repeat remind tell say check which who what when again details
    suna sunao batao bata bataiye batana dohra dohrao bataye kaun kab kitne
    बता बताओ बताइए बताएं बताना दोहरा दोहराओ दोहराएं दोहराएँ दोबारा कौन कब कितने""")
READ_REQUEST = vocabulary("""repeat remind read tell say check suna sunao batao bata bataiye batana dohra dohrao bataye
    बता बताओ बताइए बताएं बताना दोहरा दोहराओ दोहराएं दोहराएँ दोबारा""")
SAY = vocabulary("""please once more out including down up hang write writing diary note down want know
    sorry again let latest final selection current readback confirm book yet not no don't do
    do na dijiye dein dena karna kar karo nahi nahin mat haan ha
    final timing surname look just listed what's किस पास कितने जाना होगा पहले कहने बता अब दीजिए दें देना दो ज़रा जरा कर करा करना पक्का बुक हाँ हां नहीं मत तरफ़ तरफ से लिख रहा रही डायरी""")
WHEN = vocabulary("""today tomorrow morning afternoon evening am pm at
    kal aaj subah shaam dopahar आज कल सुबह शाम दोपहर""")
YES = vocabulary("""yes yep confirm book go ahead haan han karo kijiye dijiye pakka
    हाँ हां बुक पक्का कन्फर्म कंफर्म करें कर दीजिए दें""")
RECORD = vocabulary("""registration register registered reregister record records number id patient mrn
    report reports results file card lab report parchi panjikaran number purana purani
    पंजीकरण रजिस्ट्रेशन नंबर नम्बर मरीज़ मरीज रिकॉर्ड फाइल रिपोर्ट जाँच जांच नतीजे रिजल्ट""")
LOOKUP = vocabulary("""lost misplaced forgot forgotten need find locate ready available status duplicate again
    kho khoya gaya gayi chuka kara karaya ilaaj pehle karna padega padegi dobara dhoondhna milega
    खो गया गई चुका पर्ची पहले फिर कराना पड़ेगा तैयार आई आया हुआ हुई देख सकते मिल सकता ढूँढ नहीं या""")
QUEUE = vocabulary("""person anyone someone human agent nurse receptionist staff help desk front somebody line
    join joined connected connect answering waiting wait available someone picked operator call
    koi line par jud jude aa aaye gaye gyi gayi baat karwao
    स्टाफ व्यक्ति कर्मचारी रिसेप्शन रिसेप्शनिस्ट लाइन जुड़ जुड़े आए आये गए गए बात इंतज़ार इंतजार""")
CONTACT = vocabulary("""staff receptionist agent nurse reception operator someone anybody human person connected joined
    इंतजार कर्मचारी स्टाफ रिसेप्शनिस्ट रिसेप्शन""")
CHECK = vocabulary("""anyone anybody actually yet still hello hi hear listening taking coming long how much longer
    until more minutes get put through waiting talk speak real kya sun rahe kitna samay der lagegi
    कितना कितनी देर लगेगी सुन रहे हेलो कोई गया कब कॉल""")
HALT = vocabulary("stop refuse decline रोक बंद rok band")
IDENTIFIER = vocabulary("birth phone mobile dob जन्म फ़ोन फोन मोबाइल")
STOP = vocabulary("""check checking stop refuse don't won't share giving give decline want not tell phone mobile number birth date dob
    nahi nahin batana dena chahta chahti rok band
    पहचान कोई जानकारी साझा करूँगा करूँगी करूंगा करूंगी नहीं बताना देना चाहती चाहता रोक बंद दीजिए जन्म तारीख मोबाइल फ़ोन फोन यहीं जाँच जांच""")
NEG = vocabulary("not no don't won't never मत नहीं नही nahin nahi na mat")
ACTION = vocabulary("confirm book pakka पक्का बुक कन्फर्म कंफर्म")
ASSENT = vocabulary("yes yep haan han हाँ हां")
# This vocabulary is intentionally much narrower than the question grammar.
COMMIT = YES | WHEN | vocabulary("""i the that it this one time slot appointment please thanks for at on my
    right correct that's visit oclock जी ji kar do usi yahi wo ka ko ke samay जी के का यही इस वाला समय अपॉइंटमेंट को नाम मेरे से""")
# A lab report is a document. Free clinical words are never globally ignored.
REPORT = vocabulary("report reports results रिपोर्ट रिजल्ट नतीजे")
LAB_DOCUMENT = re.compile(r"(?:blood (?:test )?reports?|खून की (?:जाँच की )?रिपोर्ट|ब्लड (?:टेस्ट )?रिपोर्ट)")


@dataclass(frozen=True)
class Frame:
    kind: str
    clock: tuple | None = None
    topic: str = ""


# Ambiguous sound complaints may also be health matters. Treat as a
# connection check only with queue language and a real open handoff.
WAIT_STATE = vocabulary("queue queued pending hold कतार अनुरोध प्रतीक्षा रिक्वेस्ट इंतज़ार लाइन")
WAIT_CHANNEL = vocabulary("call joined connected staff desk agent picked up जुड़ जुड़े स्टाफ फोन कॉल कर्मचारी रिसेप्शन")
WAIT_DETAIL = vocabulary("""my not yet no one other end voice heard silence sound hear request picked up been
    किसी कोई या आवाज़ आवाज नहीं आई आया सुनाई अब तक गया गए से पर लग रहा रही है हैं""")
HOURS_WORDS = vocabulary("""open opening opens close closing closes timings hours khuli khulta khulti band
    खुली बंद खुलती खुलता बजते""")
HOURS_CONTEXT = vocabulary("""late night tak rehti rehta time morning evening please what when does it stay
    till how long is today's today daily timing until at कब तक रात सुबह शाम रहती रहता है बजे कितने वो""")
WITH_DOCTOR = re.compile(r"(?:^|\s)(?:with|by)\s+((?:dr\.?|doctor)\s+[a-z]+(?:\s+(?!please\b)[a-z]+)?)(?:,?\s+please)?[.!]*$",re.I)


def for_offered_doctor(db, call, text):
    """Only remove a complete, unique provider reference matching the open offer.
    A mismatch, negation or extra request never turns into authorization."""
    import doctor_choice
    raw = text.strip()  # keep the colon in a clock through consent validation
    named = WITH_DOCTOR.search(raw)
    if not named or "?" in text:
        return None
    frame = parse(raw[:named.start()])
    if not frame or frame.kind != "timed_consent":
        return None
    options = doctor_choice.titled_matches(doctor_choice.catalogue(db), surface(named[1]).replace("doctor ", "dr "))
    if (len(options) != 1 or not db.execute(
            "SELECT 1 FROM calls WHERE id=%s AND offered IS NOT NULL AND clinic=%s",
            (call, options[0][0])).fetchone()):
        return Frame("readback")
    return frame


def facility_followup(text, last):
    tokens = set(surface(text).split())
    if (not tokens & HOURS_WORDS or not tokens <= LINK | HOURS_WORDS | HOURS_CONTEXT | READ
            or not last or last.get("mode") != "public"):
        return None
    topics = last.get("topics", [])
    if len(topics) == 1 and topics[0] in {"pharmacy", "canteen", "opd_hours"}:
        return topics[0]
    return None


def mixed_dates(text):
    words = set(surface(text).split())
    return bool(words & {"today","आज","aaj"} and words & {"tomorrow","कल","kal"})


# Subject, question and modifier sets are separate. Only use a public
# answer when all words, including follow-up clauses, fit one subject.
PLACE = vocabulary("""where which floor located inside building entrance hospital block main find
    kidhar kahan kahaan hospital milega milegi kaisa
    अस्पताल कहाँ कहां किधर किस जगह मिलेगी मिलेगा मिलेंगे अलग ब्लॉक मुख्य फ्लोर तल पास कौन""")
LOCATION = vocabulary("where located find कहाँ कहां किधर किस किधर मिलेगी मिलेगा मिलेंगे kidhar kahan kahaan")
PLACES = {
    "lifts": ("lift lifts elevator elevators लिफ्ट लिफ़्ट एलिवेटर", ""),
    "parking": ("parking पार्किंग पार्क खड़ा", "स्कूटर कार गाड़ी वाहन बाइक लगाने करने करना खड़ी visitor car bike scooter"),
    "insurance": ("insurance बीमा इंश्योरेंस", "desk counter एक बात डेस्क काउंटर"),
    "check_in": ("check-in checkin check", "outpatient opd in desk reception building where's"),
}
_PLACES = tuple((k,vocabulary(anchor), vocabulary(rest)) for k,(anchor,rest) in PLACES.items())


def public_subject(tokens):
    if tokens & (LOCATION | {"where's"}):
        for key, anchors, modifiers in _PLACES:
            if tokens & anchors and tokens <= LINK | PLACE | anchors | modifiers:
                if key == "check_in" and not tokens & {"desk","outpatient","reception"}:
                    continue
                return key
    if (tokens & {"shift","move","change","reschedule","cancel","badal","बदल"}
            and tokens & {"agar","if","policy","possible","can","sakti","sakta","कैसे"}
            and tokens & {"appointment","date","booking","अपॉइंटमेंट"}
            and not tokens & {"my","mera","meri","मेरी","मेरा"}
            and tokens <= LINK | VISIT | vocabulary(
                "agar if policy possible can shift move change reschedule cancel badal बदल karni karna pade phone sakti sakta ho कैसे कॉल पर by phone be changed")):
        return "cancellation_policy"
    if (tokens & REPORT and tokens & {"printed","print","collect","collection","pickup","pick"}
            and tokens & {"id","bring","laun","carry","documents","papers"}
            and tokens <= LINK | REPORT | vocabulary(
                "printed print collect collection pickup pick up karne photo id saath laun bring carry documents papers what need should required along")):
        return "report_collection"
    if (tokens & {"prepare","ready","preparation"} and tokens & {"reception","visit"}
            and tokens <= LINK | vocabulary(
                "id ready reception before come what details should bring prepare preparation visit papers documents")):
        return "visit_preparation"
    return None


def named_request(db, text):
    """A preference with a clock and one directory match can request an
    offer. It cannot consent to a write. Do not assume a relative's visit."""
    import doctor_choice
    import natural
    if not spoken_time.clock(text) or not spoken_time.single_clock(text) or mixed_dates(text):
        return None
    raw = natural.fold(surface(spoken_time.strip(text)))
    names = doctor_choice.named(doctor_choice.catalogue(db), raw)
    if len(names) != 1:
        return None
    row = names[0]
    for name in doctor_choice.names(row):
        raw = re.sub(natural.whole(name), " ", raw)
    raw = raw.replace("put me down for ", "schedule ")
    tokens = set(raw.split())
    verbs = vocabulary("arrange schedule book request want reserve")
    terms = vocabulary("for the at on in tomorrow today a an i'd like would to i with you can could please it me dr doctor my morning afternoon am pm")
    topic = vocabulary(row[1]) | vocabulary("visit appointment slot check checkup consultation")
    if row[3] in {"eye","ophthalmology"}:
        topic |= vocabulary("eye eyes")
    if tokens & verbs and tokens & topic and tokens <= verbs | terms | topic:
        return text
    return None


def personal_schedule(text):
    """A named personal visit and a question about its date, not clinic hours."""
    tokens = set(surface(text).split())
    ownership = vocabulary("my mera meri mere मेरा मेरी मेरे")
    next_visit = vocabulary("next upcoming booked agla agli agle अगला अगली अगले")
    when = vocabulary("day time date when kab kis din samay tarikh कब दिन तारीख समय")
    return bool(tokens & ownership and tokens & next_visit and tokens & when
                and tokens & vocabulary("visit appointment booking अपॉइंटमेंट मुलाकात")
                and tokens <= LINK | VISIT | next_visit | when | READ |
                vocabulary("opd zara dekhna dekho dekh batao please ओपीडी देखना ज़रा बताओ"))


def personal_status(text):
    tokens = set(surface(text).split())
    return bool(tokens & REPORT and tokens & {"my", "meri", "mera", "मेरी", "मेरा", "अपनी"}
                and tokens & {"ready", "status", "available", "तैयार"})


# Only complete, non-clinical clauses qualify. Unknown words anywhere keep
# both screens and the planner, including every mixed warning.
PRIVATE_CONTEXT = vocabulary("""private public place here aloud out loud comfortable sharing want prefer
    right now registration register stop skip pause later leave it alone minute moment number
    bolunga bolungi bataunga bataungi dunga dungi jagah pe reh rehne do chhodo mat abhi
    जगह सार्वजनिक नहीं मत रजिस्ट्रेशन रहने दो चाहती चाहता बोलूंगा बोलूँगी बताऊँगी बताऊंगा""")
TENDER = vocabulary("cash card cards debit credit upi नकद कार्ड यूपीआई")
PAY = vocabulary("pay payments payment take accept accepted use cover using allowed chalega चलेगा भुगतान")
CHARGE = vocabulary("""hospital consultation fee fees bill at counter billing doctor visit costs charges
    money may by with via method methods using there they need as well consultation's through possible father mother sister brother
    aunt uncle son daughter wife husband hospital's does your how अस्पताल काउंटर परामर्श फीस""")

def parse(text):
    raw = surface(text)
    if not raw or len(raw) > 400:
        return None
    tokens = set(raw.split())
    if (tokens & IDENTIFIER and tokens & NEG and tokens & vocabulary("give share dena देना बताना")
            and tokens & {"opd","ओपीडी"} and tokens & HOURS_WORDS
            and tokens <= LINK | STOP | NEG | PRIVATE_CONTEXT | HOURS_WORDS | HOURS_CONTEXT | vocabulary(
                "change reschedule cancel appointment opd ओपीडी sunday saturday hoti hota ravivar रविवार शनिवार")):
        return Frame("withhold_hours",topic="opd_hours")
    if (tokens & IDENTIFIER and tokens & (NEG | {"refuse","decline"})
            and tokens & (STOP - IDENTIFIER - NEG | vocabulary("sharing bolunga bolungi bataunga bataungi dunga dungi बोलूँगी बताऊँगी"))
            and tokens <= LINK | STOP | NEG | PRIVATE_CONTEXT):
        return Frame("withhold")
    # A calendar constraint, never authority to change a visit.
    if (tokens & {"appointment","visit","booking","अपॉइंटमेंट"}
            and tokens & {"move","change","reschedule","shift","badalna","बदलना"}
            and tokens & {"my","meri","mera","मेरी","मेरा"}
            and tokens <= LINK | VISIT | vocabulary("""move change reschedule shift badalna बदलना
                need want like today tomorrow kal aaj suit nahi nahin karega karegi होगा चलेगा नहीं
                possible work won't doesn't timing timings slot please different another""")
            and not tokens & {"never","don't","cancel","not","no","मत"}):
        return Frame("calendar")
    # Only a correction or ward-qualified scope needs this special
    # resolution. Ordinary standalone questions retain conversation closure.
    if (tokens & {"visiting","visitors","visitor"} and tokens & HOURS_WORDS
            and tokens & {"ward","meant","mean","actually"}
            and tokens <= LINK | READ | HOURS_WORDS | HOURS_CONTEXT | vocabulary(
                "visits visiting visitor visitors patient ward sorry meant mean actually hospital allowed family")):
        return Frame("guide",topic="visiting_hours")
    if tokens & TENDER and tokens & PAY and tokens <= LINK | TENDER | PAY | CHARGE:
        return Frame("payment",topic="payment_methods")
    if topic := public_subject(tokens):
        return Frame("guide", topic=topic)
    if (tokens & {"बिल","बकाया","balance"} and tokens & {"मेरी","मेरे","मेरा","my"}
            and tokens & {"बाकी","बकाया","कितना","balance","outstanding"}
            and tokens <= LINK | VISIT | READ | vocabulary(
                "बिल बकाया बाकी पैसा पैसे कितना कितने राशि पिछली पिछला पिछले देख कर बताएँगे बताएंगे बताओ bill balance outstanding due amount last how much owe")):
        return Frame("balance")
    if personal_schedule(text):
        return Frame("personal_schedule")
    if (tokens & WAIT_STATE and tokens & WAIT_CHANNEL
            and tokens <= LINK | QUEUE | CHECK | WAIT_STATE | WAIT_CHANNEL | WAIT_DETAIL):
        return Frame("hold_status")
    if tokens & QUEUE and tokens <= LINK | CHECK | QUEUE and tokens & CONTACT:
        return Frame("queue")
    if (tokens & HALT and tokens & (RECORD | IDENTIFIER) and tokens <= LINK | STOP | RECORD
            and ("not" not in tokens and "don't" not in tokens)
            and not re.search(r"(?:नहीं|मत|nahi|mat) (?:रोक|बंद|rok|band)", raw)):
        return Frame("stop")
    if tokens & RECORD and tokens & LOOKUP and tokens & (
            RECORD - vocabulary("patient मरीज़ मरीज")):
        if tokens <= LINK | RECORD | LOOKUP:
            return Frame("record")
        if tokens & REPORT and LAB_DOCUMENT.search(raw) and set(LAB_DOCUMENT.sub("report", raw).split()) <= LINK | RECORD | LOOKUP:
            return Frame("record")
    if (tokens & {"बुकिंग","अपॉइंटमेंट","मुलाकात"} and tokens & {"नाम","समय","डॉक्टर"}
            and tokens & {"क्या","कौन","कब"} and tokens <= LINK | VISIT | READ | vocabulary("लिखा दर्ज कौनसा किस")):
        return Frame("readback")
    detail = (tokens & {"which","what","when","who"} and tokens & {"time","doctor","day","date"}
              and tokens & {"booked","visit","appointment","slot","booking"})
    if (tokens & VISIT and tokens <= LINK | VISIT | READ | SAY | WHEN | vocabulary("upcoming calendar putting get timing बोलेंगे बोलिए अभी भी करना")
            and tokens & {"नाम","समय"} and tokens & {"बोलेंगे","बोलिए"}):
        return Frame("readback")
    if (tokens & VISIT and tokens <= LINK | VISIT | READ | SAY | WHEN | vocabulary("upcoming calendar putting get timing")
            and (tokens & READ_REQUEST or detail)):
        return Frame("readback")
    # Restrict confirmation to a single, exact clock with an affirmative
    # command. No implication from selecting, acknowledging or asking.
    if "?" in text or tokens & NEG or not tokens & ACTION:
        return None
    if mixed_dates(text):
        return None
    if (tokens <= vocabulary("yes i that's the one book confirm it for me please go ahead and")
            and {"yes","book","i","confirm"} <= tokens):
        return Frame("explicit_consent")
    clock = spoken_time.clock(text)
    if not clock or clock[1] != "at" or not spoken_time.single_clock(text):
        return None
    terms = surface(spoken_time.strip(text)).replace("go ahead and ", "go ahead ")
    rest = set(terms.split())
    # Polite Hindi commands may include an acknowledgement of the time.
    # Require an explicit imperative, a single clock, and the entire phrase.
    if re.fullmatch(r"(?:हाँ|हां)(?: जी)? (?:ही )?ठीक है (?:यही |यह )?"
                    r"(?:(?:समय|अपॉइंटमेंट|अपॉइन्टमेंट) )?(?:पक्का|बुक|कन्फर्म) (?:कीजिए|करें|कर दीजिए)", terms):
        return Frame("timed_consent", clock)
    if not rest <= COMMIT or not (rest & ASSENT or {"go", "ahead"} <= rest or {"i","confirm"} <= rest):
        return None
    return Frame("timed_consent", clock)


def appointment_act(text):
    """Explicit resumption and pauses are independent of a positive sentiment.
    Only remove clock expressions after checking the number and direction.
    """
    import steps
    raw = surface(text)
    terms = set(raw.split())
    if not terms or len(raw) > 240:
        return None
    if terms & vocabulary("why fee fees price cost documents hours pay charges कितना फीस kyu where"):
        return None
    pause = vocabulary("""wait waiting pause moment hold later decide deciding thinking think
        before confirming family ask discuss minute second changed रोक रुकिए बाद सोच पूछ लूँ लूं ठहरिए
        rukna ruko soch sochna baad puch pooch discuss""")
    delay = terms & pause or (terms & NEG and terms & vocabulary("yet अभी abhi now another"))
    if (delay and not spoken_time.clock(text) and terms <= LINK | NEG | YES | VISIT | pause | vocabulary("""
            i'll let i'm about haven't decided take some a while bit family home them over check get back
            give don't yet now another different choose suggest change new want making any until
            not book anything this minute confirm decision us need to with before finalising first
            i'll pause पत्नी परिवार घर तरफ़ तरफ कीजिएगा करना दीजिए अभी पहले पुष्टि
            baad karo karunga baat ghar thoda loonga ke liye karke""")):
        return Frame("hold")
    if terms & NEG or steps.NEGATES.search(raw) or steps.HEDGES.search(text) or mixed_dates(text):
        return None
    clock = spoken_time.clock(text)
    if clock and (not spoken_time.single_clock(text) or clock[1] != "at"):
        return None
    # No removal of a proposed calendar date or ordinal. Leave them to
    # the existing exact-date validator after fresh schedule resolution.
    if terms & {"tomorrow","today","कल","आज","kal","aaj"} or spoken_time.calendar_day(text,spoken_time.date.today()):
        return None
    rest = surface(spoken_time.strip(text)) if clock else raw
    if not rest or not set(rest.split()) <= COMMIT | vocabulary(
            "okay ok me is that that's works work suits sounds good fine with perfect great yes correct absolutely thank you"):
        return None
    polite = r"(?:(?:please|ji|yes|okay|ok|haan|जी|हाँ|हां) )*"
    subject = r"(?:(?:that|this|the)(?: one| slot| time| appointment)?)"
    approval = rf"{subject} (?:works|suits me|works for me|is fine|is good|is perfect)"
    order = r"(?:confirm|book)(?: it| this| that| the slot| that slot| that one| the appointment)?"
    command = rf"(?:{approval} )?{polite}{order}(?: please| ji)?"
    if not (clock or set(rest.split()) & (ASSENT | {"it","that","this","please","slot"})):
        return None
    if (re.fullmatch(rf"{polite}{command}",rest) or
            re.fullmatch(rf"(?:yes|haan|okay) {approval}",rest)):
        return Frame("timed_consent" if clock else "explicit_consent",clock)
    return None


def line_status(text):
    """Bounded queue and audio vocabulary. No substring exclusion of a symptom."""
    tokens = set(surface(text).split())
    markers = vocabulary("pending queued queue joined connected waiting hold जुड़ लाइन कतार")
    target = vocabulary("anyone anybody someone staff person receptionist you request koi कोई किसी स्टाफ")
    sound = vocabulary("hear heard sound audio silence sunai sunaai सुनाई आवाज़ आवाज")
    detail = vocabulary("""can't cant cannot don't isn't nobody not no still been through long taking
        picking picked up disconnected connection silent end on here yet my there
        nahi nahin de raha rahi koi आवाज़ सुनाई मुझे दे नहीं रहा रही हेलो""")
    return bool((tokens & markers and tokens & (target | {"nobody","request","line"})
                 or tokens & sound and tokens & target and tokens & (NEG | {"can't","cannot","cant","nobody"}))
                and tokens <= LINK | CHECK | WAIT_STATE | WAIT_CHANNEL | WAIT_DETAIL | QUEUE | sound | target | detail)


def policy_subject(text, topics):
    """Fully covered administrative requests only. Do not trim a private clause."""
    t = set(surface(text).split())
    if not t or len(t)>44:
        return None
    link = LINK | vocabulary("""what when does am usually generally normally should why any need would where or
        remind of about for with one anything again meant last unrelated question could go how from us
        patients patient hota hoti hote karte karne liye kar hain sakte toh baat wapas bhi
        होते किस से तक काम उस बात फिर क्या""")
    # Arrival logistics require a destination/contact request as well as
    # vehicle or access context. A bare request for help never qualifies.
    arrival = vocabulary("पहुँचकर पहुंचकर पहुँचने पहुंचने पहुँचें पहुंचें आने")
    transport = vocabulary("गाड़ी कार टैक्सी ऑटो व्हीलचेयर रैंप")
    contact = vocabulary("किससे कहाँ कहां किस")
    if (t & arrival and t & transport and t & contact and t & {"संपर्क","पूछूँ","पूछें","बताऊँ"}
            and t <= arrival | transport | contact | vocabulary("""
            अस्पताल पर के को से में लिए मुझे हम मैं मेरी मेरे अपनी अपने पिताजी माताजी माँ पिता माता दादी दादा
            उतारने उतरने मदद सहायता चाहिए है किससे संपर्क करूँ करूं करें पूछूँ पूछें बताऊँ डेस्क रिसेप्शन
            मुख्य दरवाज़े पर कृपया बताइए""")):
        return "accessibility"
    report = REPORT | vocabulary("result test tests lab urine blood same day take long timing times ready by time baje milta kitne kab aata aam taur routine generally normally typical commonly usual how much पेशाब खून सामान्य आमतौर नतीजा समय कब मिलती मिलते")
    if (t & (REPORT | {"result"}) and t & vocabulary("generally usually normally routine typical सामान्य आमतौर")
            and t & vocabulary("urine blood खून पेशाब") and not t & vocabulary("my i me us our his her mera meri mere मुझे मेरी मेरा मेरे")
            and t <= (link | report)):
        return "report_timing"
    if (t & REPORT and t & vocabulary("collect collection pickup collecting लेने") and
            t & vocabulary("id proof papers documents carry photo पहचान") and t <= link | REPORT | vocabulary(
            "id proof papers documents carry photo collect collection pickup collecting kaunsa lagega लेने पहचान पत्र")):
        return "report_collection"
    fees = vocabulary("fee fees charge cost amount price much कितना कितनी फीस kitni kitna")
    if t & {"fee","fees","cost","charges"} and not t & {"my","patient","patients"} and t <= link | fees | vocabulary(
            "sounds good but first tell anything before booking consultation about please"):
        return "consultation_fee"
    if (t & fees and (t & {"consultation","परामर्श"} or "consultation_fee" in topics)
            and t <= link | fees | vocabulary("outpatient consultation due seeing see doctor afterwards before after visit pay paid payable money again परामर्श दोबारा")):
        return "consultation_fee"
    if (t & TENDER and t & (PAY | {"bhar","settle"}) and
            t <= link | PAY | TENDER | vocabulary("bhar settle bill bills using at counter billing")):
        return "payment_methods"
    if (t & vocabulary("forgot forgotten lost bhool bhul भूल") and t & {"id","number","नंबर"} and
            t & vocabulary("registration register new naya पंजीकरण") and
            t <= link | vocabulary("registration register new naya पंजीकरण id number नंबर forgot forgotten lost bhool bhul भूल gaya gayi patient maine yahin dikhaya tha chahiye existing returning again")):
        return "registration_policy"
    if {"follow","up"} <= t and t & {"bring","carry","papers","summary"} and t <= link | vocabulary(
            "follow up bring carry papers paperwork previous visit consultation summary"):
        return "followup_papers"
    if (t & {"early","ahead"} and t & {"appointment","arrive","arrival","drop"} and
            t <= link | vocabulary("arrive early arrival cab taxi drop off far ahead appointment thing last")):
        return "arrival"
    if (t & {"canteen","cafeteria"} and t & {"direction","way","reach","where"} and
            t <= link | vocabulary("canteen cafeteria near direction reach way i'm while billing counter at which")):
        return "canteen"
    return None
