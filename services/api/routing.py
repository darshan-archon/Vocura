"""Conservative administrative routing. Clinical questions always go to staff."""
import re
import unicodedata

from safety import plain_request, wants_a_person
from speech_rules import DENIED, NO, mixed_urgent, review_only, surface

URGENT = re.compile(
    r"\b(chest pain|can(?:not|'t| not|t| t) breathe?|struggling to breathe?|difficulty breathing|"
    r"heavy bleeding|bleeding heavily|passed out|unconscious|emergency|urgent|distress|"
    # DENIED is a denial that nothing after it takes back: "नहीं था, अब है" is chest pain now.
    rf"saans nahi(?:n)?|seene (?:mein|me) dard(?!{DENIED}))\b|सांस नहीं|साँस नहीं|"
    rf"सीने में दर्द(?!{DENIED})|बेहोश|आपातकाल"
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
    r"|\b(?:kill(?:ing)? (?:myself|himself|herself)|suicid\w*|end (?:my|his|her) life|want to die|let me die|self[- ]harm|"
    r"seizures?|convulsions?|having (?:a )?fits?|stroke(?! of luck)|face (?:is )?drooping|slurred speech|collapsed|"
    r"(?:not|isn't|is not|won't|will not) waking up|(?:not|isn't|is not) breathing|"
    r"(?:a lot of|lots of|so much) (?:bleeding|blood)|(?:won't|will not|doesn't|does not|not) stop(?:ping)? bleeding|"
    r"(?:can(?:not|'t| not)|could(?:n't| not)|unable to) stop (?:the |his |her |my )?bleeding|bleeding (?:won't|will not|doesn't|does not) stop|overdose|pain in (?:my|his|her|the) chest|chest (?:hurts|(?:is )?hurting))\b"
    rf"|(?:सीने|छाती) में(?:(?!नहीं).){{0,25}}दर्द(?!{DENIED})"
    # "Not a lot of pain" is still some pain.
    r"|(?:सीने|छाती) में(?:(?!नहीं).){0,12}(?:बहुत|ज़्यादा|ज्यादा|तेज|काफ)(?:(?!नहीं).){0,10}दर्द(?!\s*(?:नहीं|नही))"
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
    r"|आत्महत्या|जान दे|मरना चाहत|दौरा पड़|दौरे पड़|झटके आ|लकवा|खून (?:बहुत|र[ुू]क नहीं|बंद नहीं)|बहुत खून"
)


def _compiled(*patterns):
    """One rule from readable parts, spelled the way handoff_reason normalizes what was heard."""
    return re.compile(unicodedata.normalize("NFKC", "|".join(patterns)))


# CLINICAL REVIEW NEEDED before any real use: no clinician has approved the wording of WARNING_SIGNS and WARNING_EVENTS.
# They only ever add urgent calls. A turn they do not match goes on exactly as before, to the model's safety screen.
_WHO = (r"(?:he|she|patient|child|baby|kid|son|daughter|mom|mum|mother|mummy|dad|father|papa|wife|husband|brother|sister|"
        r"friend|grand(?:mother|father|ma|pa)|aunt|uncle)")
