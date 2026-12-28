"""Read short follow-ups from this call's locked state. No free-text history as instructions."""
import re
import unicodedata

from returning import spoken
from knowledge import answer_question
from natural import spelling


REPEAT = re.compile(
    r"(?:(?:what|sorry|kya|क्या|हाँ|हैं|माफ़ कीजिए|माफ कीजिए) )?(?:please )?(?:what do you need again|what did you need|repeat(?: that| the options| the offer)?|say that again|what did you say|"
    r"(?:can|could) you (?:please )?(?:repeat(?: that)?|say that again)|i (?:missed|didn't hear) that|"
    r"could you say that more slowly|say that again slowly|sorry (?:what was that|can you repeat that)|"
    r"pardon(?: me)?|sorry what(?: was that again)?|(?:sorry )?i (?:didn't|did not) (?:catch|get|hear|understand|follow) (?:that|it|you)|one more time|"
    r"(?:(?:प्लीज|प्लीज़) )?(?:रिपीट|repeat)(?: प्लीज़| प्लीज)?|dobara batao|(?:ek baar )?(?:phir|fir) se (?:boliye|bataiye|bolo|batao)|"
    r"(?:(?:एक बार|ज़रा|जरा|कृपया) )?(?:फिर(?: से)?|दोबारा|वापस) (?:बोला?[\u094bओ]|बोला|बोलिए|बोलिये|बोलें|बताओ|बताएं|बताइए|बताइय|बताइये)|"
    r"(?:(?:प्लीज|प्लीज़|please) )?(?:एक बार |ek baar )?(?:रिपीट|repeat) "
    r"(?:करें|कीजिए|कर दीजिए|कर दो|karo|kar do|kar dijiye)|दोहराएं)(?: please)?")
DETAILS = re.compile(
    r"(?:which (?:doctor|department|clinic)(?: was that| is that| did i choose)?|who (?:was that|is it with)|"
    r"what (?:time was that|were the options|have i selected|did i choose)|remind me|"
    r"(?:kaun sa|konsa) doctor|kaun se doctor|कौन से डॉक्टर|किस डॉक्टर के साथ|कौन सा विभाग|कितने बजे)")
LOCATION = re.compile(r"where (?:is (?:it|that|the clinic)|do i go)|which floor|kahan hai|कहाँ है|किस मंजिल पर")
PREPARE = re.compile(r"how (?:do|should) i prepare|what (?:do i(?: need to)?|should i) (?:bring|carry)|kya lana hai|क्या लाना है")
RESET = re.compile(r"(?:please )?(?:start over|forget (?:the|my) (?:time|doctor|booking) preferences|"
                   r"reset my preferences|dobara shuru karo|फिर से शुरू करो)")
DAY = r"(?:today|tomorrow|day after tomorrow|(?:next )?(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)|aaj|kal|parson|आज|कल|परसों|टुमारो|टुमॉरो|सोमवार|मंगलवार|बुधवार|गुरुवार|शुक्रवार|शनिवार|रविवार|मंडे|ट्यूसडे|वेडनेसडे|थर्सडे|फ्राइडे|सैटरडे|संडे)"
TIME = r"(?:morning|afternoon|subah|dopahar|सुबह|दोपहर|मॉर्निंग|आफ्टरनून|आफ्टरनुन)"
CHANGE = re.compile(
    rf"(?:(?:actually|instead|what about|how about|make it|can we do|same doctor|no|नहीं) )?"
    rf"(?:{DAY}(?: {TIME})?|{TIME})(?: instead| please| ko| mein| में| को| प्लीज| प्लीज़)?")
# Only complete time preferences, after safety screening. Do not feed
# transliterations into identity, clinical or consent handling.
TIME_REQUEST = re.compile(
    r"(?:(?:actually|एक्चुअली|अक्चुअली|no actually) )?"
    r"(?:(?:mujhe|मुझे|i want|i prefer|(?:i can|i will|i'll) (?:come|go)(?: over)?|"
    r"(?:(?:आल|अल|एल|इल|आइल|आईल)|आई विल) गो(?: ?(?:ओवर|और))?) )?"
    rf"(?P<time>{DAY}(?:(?: को| ko)? {TIME})?|{TIME})"
    r"(?: को| ko| mein| में)?(?: चाहिए| chahiye| चलेगा| works| is fine| ठीक है)?(?: please| प्लीज)?")
TIME_WORDS = {"मॉर्निग":"morning", "मॉर्निंग":"morning", "आफ्टरनून":"afternoon", "आफ्टरनुन":"afternoon"}


