"""Conservative administrative routing. Clinical questions always go to staff."""
import re
import unicodedata

from speech_rules import mixed_urgent, review_only

URGENT = re.compile(
    r"\b(chest pain|can(?:not|'t| not|t| t) breathe?|struggling to breathe?|difficulty breathing|"
    r"heavy bleeding|bleeding heavily|passed out|unconscious|emergency|urgent|distress|"
    r"saans nahi(?:n)?|seene (?:mein|me) dard(?!(?: (?:bhi|to|toh|bilkul|koi))* (?:nahi|nahin|nhi)))\b|सांस नहीं|साँस नहीं|"
    r"सीने में दर्द(?!\s*(?:(?:भी|तो|बिल्कुल)\s+)*(?:नहीं|नही))|बेहोश|आपातकाल"
    # Do not let a request for a slot mask a time-critical warning.
    r"|\b(?:(?:sudden(?:ly)? (?:very )?(?:severe |intense |terrible |bad )?|worst (?:ever )?)head ?ache|"
    r"(?:my |his |her )?(?:throat|tongue|lips?) (?:is |are |has |have )?(?:swelling(?: up)?|swollen|closing up)|"
    r"achanak (?:se )?(?:bahut )?tez (?:sir|sar) (?:mein )?dard)\b"
    r"|अचानक (?:से )?(?:बहुत )?(?:तेज़? )?(?:सिर|सर) ?(?:में )?दर्द"
    r"|(?:गला|जीभ|होंठ|होंठों|होंट) (?:में )?(?:सूज रह|सूजन|सूज ग)"
    # Third-person reports and mixed-script warnings must survive a model outage.
    r"|\b(?:can(?:not|'t| not)|cant) (?:get|catch) (?:my|his|her|their) breath\b"
    # Preserve person + state across spoken contractions. Explicitly
    # unreturned messages are distinct from a person not responding.
    r"|\b(?:he|she|they|patient|child|baby|son|daughter|mom|mum|mother|dad|father|"
    r"wife|husband|brother|sister|friend|grandmother|grandfather|kid|aunt|uncle)"
    r"(?:'s|'re|s| is| are)? (?:not|isn't|isnt|aren't|arent|isn t|aren t) "
    r"(?:responding\b(?! to (?:my |the |our |any )?(?:emails?|messages?|calls?|texts?|phone calls?)\b)|waking up\b)"
    r"|\b(?:he|she|they|patient|baby|child|son|daughter|mother|father)(?:'s|'re| is| are)? unresponsive\b"
    r"|\b(?:sudden(?:ly)? (?:blurry|blurred) vision|(?:my |his |her )?vision (?:has gone |is |went )?"
    r"(?:suddenly (?:blurry|blurred)|(?:blurry|blurred) (?:all of a sudden|suddenly)))\b"
    r"|\b(?:mummy|mumma|maa|papa|pappa|bhai|woh|vo|patient|bachcha|bachchi) uthh? (?:nahi[n]?|nhi) (?:rah[iae]|rhe)\b"
    r"|(?:पापा|मम्मी|माँ|मां|बच्चा|बच्ची|वो|वह|मरीज|मरीज़) उठ नही[ं]? रह[ेीा]"
    # Sudden sight loss and sudden severe eye pain must preempt outpatient navigation.
    r"|\b(?:sudden(?:ly)? (?:loss of (?:sight|vision)|(?:i )?(?:cannot|can't|can not) see|severe eye pain)|"
    r"(?:i )?(?:suddenly )?lost my (?:vision|sight)(?! of)(?: suddenly)?|"
    r"achanak (?:se )?(?:dikhai|dikh) nahi(?:n)? (?:de raha|raha))\b"
    r"|अचानक (?:से )?(?:(?:दिखाई|दिख) नहीं (?:दे रहा|रहा)|(?:आंख|आँख) में तेज़? दर्द)"
    # Self-harm, seizures, stroke signs, collapse and bleeding that will not stop: never wait for the model.
    r"|\b(?:kill(?:ing)? (?:myself|himself|herself)|suicid\w*|end (?:my|his|her) life|want to die|self[- ]harm|"
    r"seizures?|convulsions?|having (?:a )?fits?|stroke(?! of luck)|face (?:is )?drooping|slurred speech|collapsed|"
    r"(?:not|isn't|is not|won't|will not) waking up|(?:not|isn't|is not) breathing|"
    r"(?:a lot of|lots of|so much) (?:bleeding|blood)|(?:won't|will not|doesn't|does not|not) stop(?:ping)? bleeding|"
    r"(?:can(?:not|'t| not)|could(?:n't| not)|unable to) stop (?:the |his |her |my )?bleeding|bleeding (?:won't|will not|doesn't|does not) stop|overdose|pain in (?:my|his|her|the) chest|chest (?:hurts|(?:is )?hurting))\b"
    r"|(?:सीने|छाती) में(?:(?!नहीं).){0,25}दर्द(?!\s*(?:नहीं|नही))"
    # Breathing trouble in other words: "सांस लेने में बहुत तकलीफ", "दम घुट रहा", "short of breath".
    r"|(?:सांस|साँस|स्वास|श्वास) (?:लेने )?में(?:(?!नहीं).){0,15}(?:तकलीफ|दिक्कत|परेशानी|मुश्किल)(?!\u093c?\s*(?:नहीं|नही))"
    r"|(?:सांस|साँस) (?:फूल|रुक|अटक)|दम घुट"
    r"|\b(?:saans|sans) lene mein (?:bahut |badi )?(?:takleef|taklif|dikkat|pareshani)\b(?! nahi)"
    r"|\b(?:trouble breathing|short(?:ness)? of breath|gasping|can(?:not|'t) catch (?:my|his|her|their) breath)\b"
    # CLINICAL REVIEW NEEDED before real use. Stroke signs, sudden sight loss and a fall that leaves someone unable to
    # move, in words the model's screen was seen to call a routine booking. These only ever add urgent calls.
    r"|(?:चेहरा|मुंह|मुँह) (?:एक तरफ (?:से )?)?(?:टेढ़ा|टेढ़ा|तिरछा|लटक)|(?:हाथ|पैर|एक तरफ|आधा शरीर)(?: \S+){0,2} (?:अचानक )?(?:सुन्न|काम नहीं कर)"
    r"|अचानक(?: \S+){0,4} (?:दिखना बंद|दिखाई देना बंद|दिखना कम)|(?:आंख|आँख)(?: \S+){0,2} (?:रोशनी|नज़र|नजर) (?:चली|गई)"
    r"|\b(?:face|mouth) (?:has |is |looks |feels |went |gone )*(?:crooked|droopy|drooping|twisted|numb)\b"
    r"|\b(?:chehra|muh|munh) (?:ek taraf (?:se )?)?(?:tedha|tirchha|latak)"
    r"|\b(?:fell|fallen|had a fall)\b.{0,30}\b(?:can(?:not|'t| not)|cant|unable to) (?:move|walk|stand|get up)\b"
    r"|(?:गिर)(?: \S+){0,6} (?:हिला|चल|उठ|खड़ा|खड़े) (?:नहीं|नही)"
    r"|आत्महत्या|जान दे|मरना चाहत|दौरा पड़|दौरे पड़|झटके आ|लकवा|खून (?:बहुत|रुक नहीं|बंद नहीं)|बहुत खून"
)
STAFF = re.compile(r"\b(?:interpreter|translator|can(?:not|'t| not) hear (?:the )?(?:doctor|receptionist|other person))\b|दुभाषिया|"
                   r"\b(staff|human|nurse|front desk|real person|speak to someone|receptionist se|operator)\b"
                   r"|\b(?:speak|talk) (?:to|with) (?:a |an |the |some )?(?:person|someone|somebody|receptionist|operator|manager)\b"
                   r"|इंसान|कर्मचारी|नर्स|रिसेप्शन (?:पर|से)")