_CANT = r"(?:can(?:not|'t| not|t| t)|couldn't|unable to|not able to)"
_ILL = r"(?:numb(?:ness)?|weak(?:ness)?|paraly[sz]ed)"
_WORD = rf"(?: (?!{NO})\S+)"                       # any word but a Hindi "no"
_SIDE = r"(?:एक|1|ek|बाईं|बायीं|दाईं|दायीं|baayi|daayi) (?:तरफ़?|taraf)"   # normalize_turn writes "एक" as 1
_SUDDEN = r"(?:अचानक|achanak)"
WARNING_SIGNS = _compiled(
    # Stroke signs
    r"\b(?:face|mouth) (?:(?:is|has|looks?|feels|went|gone|got|become|suddenly|all) )*(?:crooked|droopy|droop(?:ing|ed)|twisted)\b",
    r"\bspeech (?:(?:is|has|become|became|suddenly|all) )*slurr(?:ed|ing)\b|\bslurring (?:(?:his|her|my|their) )?(?:words|speech)\b",
    rf"\b(?:one|left|right) side(?: of (?:(?:my|his|her|the) )?(?:body|face))?(?: (?!not\b|isn't)\w+){{1,2}} {_ILL}\b",
    rf"\b{_ILL} (?:on|in|down|of) (?:(?:my|his|her|the) )?(?:whole )?(?:one|left|right) side\b|\bsudden {_ILL}\b",
    rf"\bsuddenly (?:(?:my|his|her) )?(?:\w+ )?(?:arm|leg|hand|face|side)s? (?:(?!not\b|isn't)\w+ ){{0,2}}{_ILL}\b",
    rf"\bsuddenly {_CANT} (?:speak|talk)\b",
    rf"(?:चेहरा|मुंह|मुँह|\b(?:chehra|muh|munh))(?: {_SIDE}(?: से| se)?)?(?: थोड़ा| thoda| {_SUDDEN})? (?:टेढ़ा|तिरछा|लटक|tedha|teda|tir?chh?a|latak)",
    rf"{_SIDE}{_WORD}{{0,4}} (?:सुन्न|sunn\b)|(?:आधा शरीर|aadha sharir){_WORD}{{0,2}} (?:सुन्न|sunn\b)|{_SUDDEN}{_WORD}{{0,4}} (?:सुन्न|sunn\b)",
    rf"(?:हाथ|पैर|\b(?:haa?th|pair))(?: {_SUDDEN}| बिल्कुल| भी| bilkul| bhi)* (?:काम|kaam) (?:(?:करना|karna) (?:बंद|band)|{NO} (?:कर रह|kar rah))",
    rf"(?:ज़ुबान|जुबान|ज़बान|जबान|\bzuba+n|\bzaba+n){_WORD}? (?:लड़खड़ा|la[dr]kha[dr]a)|{_SUDDEN}(?: \S+){{0,3}} (?:बोल|bol) {NO} (?:पा|pa)",
    # Not regaining consciousness
    rf"(?<!\S)(?:होश|hosh) (?:{NO} (?:आ|आया|आयी|आई|है|हैं|aa|aa?ya|aa?yi|hai|hain)|(?:में|mein|me) {NO})(?!\S)(?! (?:कि|ki)(?!\S))",
    r"\b(?:not|n't|never) (?:\w+ )?regain(?:ing|ed)? consciousness\b",
    # "Emergency" as the Hindi recogniser wrote it through noise. Only as the whole report, never in "emergency contact".
    r"^(?:(?:यह|ये) )?इमजसी है(?: है)?$",
    # Sudden sight loss
    rf"\bsuddenly (?:\w+ )?blind\b|\bcan(?:not|'t| not|t) see (?:(?:anything|properly|clearly) )?(?:suddenly|all of a sudden)\b",
    r"\bsudden(?:ly)? (?:(?:my|his|her|the) )?(?:vision|eyesight|sight) (?:loss|(?:(?:has|is|just) )?(?:gone|went|lost|disappeared))\b",
    rf"{_SUDDEN}{_WORD}{{0,4}} (?:(?:दिखना|दिखाई देना|dikhna|dikhai dena) (?:बंद|कम|band|kam))",
    rf"{_SUDDEN}(?: (?!रिपोर्ट|report|ऐप|एप|app|अपॉइंटमेंट|बुकिंग|booking|slot|स्लॉट|{NO})\S+){{0,4}} (?:दिखाई|दिख|dikhai|dikh) {NO}",
    # Someone who does not respond or wake
    rf"\b{_WHO}(?:'s| s| is| has| was)? (?:not|isn't|isnt|isn t) responding\b(?! (?:to|on) (?:\w+ ){{0,2}}(?:e-?mails?|messages?|calls?|texts?|phone|whatsapp|sms)\b)",
    rf"\b{_WHO}(?:'s| s)?(?: (?:is|was|has|became|become|gone|went|now|completely)){{0,3}} unresponsive\b",
    rf"\b{_CANT} wake (?:him|her|them|(?:my|the) {_WHO})\b(?!(?: up)? (?:early|on time|at|in|before|by|till|until|for)\b)",
    rf"\b{_WHO} (?:won't|will not|wont|doesn't|does not|can't|cannot) wake up\b(?! (?:early|on time|at|in|before|during|by|till|until|late|for)\b)",
    # Overdose and poison
    r"\boverdos(?:ed|ing)\b|\b(?:took|taken|swallowed|ate|eaten|consumed) (?:\w+ ){0,2}too many (?:\w+ ){0,2}(?:pills?|tablets?|capsules?|medicines?|painkillers?)\b",
    r"\b(?:took|taken|swallowed|ate|consumed) (?:a |the )?(?:whole|entire|full) (?:bottle|strip|packet) of (?:\w+ ){0,2}(?:pills|tablets|capsules|medicines?|syrup)\b",
    r"\bswallowed (?:(?:some|sleeping|a bunch of|a handful of) )+(?:pills|tablets)\b|\b(?:took|taken) (?:some )?poison\b|\b(?:was|been|is|got) poisoned\b",
    r"\b(?:swallowed|drank|drunk|ate|eaten|consumed) (?:(?:some|a little|rat|toilet|floor) )*(?:poison|bleach|acid|phenyl|kerosene|detergent|pesticide|cleaning (?:liquid|fluid))\b",
    rf"(?:ज़हर|जहर|फिनाइल|तेज़ाब|कीटनाशक|\b(?:zeh[ae]?r|jah[ae]?r|phenyl|tezaab|poison)){_WORD}? (?:खा|पी|पि|निगल|kha|pee|pi|nigal)",
    rf"(?:ज़्यादा|ज्यादा|\b[zj]ya+da){_WORD}{{0,3}} (?:गोली|गोलियां|गोलियाँ|दवा|दवाई|goli\w*|dawai?|dawa+i){_WORD}? (?:खा|kha) (?:ली|लीं|li|lee|liya|ga[iy]\w*|गई|गया)",
    rf"(?:नींद की|\bnee?nd ki) (?:गोली|गोलियां|गोलियाँ|goli\w*) (?:बहुत|bahut)? ?(?:ज़्यादा|ज्यादा|[zj]ya+da|सारी|saari) (?:खा|kha)",
    # Self-harm
    r"\bend it all\b|\b(?:do not|don't|dont) want to (?:live|be alive)\b(?! (?:in|at|with|near|here|there|like|far|away)\b)",
    r"\b(?:want\w*|going|trying|thinking|thoughts|feel like) (?:to |of |about )?(?:hurt|harm|cut)(?:t?ing)? (?:myself|himself|herself)\b|\bharm(?:ed|ing)? (?:myself|himself|herself)\b",
    r"\bcut(?:ting)? (?:my|his|her) (?:own )?wrists?\b|\bt(?:ake|ook|aking) (?:my|his|her) own life\b|\b(?:wants|wanted|going) to die\b|\bbetter off dead\b",
    r"\bkhud ?k(?:u|hu)shi\b|\ba+tma ?hatya\b|\bmarna chaht|\bjee?na nahi[n]? chaht|\bjaan de (?:d|r)|खुदकुशी|ख़ुदकुशी|जीना (?:नहीं|नही) चाहत|(?:खुद|ख़ुद) को (?:मार|खत्म|ख़त्म|नुकसान)",
    # Heart attack happening now
    r"\b(?:(?:having|getting|like)(?: a)?|(?:this|it|it's|(?:this|it) is|be) a) (?:mild |massive |major |sudden )?heart attack\b|^(?:help )?heart attack\W*$",
    # Bleeding, blue lips, fits, fainting, chest pain, breath
    r"\bbleeding (?:(?:very|so) )?(?:a lot|badly|profusely|non ?stop)\b|(?:खून|ख़ून) बह रह|\bkhoon (?:beh|bah) rah|\bbahut khoon (?:beh|bah|nikal)|\bkhoon band nahi",
    r"\bblue lips\b|\blips? (?:(?:are|is|look|looks|have|has|turning|turned|gone|going) )*blue\b",
    rf"\b(?:face|{_WHO})(?: is| has)? (?:turning|turned|gone|going) blue\b|(?:होंठ|होठ|चेहरा) (?:नीले|नीला) (?:पड़|हो)",
    r"\bconvulsing\b|\bfitting now\b|\bbehosh (?:ho rah|pad)|\bchest hurts\b|\bcan(?:not|'t| not|t| t) breathe?\b|\bstruggling to breath\b",
)
# The same words are often history given while booking a follow-up, so these do not count when it was long ago.
_FELL = r"\b(?:fell|fallen|had a fall|slipped)\b(?! (?:in love|asleep|ill|sick|behind|dis[ck]|(?:my|his|her) mind)\b)"
WARNING_EVENTS = _compiled(
    r"\b(?:had|suffered) (?:a )?(?:mild |massive |major )?(?:heart attack|fit)\b|\bparaly(?:sis|tic) (?:attack|stroke)\b|\b(?:lakwa|paralysis) (?:ma+ra?|pada?|ho|aa)(?: ga[iy]| hai|$)",
    r"(?:\bheart attack|\bdil ka daura|हार्ट ?अटैक|हर् ट टक|हरत अटक)(?: \S+)? (?:aa|aa?ya|hua|pada|आ|आया|हुआ|पड़ा)(?= |$)",
    r"(?<!never )\blost consciousness\b",
    r"\b(?:badly burn(?:t|ed)|severe(?:ly)? burn(?:s|t|ed)?)\b",
    r"\b(?:lost|losing) (?:(?:all|my|his|her|their) )?(?:vision|sight|eyesight)\b(?! of\b)|\bwent blind\b",
    r"(?:आंखों?|आँखों?|\ba+nkho?n?)(?: \S+){0,2} (?:रोशनी|नज़र|नजर|roshni|na[zj]ar) (?:चली ग|chali ga)",
)
WARNING_FALLS = _compiled(
    rf"{_FELL}.{{0,40}}\b{_CANT} (?:\w+ )?(?:move|walk|stand|get up|sit up)\b(?! (?:the|my|his|her|our) (?:appointment|booking|slot|visit)\b)|{_FELL}.{{0,40}}\bnot (?:moving|getting up)\b",
    rf"\b{_CANT} (?:move|stand|get up)\b.{{0,30}}{_FELL}",
    rf"(?<!\S)(?:गिर\S{{0,3}}|gir(?:e|i|kar)?)(?: \S+){{0,7}} (?:हिल|डुल|चल|चला|उठ|खड़ा|खड़े|खड़ी|hil|dul|chal|chala|uth|utha|khad[aei]|khade)(?: \S+){{0,2}} {NO} (?:हो|पा|जा|रह|ho|pa|ja|rah)",
)
LONG_AGO = _compiled(
    r"\b(?:years?|months?|weeks?) (?:ago|back)\b|\blast (?:year|month)\b|\b(?:since|for|from) (?:\w+ ){0,2}(?:months?|years?|childhood|birth)\b|\b(?:in childhood|as a child|in (?:19|20)\d\d)\b",
    r"(?:पिछले|pichh?le) (?:साल|महीने|sa+l|mahine)|(?:साल|महीने|\bsa+l|\bmahine) (?:पहले|pehle|pahle)",
)
HISTORY = _compiled(r"\b(?:follow ?ups?|rehab\w*)\b")   # says why they come. Someone can still fall at a follow-up.
RIGHT_NOW = _compiled(r"\b(?:now|again|just|today|right away|abhi|aaj|phir|dobara)\b|अभी|आज|फिर|दोबारा")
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
# "Who's speaking?" Only as a whole sentence: nothing else said with it may be passed over.
WHO_IS_IT = re.compile(
    r"(?:(?:hello|hi|hey|sorry|ji|haan|हेलो|हैलो|नमस्ते|जी|हाँ|अच्छा) )*(?:"
    r"who(?: is|'s) (?:this|that|speaking|talking|there|it)|who are you|who am i (?:speaking|talking) (?:to|with)|may i know who(?: is|'s) speaking|"
    r"(?:aap |tum |yeh |ye )?kaun (?:bol|baat kar) (?:rah[eai]|raha) (?:hain|hai|ho)|(?:aap|tum) kaun (?:hain|hai|ho)|"
    r"(?:आप |तुम |ये |यह )?कौन (?:बोल|बात कर) (?:रहे|रही|रहा) (?:हैं|है|हो)|(?:आप|तुम) कौन (?:हैं|है|हो))(?: please| जी| ji)?")