def time_preference(raw):
    # Indic CTC has no Latin alphabet. Only recover the sound of
    # "tomorrow" inside a complete scheduling phrase. Keep the raw turn.
    text = spelling(raw)
    text = re.sub(r"(?<!\S)ट[ुूो]म[ाोॉ]{1,2}रो?(?!\S)", "tomorrow", text)
    text = " ".join(TIME_WORDS.get(w, w) for w in text.split())
    request = TIME_REQUEST.fullmatch(text)
    if not request:
        # Indic CTC sometimes drops the vowel in Friday or segments
        # "actually". Only recover a whole, explicit day + period request,
        # never free speech, an isolated sound or an identity response.
        mixed = re.fullmatch(
            r"(?:(?:अ|ए|आ)?क्? ?च(?:ुअ|ु|ू|ो)?ली |actually )?"
            r"(?:मुझे |mujhe )?(फ्राइडे|फ्राडे|फ्रायडे|फ्राईडे|friday) "
            r"(morning|afternoon|मॉरनिंग|मार्निंग|मॉर्निंग|सुबह|दोपहर)"
            r"(?: में| mein| को| ko)?(?: चाहिए| चाहिये| chahiye| please| प्लीज)?", text)
        if mixed:
            return "friday " + ("afternoon" if mixed[2] in {"afternoon", "दोपहर"} else "morning")
        # In a self-correction both sides must be complete preferences.
        # Never cut off a symptom, number or extra instruction at "nahi".
        pieces = re.split(r" (?:नहीं|नही|nahi|nahin|sorry|सॉरी|i mean) ", text)
        if len(pieces) == 2 and TIME_REQUEST.fullmatch(pieces[0]):
            request = TIME_REQUEST.fullmatch(pieces[1])
    return re.sub(r" (?:को|ko) ", " ", request["time"]) if request else raw


# Limited to a department invitation or an already active registration.
# These phrases may request availability, never authorize an appointment.
BOOKING_TIME = re.compile(
    r"(?:(?:yes|yeah|sure|ok|okay|ji haan|haan ji|haan|han|ji|जी हाँ|जी हां|हाँ जी|हां जी|हाँ|हां|हा|जी)(?: please)? )?"
    r"(?:(?:can|could) (?:you |i (?:get an appointment |see a doctor )))?"
    r"(?:(?:i said )?(?:(?:i need|i want|i'd like) (?:an? )?appointment|book(?: it| an appointment)?) )?"
    r"(?:for )?(?P<time>.+?)"
    r"(?: ka appointment de dijiye| (?:का )?(?:अपॉइंटमेंट|appointment) (?:चाहिए|दे दीजिए)| if possible)?")
BOOK_AGAIN = re.compile(
    r"(?:i said )?(?:(?:(?:i need|i want|i'd like|can i get) (?:an? )?|book (?:an? )?)appointment|"
    r"(?:mujhe )?appointment chahiye|(?:मुझे )?अपॉइंटमेंट चाहिए)(?: please)?")


# These are asides during an active booking, never changes to an
# existing visit or approval to choose an unverified doctor.
NO_NAME = re.compile(
    r"(?:i (?:don't|do not) (?:know|remember) (?:the |any )?(?:doctor's name|doctors name|doctor|doctors)|"
    r"mujhe doctor ka naam (?:nahi|nahin) pata|मुझे डॉक्टर का नाम नहीं पता)")
LIST_DOCTORS = re.compile(
    r"(?:(?:give me|tell me|read|show me) )?(?:the )?(?:doctor )?list(?: please)?|"
    r"list (?:the )?doctors|doctors ki list|डॉक्टरों की सूची|सूची बताइए")
ASK_DOCTOR = re.compile(r"(?:who's|who is) (?:the|my) doctor|कौन से डॉक्टर हैं|doctor kaun hai")
ANY_DOCTOR = re.compile(
    r"any doctor(?: is fine| will do| works)?|koi bhi doctor(?: chalega)?|"
    r"कोई भी डॉक्टर(?: चलेगा)?|किसी भी डॉक्टर से दिखा दीजिए")
DOCTOR_REQUEST = re.compile(
    r"(?:(?:i'd like|i would like|can i see|i prefer|please) )?"
    r"(?P<choice>(?:dr|doctor|डॉक्टर|डॉ) .+?)(?: please)?")
SAME_DAY = re.compile(rf"(?:(?:can we do|make it) )?(?:the )?same day(?: but)? ({TIME})(?: instead| please)?")


def booking_time(raw):
    match = BOOKING_TIME.fullmatch(raw)
    if match and not match["time"].startswith(("no ", "नहीं ", "nahi ")):
        # Offline replays sometimes segmented "actually" as two words.
        # Limit the repair to a complete administrative time request.
        request = spelling(match["time"])
        request = re.sub(r"(?<!\S)parso(?!\S)", "parson", request)
        request = re.sub(r" around (?:the )?(morning|afternoon)$", r" \1", request)
        # A Hindi-only decoder sometimes splits the sound of "tomorrow".
        # Only join it between a complete English lead-in and a period.
        # An isolated "मारो" must never become a scheduling instruction.
        split = re.fullmatch(r"(?:आई विल|आल|एल|अल) गो ?ओवर ट[ूु] मारो (आफ्टरनून|मॉर्निंग)", request)
        if split:
            request = "tomorrow " + split[1]
        if request.startswith("एक चोली मुझे ") and request.endswith(" चाहिए"):
            request = request.removeprefix("एक चोली ")
        if raw.startswith(("हाँ ", "हां ", "हा ", "जी ")):
            request = request.removesuffix(" है")
        time = time_preference(request)
        if re.fullmatch(rf"(?:{DAY}(?: {TIME})?|{TIME})", time):
            return time
    return None