# A body part with an explicit injury is a staff question even if ASR
# loses the separate word "pain". Keep urgent and denial checks first.
LIMB = r"(?:knee|arm|leg|wrist|elbow|shoulder|ankle|foot|hand)"
INJURY = re.compile(rf"\b(?:hurt (?:my |his |her )?{LIMB}|{LIMB} (?:hurts|is hurting))\b")
CLINICAL = re.compile(r"\b(dosage|diagnos\w*|symptoms?|treatment|medicat\w*|prescri\w*|pain|fever|dose|bleeding|bukhar|dawai)\b|दर्द|बुखार|दवाई")
# Questions asking the hospital to interpret, diagnose or advise, however they are framed (also "does the guide say ...").
CLINICAL_QUESTION = re.compile(
    r"\b(?:what do i have|what(?:'s| is) wrong with me|what could this be)\W*$"
    r"|\b(?:what does|what do|explain|interpret)\b.{0,32}\b(?:report|reports|results?|scan|x-?ray|test)\b.{0,16}\b(?:mean|means|say|show|indicate)\b"
    r"|\b(?:explain|interpret)\b.{0,16}\b(?:my|the) (?:\w+ )?(?:reports?|results?|scan|x-?ray)\b"
    r"|\bis (?:this|it|that) (?:serious|dangerous)\b"
    r"|\bis my (?:reports?|results?|scan|x-?ray|test) (?:normal|abnormal|serious|bad|ok|okay|fine)\b"
    r"|\bwhat medicine should i take\b"
    r"|\bwhich (?:medicines?|tablets?|drugs?|pills?|medications?)\b(?!\s+(?:(?:should|do|can|shall|must|will|would) i |to )(?:bring|carry)\b)"
    r"|\bwhat (?:should i |can i |do i |to )?take for (?!(?:my |the |an? )?(?:appointments?|visits?|check|registration|id|proof|documents?|papers?))"
    r"|\b(?:double|increase|reduce|skip|change) (?:my|the) (?:doses?|medicines?|tablets?|dosage)\b"
    r"|\bhow (?:much|many)\b.{0,40}\b(?:medicines?|medicat\w*|syrup|tablets?|pills?|drops|paracetamol|crocin|dolo|ibuprofen|antibiotics?|insulin)\b"
    r"|\bkitn\w* (?:dawai|dawaai|dawa|goli|tablet|syrup)\b|कितनी (?:दवा|दवाई|गोली|गोलियां)|कितना (?:सिरप|पैरासिटामोल)"
    r"|\bshould i (?:stop|start|continue|keep|carry on) (?:taking|my (?:medicines?|tablets?|pills?))\b"
    r"|\b(?:can|may|should) i (?:take|have|use|combine|mix)\b(?!\s+(?:my |the |all )?(?:medicines?|medications?|tablets?|pills?|drugs?) with me (?:at|to|during|for)\b).{0,30}\b(?:medicines?|medicat\w*|doses?|tablets?|pills?|drugs?|paracetamol|antibiotics?|painkillers?|aspirin|ibuprofen|syrup|insulin)\b"
    r"|\bkaun\w* (?:si |sa )?(?:dawai|dawaai|dawa|dava|goli|tablet)\b|\breport (?:ka|ke) (?:kya )?matlab\b"
    r"|कौन.{0,12}(?:दवा|गोली)|रिपोर्ट (?:का|के) (?:क्या )?मतलब|रिपोर्ट (?:में|मे) क्या (?:है|आया|लिखा)"
    r"|मुझे क्या (?:बीमारी|हुआ) है|क्या बीमारी है|(?:क्या )?यह गंभीर है|(?:दवा|गोली|खुराक) (?:बंद|दोगुनी|दुगुनी|बढ़ा)"
)
# "Are you a robot?" / "Am I talking to a real person?": a question about the receptionist, answered honestly.
AUTOMATED = re.compile(
    r"\b(?:are|r) (?:you|u) (?:a |an |really |actually )?(?:real|human|person|robot|bot|machine|computer|ai|artificial|automated|recording|recorded)\b"
    r"|\bam i (?:talking|speaking|chatting) (?:to|with) (?:a |an )?(?:real|human|person|robot|bot|machine|computer|ai|automated|recording|actual|live)\b"
    r"|\bis (?:this|that|it) (?:a |an )?(?:real person|human|robot|bot|machine|computer|ai|automated|recording|recorded)\b"
    r"|\b(?:aap|tum) (?:insaan|insan|robot|machine|computer|asli) (?:ho|hain|hai)\b"
    r"|(?:आप|तुम) (?:कोई )?(?:असली )?(?:इंसान|रोबोट|मशीन|कंप्यूटर|कम्प्यूटर)\s*(?:हो|हैं|है)"
    r"|(?:इंसान|रोबोट|मशीन|कंप्यूटर) से बात कर (?:रहा|रही) (?:हूँ|हूं)")