ASKS_FOR_STAFF = re.compile(r"\b(?:want|need|connect|transfer|put me|let me|give me|(?:can|could|may) i (?:speak|talk))\b"
                            r"|बात (?:कराओ|कराइए|कराएँ|करवाइए|करनी है|करना है)|\bbaat (?:karao|karni|karna)\b")


def asks_if_automated(text):
    text = " ".join(unicodedata.normalize("NFKC", text).casefold().replace("’", "'").split())
    if WHO_IS_IT.fullmatch(" ".join(re.sub(r"[^\w'\s\u0900-\u097f]", " ", text).split())):
        return True
    return bool(AUTOMATED.search(text)) and not ASKS_FOR_STAFF.search(text)


# "My phone fell and does not work now", "the car fell over, I cannot drive it". Only when the thing itself is what fell and
# what does not work: "चल नहीं पा रहा" after a bike fell is a rider who cannot walk.
_THEN = r"(?: (?:है|था|hai|tha|और|aur|अब|ab|तो|to))*"
_END = r"(?: (?:है|हूँ|हूं|hai|hoon|hu))?(?=[\s,.;।!?]*$)"
THING_FELL = _compiled(
    rf"(?:फ़ोन|फोन|मोबाइल|लैपटॉप|\bphone|\bmobile|\blaptop) (?:गिर|gir) (?:गया|gaya){_THEN} (?:चल|chal) {NO} (?:रहा|raha){_END}",
    rf"(?:गाड़ी|कार|बाइक|\bga+di|\bcar|\bbike) (?:गिर|gir) (?:गई|gayi){_THEN} (?:चला|chala) {NO} (?:पा|pa) (?:रहा|रही|raha|rahi){_END}",
)
NEGATION = re.compile(r"\b(no|without|denies|do not have|don't have|not an?|not)\s+$")
_DENIED_AFTER = re.compile(rf"\S*{DENIED}")       # "चेहरा टेढ़ा नहीं है"


def _warning(text):
    found, now = list(WARNING_SIGNS.finditer(text)), RIGHT_NOW.search(text)
    if now or not LONG_AGO.search(text):
        found += WARNING_FALLS.finditer(THING_FELL.sub(" ", text))
        if now or not HISTORY.search(text):
            found += WARNING_EVENTS.finditer(text)
    return any(not NEGATION.search(text[:m.start()]) and not _DENIED_AFTER.match(text, m.end()) for m in found)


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
    if any(not NEGATION.search(text[:m.start()]) for m in matches) or _warning(text):
        return "Urgency or distress"
    if STAFF.search(without_refusals(text)):
        return "Caller requested staff"
    if matches or CLINICAL.search(text) or INJURY.search(text) or CLINICAL_QUESTION.search(text):
        return "Clinical question for staff"
    # Anything else said with the request may be a symptom, so the model's safety screen must read it first.
    # main.py offers staff after that screen.
    if wants_a_person(surface(text)) and plain_request(surface(text)):
        return "Caller requested staff"
    return None