def preference_reply(day, period, want=None):
    """Read back the saved preference, never imply that an opening exists. `want` is the clock time they named, if any."""
    if day and want and want[1] == "at":
        return (f"I have noted {day:%A %B %d} at {want[0]:%I:%M %p}. "
                "I will check it as soon as I have the patient's details.")
    part = period if period in ("morning", "afternoon") else ""
    if day:
        when = day.strftime("%A %B %d")
        if part:
            return f"I will check availability for {when} in the {part} after verification."
        return f"I will check availability for {when} after verification."
    return f"I will check {part} availability after verification."


MOVE_OR_BOOK = re.compile(r"(?:please )?move (?:the |my )?next available appointment")
CLARIFY = "Do you want a new appointment or to move an existing one? Say book or reschedule."
NO_CONTEXT = "Please tell me which appointment or department you mean."
# Entire, neutral utterances only. A symptom or a request for help in the
# same turn must still reach the normal screening path.
CONTACT = re.compile(
    r"(?:(?:(?:जी|हा|हाँ|हां|haan) )?(?:hello|हेलो|हैलो|हलो)(?: (?:hello|हेलो|हैलो|हलो)){0,2}|"
    r"hi|hey|namaste|नमस्ते|are you there|can you hear me|are you listening|"
    r"i am fine|i'm fine|i am fine thanks|i am fine thank you|main theek hoon|मैं ठीक हूँ|"
    r"aap sun rahe ho|sunai de raha hai|क्या आप सुन रहे हैं|आप सुन रहे हैं|आवाज आ रही है)")
# "Is there anything else?" Only a whole sentence that says no and nothing more. Spelled as natural.spelling writes it.
ALL_DONE = re.compile(r"(?:no|nope|nahi|nahin|नहीं|नही|जी नहीं)(?: (?:thanks|thank you|धन्यवाद|शुक्रिया))?|"
                      r"(?:(?:no|nahi|नहीं) )?(?:that s all|that's all|that is all|nothing else|i am done|i'm done|bas(?: itna hi)?|"
                      r"(?:बस|सब) (?:इतना ही|हो (?:चुका|गया)(?: है)?)|बस|और कुछ नहीं)(?: (?:thanks|thank you|धन्यवाद))?")
THANKS = re.compile(r"(?:thanks|thank you|thanks a lot|thank you so much|धन्यवाद|शुक्रिया|shukriya|थैंक ?यू(?: सो मच)?)(?: bye| goodbye)?")
# A goodbye in any order: "That's it. Thank you.", "ok thank you bye". Thanks alone is not yet one.
_THANKS = r"(?:thanks(?: a lot| so much)?|thank you(?: so much| very much)?|dhanyavaad|dhanyawad|shukriya|धन्यवाद|शुक्रिया|थैंक ?यू(?: सो मच)?)"
_DONE = (r"(?:that(?: i|')?s (?:it|all)(?: for (?:now|today))?|that will be all|nothing else|(?:i am|i'm) done|(?:good)?bye(?: bye)?|"
         r"(?:bas|बस) (?:itna hi|इतना ही)|aur kuch (?:nahi|nahin)|और कुछ (?:नहीं|नही)|अलविदा|बाय)")
_LEAD = r"(?:ok|okay|no|alright|all right|great|perfect|ji|theek hai|thik hai|accha|achha|जी|नहीं|नही|ठीक है|अच्छा)"
GOODBYE = re.compile(rf"(?=.*(?:{_DONE}|{_THANKS}))(?:(?:{_LEAD}|{_DONE}|{_THANKS})(?: |$))+")
ONLY_THANKS = re.compile(rf"(?:(?!no |नहीं |नही ){_LEAD} )*{_THANKS}")


def goodbye(text):
    """"thanks", "done" or None. Every word must be thanks or a goodbye: with anything else in it, it is a request."""
    text = " ".join(re.sub(r"[.,!?।]", " ", unicodedata.normalize("NFC", text).lower().replace("’", "'")).split())
    return None if not GOODBYE.fullmatch(text) else "thanks" if ONLY_THANKS.fullmatch(text) else "done"