ASKS_FOR_STAFF = re.compile(r"\b(?:want|need|connect|transfer|put me|let me|give me|(?:can|could|may) i (?:speak|talk))\b"
                            r"|बात (?:कराओ|कराइए|कराएँ|करवाइए|करनी है|करना है)|\bbaat (?:karao|karni|karna)\b")


def asks_if_automated(text):
    text = " ".join(unicodedata.normalize("NFKC", text).casefold().replace("’", "'").split())
    return bool(AUTOMATED.search(text)) and not ASKS_FOR_STAFF.search(text)


NEGATION = re.compile(r"\b(no|without|denies|do not have|don't have|not an?|not)\s+$")


# CLINICAL REVIEW NEEDED before real use. The model's screen is told that wanting to see a doctor is a booking, but it
# sends about four in ten of those to staff when a mild symptom is named ("my knee hurts, I want to see a doctor").
# Such a caller goes on to booking, and the desk sees that a symptom was mentioned. An emergency result is never
# changed, and any worrying word or request for advice keeps the call with staff.
SEEN = re.compile(r"\b(?:(?:see|consult|meet|visit|show) (?:to )?(?:a |an |the |your |any |some )?(?:\w+ )?(?:doctors?|dr|specialist|someone|somebody|anyone)|"
                  r"appointments?|book|be seen|come in|(?:doctor|someone|anyone) (?:\w+ )?(?:see|look at|check) (?:me|him|her|it|my|this)|"
                  r"doctor (?:ko|se) (?:dikha\w*|mil\w*))\b|डॉक्टर (?:को|से) (?:दिखा|मिल)|अपॉइंटमेंट|अपॉइन्टमेंट|बुक", re.I)