ALREADY = re.compile(
    r"(?:(?:but )?(?:i|i have|i've) (?:already |just )(?:told you|gave you|given you|said|answered)(?: that| this| it| my (?:number|name|date of birth))?|"
    r"you (?:already |just )?asked (?:me )?that|why are you (?:asking|repeating) (?:that )?again|"
    r"maine (?:abhi |pehle hi )?bata (?:diya|diya tha)|मैंने (?:अभी |पहले ही )?बता दिया(?: था| है)?|"
    r"maine (?:abhi |pehle hi )?bataya(?: na| tha)?|मैंने (?:अभी |पहले ही )?बताया(?: ना| न| था)?|"
    r"फिर से क्यों पूछ रहे हैं)")
WHY = re.compile(r"(?:why (?:do you need|are you asking for) (?:that|this|my (?:number|mobile number|date of birth))|"
                 r"number kyu chahiye|number kyun chahiye|नंबर क्यों चाहिए)")
DOCTORS = re.compile(r"(?:which doctors(?: are available)?|who is available|what doctors are available|"
                     r"kaun se doctor hain|कौन से डॉक्टर हैं)")
RESET_REPLY = "I cleared the appointment preferences for this call. No existing appointment was changed."


def offer_terms(db, call):
    """A repeat, interruption or option change must not hide an automatic move."""
    wanted = db.execute("SELECT wants_day FROM calls WHERE id=%s", (call,)).fetchone()[0]
    if not wanted:
        return ""
    day = wanted.strftime("%A %B %d")
    return (f"I can book that now and keep you on the waiting list for {day}. "
            "If a time opens that day, I will move your appointment and send you a text. ")


def follow_up(db, turn, text, language, offered, previous):
    # Keep existing selected-slot replies short and preserve Hindi translations.
    if offered and text in {"repeat", "say that again", "repeat the offer", "कितने बजे"}:
        return None
    repeat = REPEAT.fullmatch(text)
    details = DETAILS.fullmatch(text)
    location = LOCATION.fullmatch(text)
    prepare = PREPARE.fullmatch(text)
    reset = RESET.fullmatch(text)
    if not (repeat or details or location or prepare or reset):
        return None
    call = turn.call_id
    # No replay of private prompts, past bookings, user-supplied names or numbers.
    if db.execute("""SELECT 1 FROM hospital_sessions WHERE call_id=%s AND stage<>'done'
        UNION ALL SELECT 1 FROM return_sessions WHERE call_id=%s
        UNION ALL SELECT 1 FROM calls WHERE id=%s AND (identity_disputed OR registry_mode IS NOT NULL)
        UNION ALL SELECT 1 FROM intake WHERE %s IN (handling_call,call_id) AND stage IN ('name','visit','support','review')""",
                  (call, call, call, call)).fetchone():
        return None
    if reset:
        db.execute("""UPDATE calls SET offered=NULL, slot_choices=NULL, offer_expires_at=NULL,
            clinic=coalesce((SELECT id FROM clinics WHERE active AND source='hospital' ORDER BY his_doctor LIMIT 1),
                            (SELECT id FROM clinics WHERE active AND id='general'),clinic),
            doctor_choice=NULL, preferred_date=NULL, wanted_time=NULL, period='any', slots_asked=false, wants_day=NULL
            WHERE id=%s""", (call,))
        return RESET_REPLY
    if repeat and previous:
        # Re-run public guide selection (including conflict and expiry checks).
        # Never replay an arbitrary reply, even when the caller asks to repeat it.
        sources = db.execute("""SELECT t.said,a.doc_id,t.dialogue->'topics' FROM turns t
            LEFT JOIN answer_sources a USING(call_id,turn_id)
            WHERE t.call_id=%s AND t.at>clock_timestamp()-interval '3 minutes'
            ORDER BY t.at DESC LIMIT 6""", (call,)).fetchall()
        for said, source, topics in sources:
            # Stop at the first topic boundary. A second repeat can look
            # through an unbroken series of repeats of the same guide.
            if not source or not said or source != sources[0][1]:
                break
            if not REPEAT.fullmatch(said.lower().strip(" .?!।")):
                # Remediation 21 Dec: re-read the same approved topics the answer used. Re-asking
                # the older keyword reader abstained on Hindi that the guide reader had answered.
                import dialogue_tools
                import reception_public as reception
                if topics and all(t in dialogue_tools.PUBLIC for t in topics):
                    passages = reception.public_read(db, turn, language, topics).passages
                    if passages:
                        return " ".join(passages)
                return answer_question(db, turn.model_copy(update={"text":said}), language)
    row = db.execute("""SELECT c.doctor_choice,c.slot_choices,c.offer_expires_at>clock_timestamp(),
        k.department,k.clinician,k.location,k.preparation,k.preparation_hi
        FROM calls c JOIN clinics k ON k.id=c.clinic AND k.active WHERE c.id=%s""",(call,)).fetchone()
    if not row or (not offered and row[0] not in ("doctor","named","any")):
        return NO_CONTEXT if details or (repeat and text != 'repeat') else None
    state, choices, valid, department, doctor, floor, prep, prep_hi = row
    if offered and not valid:
        db.execute("UPDATE calls SET offered=NULL, slot_choices=NULL WHERE id=%s", (call,))
        return "That offer expired. Ask for the next available appointment."
    if location:
        return f"{department} is on the {floor}." if floor else None
    if prepare:
        info = (prep_hi if language == "hi-IN" else prep)
        return f"Here is how to prepare for {department}. {info}" if info else None
    if state == "doctor" and not offered:
        from doctor_choice import catalogue, prompt
        group = [r for r in catalogue(db) if r[1] == department]
        return prompt(group) if group else NO_CONTEXT
    if not offered:
        return f"You asked about {department} with {doctor}."
    result = f"{department} with {doctor} has an appointment on {spoken(offered)}."
    if repeat and choices:
        # Preserve the original option numbers even after a selection.
        for label, slot in zip(("one","two","three"), choices):
            if slot != offered:
                result += f" Say option {label} for {spoken(slot)}."
    return result + " " + offer_terms(db, call) + "Say yes confirm to book this slot."


CUT_OFF = "Sorry, we spoke at the same time. "
INTERRUPTED = CUT_OFF + "What would you like to do?"


def repeat_selection(db, call, offered, *, just_said="", read_only=False):
    valid, department, doctor = db.execute("""SELECT c.offer_expires_at>clock_timestamp() AND c.offered=%s,
        k.department, k.clinician FROM calls c JOIN clinics k ON c.clinic=k.id WHERE c.id=%s""",
        (offered,call)).fetchone()
    if not valid:
        db.execute("UPDATE calls SET offered=NULL,slot_choices=NULL WHERE id=%s AND offered=%s",(call,offered))
        return "That offer expired. Ask for the next available appointment."
    # A replacement readback may be the first one the caller actually
    # receives. Include the current clinician as well as the time.
    named = bool(doctor and department and doctor in just_said and department in just_said)
    prefix = "" if named else f"You asked about {department} with {doctor}. "
    if read_only:
        return prefix + f"The offered time is {spoken(offered)}. This is an offer only. I haven't booked that time."
    return (prefix + f"The offered time is {spoken(offered)}. "
            + offer_terms(db, call) + "Say yes confirm to book.")

# A single explicit request only. Never infer language from a name, a
# number, a doctor's specialty, or one sentence in a different script.
LANGUAGE = re.compile(
    r"(?:(?:please|okay|ok|actually|sorry|प्लीज़|प्लीज|कृपया) )?"
    r"(?:(?:(?:can|could|would|do|may) (?:you|we|i) (?:please )?)?"
    r"(?:speak|talk|respond|continue|switch|say (?:that|it|this)|tell (?:me|you)|answer)(?: to (?:me|you))? (?:in |to )?|"
    r"i (?:prefer|would prefer) |in )?"
    r"(?P<lang>hindi|english|हि[नं्द]*द[ीि]|इंग्लिश|इंग्लिश्|अंग्रेज़ी|अंग्रेजी)"
    r"(?: (?:mein|me|main|में|मे)(?: (?:baat |बात )?(?:bolo|boliye|batao|bataiye|bataye|bataiyega|bol|karo|karen|karein|kijiye|"
    r"बोलो|बोलें|बोलिए|बोलिये|बताओ|बताइए|करो|करिए|करें|कीजिए))?)?"
    r"(?: please| प्लीज| प्लीज़| प्लीस)?")


# The same asked in any order ("Hindi mein baat kar sakte hain?", "क्या आप हिंदी बोल सकते हैं"): one language, a word for
# speaking, and nothing else at all. A doctor, a name or a symptom in the sentence makes it something other than this request.
SPEAKING = frozenset("speak talk talking baat bolo boliye bol bolna bolte bata bataiye batao samjha samjhao jawab बात बोल बोलो बोलिए बोलना बोलते बता बताइए बताओ समझा समझाओ जवाब".split())
AROUND_A_LANGUAGE = SPEAKING | frozenset("""can could you we i please in to me with let's let us would like want kya aap tum hum main mujhe mujhse humse mein me kar karo kariye kijiye
    sakte sakti sakta hain hai ho dijiye do de dein ji zara na chahta chahti hoon hun hu क्या आप तुम हम मैं मुझे मुझसे हमसे में मे कर करो करिए कीजिए करें सकते सकती सकता हैं है हो
    दीजिए दो दें जी ज़रा जरा ना चाहता चाहती हूँ हूं""".split())
LANGUAGES = {"hindi": "hi-IN", "हिंदी": "hi-IN", "हिन्दी": "hi-IN", "english": "en-IN", "इंग्लिश": "en-IN", "अंग्रेज़ी": "en-IN", "अंग्रेजी": "en-IN"}