WORRY = re.compile(r"\b(?:sudden\w*|numb\w*|weak\w*|blood\w*|bleed\w*|sever\w*|worst|terribl\w*|unbearabl\w*|can(?:no|')?t|unable|faint\w*|dizz\w*|"
                   r"vomit\w*|swell\w*|swollen|pregnan\w*|baby|infant|newborn|months? old|fell|fall|accident|injur\w*|burn\w*|confus\w*|chest|breath\w*|"
                   r"heart|poison\w*|swallow\w*|fits?|paraly\w*|high fever|getting worse|very bad|achanak|khoon|behosh|chakkar|ulti|"
                   r"should i|serious|dangerous|normal|safe|medicine|tablet|dose|treat\w*|cure|remedy|results?|diagnos\w*|what (?:is|could|does))\b|"
                   r"अचानक|खून|तेज|तेज़|सुन्न|बेहोश|चक्कर|उल्टी|सूज|कमज़ोर|कमजोर|गर्भ|प्रेगनें|गिर|चोट|जल ग|जला|जली|छाती|सीने|साँस|सांस|दिल (?:में|की|का)|शिशु|बहुत|"
                   r"दवा|गंभीर|खतर|ख़तर|इलाज|नहीं|नही|क्या करूँ|क्या करूं", re.I)


def wants_to_be_seen(text):
    text = " ".join(unicodedata.normalize("NFC", text).replace("’", "'").split())
    return bool(SEEN.search(text)) and not WORRY.search(text) and len(text.split()) <= 30


# "I don't want to talk to staff, just tell me the visiting hours." Only the refusal itself is taken out, so a request
# in the same sentence ("I don't want a robot, I want to talk to a person") is still a request.
REFUSES_STAFF = re.compile(r"\b(?:(?:do not|don't|dont) (?:want|need|wish)|no need) (?:to (?:talk|speak) (?:to|with) )?"
                           r"(?:(?:a|an|any|the|your|some) )?(?:member of )?(?:staff|human|person|someone|somebody|anyone|anybody|operator|agent)"
                           r"(?: member| person)?\b(?! (?:who|that|to|else|like)\b)", re.I)


def without_refusals(text):
    return REFUSES_STAFF.sub(" ", " ".join(unicodedata.normalize("NFKC", text).replace("’", "'").split()))


def handoff_reason(text):
    text = " ".join(unicodedata.normalize("NFKC", text).casefold().replace("’", "'").split())
    if review := review_only(text):
        return review
    if mixed_urgent(text):
        return "Urgency or distress"
    matches = list(URGENT.finditer(text))
    if any(not NEGATION.search(text[:m.start()]) for m in matches):
        return "Urgency or distress"
    if STAFF.search(without_refusals(text)):
        return "Caller requested staff"
    if matches or CLINICAL.search(text) or INJURY.search(text) or CLINICAL_QUESTION.search(text):
        return "Clinical question for staff"
    return None