def asks_to_speak(text):
    words = text.split()
    named = {LANGUAGES[w] for w in words if w in LANGUAGES}
    return (next(iter(named)) if len(named) == 1 and len(words) <= 12 and SPEAKING & set(words)
            and all(w in LANGUAGES or w in AROUND_A_LANGUAGE for w in words) else None)


def language_request(text):
    if found := asks_to_speak(text):
        return found
    match = LANGUAGE.fullmatch(re.sub(r" (mein|me|में) (?:explain|समझा) (?:karo|do|करो|दो)$", r" \1 batao", text))
    if not match or text == match["lang"]:
        return None
    return "hi-IN" if match["lang"].startswith(("hindi", "हि")) else "en-IN"


CLAUSE = re.compile(r"[.,;!?।\n]+|\s(?=(?:and|aur|और)\s)")


# Only a request to the desk to speak a language. "She speaks Hindi" and "the form in Hindi" ask for something else.
_LANG = r"(?P<{0}>hindi|english|हि[नं्द]*द[ीि]|इंग्लिश|अंग्रेज़ी|अंग्रेजी)"
_TELL = (r"(?:mein|me|main|में|मे) (?:baat |बात )?(?:bolo|boliye|boliyega|batao|bataiye|bataye|bataiyega|karo|kijiye|karein|karen|samjhaiye|"
         r"बोलो|बोलिए|बोलिये|बोलें|बताओ|बता(?:[इईए][यएईेिीँं]{0,2}|(?! (?:दिय|दिए|दी(?!ज)|चुक|रह|सक)))|करो|करें|करिए|कीजिए|कीजिये|समझाइए)(?: (?:please|प्लीज़|प्लीज))?")
ASKS_LANGUAGE = re.compile(
    r"(?:(?:please|can you|could you|would you|can we|could we|let's|i want to|i'd like to) )*"
    r"(?:speak|talk|respond|reply|answer|continue|switch|tell me|explain|say (?:it|that)|do this)(?: (?:to me|with me|this|it|now))? (?:in |to |(?<=speak )|(?<=talk ))"
    + _LANG.format("a") + r"(?: (?:please|now|from now on))*|in " + _LANG.format("b") + r"(?: please)?|"
    r"(?:(?:please|ab|aap|mujhe|mujhse|कृपया|प्लीज़|प्लीज|अब|आप|मुझे|मुझसे) )*" + _LANG.format("c") + " " + _TELL)
# The same without a stop before it, because speech recognition can leave the stop out.
ENDS_WITH_LANGUAGE = re.compile(r"\s(?:(?:and|aur|और) )?(?:(?:please |can you |could you )+(?:speak|talk|reply|continue) (?:in )?" + _LANG.format("a") + r"(?: please)?|"
                                + _LANG.format("b") + " " + _TELL + r")$")
STARTS_WITH_LANGUAGE = re.compile(_LANG.format("a") + " " + _TELL + r"\s")


def split_language(piece):
    """(the language that one clause asks for or None, what else the clause says)."""
    words = " ".join(piece.lower().replace("’", "'").split()).strip(" .,?!।")
    bare = re.sub(r"^(?:(?:and|aur|और|also) )+", "", words)
    for match, rest in ((ASKS_LANGUAGE.fullmatch(bare), lambda m: ""), (ENDS_WITH_LANGUAGE.search(words), lambda m: words[:m.start()]),
                        (STARTS_WITH_LANGUAGE.match(words), lambda m: words[m.end():])):
        if match and not re.search(r"(?:^|\s)(?:jo|ki|se|जो|कि|से)$", rest(match)):  # "a doctor jo Hindi mein baat karein"
            name = next(filter(None, match.groupdict().values()))
            return "hi-IN" if name.startswith(("hindi", "हि")) else "en-IN", rest(match)
    return None, piece


def language_in(text):
    """The language asked for in any clause of a turn. The last request counts."""
    return next(filter(None, (split_language(piece)[0] for piece in reversed(CLAUSE.split(text)) if piece)), None)


PAUSE = re.compile(
    r"(?:please )?(?:(?:i (?:just )?need |(?:can you |could you )?(?:give me |wait |hold on |just )?)"
    r"(?:a|one) (?:second|sec|minute|moment)|hang on|hold on|let me check|"
    r"(?:ek|एक) (?:minute|second|मिनट|सेक(?:े?ं{1,2}ड|े(?:न|ण)?ड|ण्ड))(?: रुकिए| रुको| ruko| rukiye)?"
    r")(?: please| प्लीज| प्लीज़)?")

CONTINUE = re.compile(
    r"(?:(?:yes|ok|okay|sure) )?(?:please )?(?:carry on|continue|go on|go ahead|"
    r"pick up where we left off|resume|continue (?:the |my )?(?:previous |last )?(?:call|request)|"
    r"जारी रखो|जारी रखें|आगे बढ़िए|हाँ जारी रखें|continue karo|haan continue karo)(?: please)?")

# Only complete administrative phrases. Do not join free text across
# utterances, infer consent or interpret a fragment as a patient's name.
OPENING = re.compile(r"(?:um |uh |well )?(?:i(?:'d| would) like to|can i|could i|i want to|"
                     r"i (?:want|need) (?:a|an)|मुझे एक|मुझे अपॉइंटमेंट के लिए|mujhe ek)")
OPEN_REPLY = "Go ahead. What would you like help with?"
FIELD_START = re.compile(r"(?:well |uh )?(?:(?:my |the )?(?:mobile number|phone number|number|full name|name|"
                         r"date of birth|birthday|code) is|it is|it's|मेरा नाम|मेरा नंबर है|मेरा नाम है|"
                         r"mera naam hai|mera number hai)")
REVISION = re.compile(r"(?:actually|no actually|sorry i meant|i meant|sorry let me start again|"
                      r"i made a mistake|let me correct that|नहीं मेरा मतलब|मेरा मतलब है)")
REVISE = "I have cleared that offer. Which doctor or time would you prefer?"
REPLACEMENT = re.compile(
    rf"(?:(?:no |actually )?(?:i meant|i mean|make that|make it|change it to|instead make it)|"
    rf"(?:not )?(?:{DAY}(?: {TIME})?|{TIME}) (?:no|sorry|actually|i mean|rather|नहीं|nahi|nahin)|"
    rf"not (?:{DAY}(?: {TIME})?|{TIME})) "
    rf"(?P<new>{DAY}(?: {TIME})?|{TIME})(?: instead| please| mein| में| को| प्लीज| प्लीज़)?")
CORRECT_DIGITS = re.compile(
    r"(?:no |sorry |actually )?(?:i meant|it should be|the correct number is|"
    r"the (?:last|final) (?P<count>two|three|four|five|2|3|4|5) digits (?:are|should be)) (?P<digits>.+)")


HINDI_CUES = {token: pair[0] for pair in (
    ("कितने","kitne"), ("कितनी","kitni"), ("किधर","kidhar"), ("होती","hoti"), ("होता","hota"),
    ("मुझे", "mujhe"), ("चाहिए", "chahiye"), ("मेरा", "mera"), ("मेरी", "meri"),
    ("मेरे", "mere"), ("है", "hai"), ("हैं", "hain"), ("आप", "aap"), ("क्या", "kya"),
    ("करना", "karna"), ("करनी", "karni"), ("चाहता",), ("चाहती",), ("कल", "kal"),
    ("लिए","liye"), ("करें",), ("बताओ", "batao"), ("मैं",), ("सुन",),
    ("रहे","rahe"), ("बोल","bol"), ("नहीं","nahi","nahin"), ("करूँ","karu","karun"),
    ("पहली","pehli"), ("बार","baar"), ("किससे","kisse"), ("समझ","samajh","samajhna"),
    ("करूँगी","karungi"), ("बताना","batana"), ("कहाँ","kahan"), ("आना",),
    ("मदद","madad"), ("हूँ","hu","hoon"), ("थोड़ा","thoda"), ("रहा","raha"), ("कराना",), ("कब", "kab"), ("दीजिए","दीजिये","dijiye"),
) for token in pair}


# A preference inside a longer turn controls the voice only. Do not
# strip the command from the original utterance or skip the other requests.
_INLINE_LANGUAGE = re.compile(
    r"(?:\b(?:speak|reply|respond|answer|talk|continue|switch) (?:to me )?(?:in|to) "
    r"(?P<en>english|hindi)\b|(?P<hi>हिंदी|हिन्दी|अंग्रेजी|अंग्रेज़ी|इंग्लिश|english|hindi) "
    r"(?:में|me|mein) (?:बोलिए|बताइए|बोलो|बताओ|bolo|boliye|batao|bataiye))")


# A complete non-clinical transfer command. Never match just a word
# in a longer statement that may require urgent screening.
_DIRECT_STAFF = re.compile(
    r"(?:कृपया |मुझे |हमें )?(?:(?:रिसेप्शन|फ्रंट डेस्क|अस्पताल|स्टाफ) (?:के |पर )?)?"
    r"(?:किसी (?:व्यक्ति|इंसान|कर्मचारी|नर्स)|रिसेप्शन|स्टाफ|नर्स|रिसेप्शनिस्ट) से "
    r"(?:बात (?:करनी है|करना है|कराइए|करा दो|करवाइए|करा दीजिए)|मिलाइए)|"
    r"(?:mujhe |please )?(?:reception|staff|receptionist|nurse|kisi insaan) se "
    r"baat (?:karni hai|karna hai|karwa do|kara do|karaiye)")


def direct_staff(text):
    return _DIRECT_STAFF.fullmatch(text) is not None


LEAD_IN = re.compile(r"^\W*(?:(?:by the way|u+m+|u+h+|h+m+|listen|one (?:more|other|last|quick) (?:thing|question)|(?:just )?(?:one|a|a quick|a small) question|"
                     r"suniye|ek (?:aur )?baat(?: batai?ye)?|वैसे|सुनिए|एक (?:और )?बात(?: बताइए)?)\s*[.,…!:।-]+\s*)+(?=\S+\s+\S)", re.I)


# In a Hindi sentence the recogniser writes everyday English words in English letters: "दूसरा वाला time book कर दो",
# "कल नहीं, Friday को". Everything that reads Hindi here knows them in Hindi letters. Only words of arranging a visit are
# listed: names and anything about health are left exactly as they came.
IN_HINDI = {en: hi for line in """doctor डॉक्टर|doctors डॉक्टर|appointment अपॉइंटमेंट|appointments अपॉइंटमेंट|book बुक|booking बुकिंग|confirm कन्फर्म|cancel कैंसल
change चेंज|time टाइम|slot स्लॉट|number नंबर|phone फोन|mobile मोबाइल|morning सुबह|afternoon दोपहर|evening शाम|tomorrow कल|today आज|monday सोमवार
tuesday मंगलवार|wednesday बुधवार|thursday गुरुवार|friday शुक्रवार|saturday शनिवार|sunday रविवार|first पहला|second दूसरा|third तीसरा|ok ठीक है|okay ठीक है
yes हाँ|please प्लीज़|fees फीस|fee फीस|parking पार्किंग|pharmacy फार्मेसी|canteen कैंटीन|lift लिफ्ट|report रिपोर्ट|reports रिपोर्ट|department विभाग""".splitlines()
            for en, hi in (pair.split(" ", 1) for pair in line.split("|"))}


def one_script(text):
    if not re.search(r"[\u0900-\u0963]", text):
        return text
    text = re.sub(r"\b[Dd]r\b(?=\s+[\u0900-\u0963])", "डॉक्टर", text)        # "Dr को", not "Dr Vikram Singh को"
    return re.sub(r"\b(?<![-'])[A-Za-z]+\b(?!['-])", lambda m: IN_HINDI.get(m[0].lower(), m[0]), text)


def as_said(text):
    """The caller's words as they were meant. The recogniser writes "Dr." and a full stop there is not the end of a
    sentence: "मुझे माँ के घुटने के लिए Dr. को दिखाना है" was cut in two and the knee was lost. It also writes a pause as a
    full stop: "By the way. Which doctor will I be seeing?" is one question."""
    text = re.sub(r"\s*[।॥]\s*", ". ", text).strip()      # the Hindi full stop was read as part of the word before it: "दीजिए।"
    text = re.sub(r"\b(Dr|Mr|Mrs|Ms|Prof|dr|mr|mrs|ms|prof)\.(?=\s|$)", r"\1", text)
    return one_script(LEAD_IN.sub("", text))


def inline_language(text):
    matches = list(_INLINE_LANGUAGE.finditer(text))
    if len(matches) != 1 or re.search(
            r"\b(?:not|never|don't|doesn't|won't|cannot|can't|nahi|mat|he|she|they|staff|doctor|interpreter)\b|नहीं|मत", text):
        return None
    m = matches[0]
    return "hi-IN" if (m["en"] or m["hi"]) in {"hindi", "हिंदी", "हिन्दी"} else "en-IN"


def automatic_language(text):
    """Require sentence evidence. Loan words, numbers and names are weak signals."""
    parts = set(text.split())
    if len(parts) < 3 or LANGUAGE.fullmatch(text):
        return None
    # Whole Hindi sentences can consist mostly of inflected content words.
    # Never use names, numbers or just the script to change voice.
    if (len(re.findall(r"[ऀ-ॿ]+",text)) >= 4 and parts & {"किस","कौन","कब","किधर","क्या","कहां","कहाँ"}
            and parts & {"लिए","में","है","हैं","को","की","का","के"}):
        return "hi-IN"
    # Inflected declarative questions need not contain a wh-word. Require
    # both grammatical particles and a verb, never just Devanagari or a name.
    if (len(re.findall(r"[ऀ-ॿ]+", text)) >= 4
            and parts & {"की","का","के","को","से","पर","मैं","हम","बिना","में","नहीं","तक","मुझे"}
            and parts & {"हूँ","हूं","हैं","है","होगा","होगी","रहेगा","रहेगी","रहेंगे","सकता","सकती","चाहिए","मिलेगा","चाहता","चाहती"}):
        return "hi-IN"
    # Count the same Hindi word only once even if both scripts occur.
    if len({HINDI_CUES[word] for word in parts if word in HINDI_CUES}) >= 2:
        return "hi-IN"
    if not re.search(r"[\u0900-\u097f]", text) and len(parts & {
            "can","could","you","me","i","would","like","want","where","is","the","need",
            "please","my","an","for","how","do","book","appointment","hear","check"}) >= 3:
        return "en-IN"
    return None
