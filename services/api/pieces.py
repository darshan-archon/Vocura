"""An emergency told over several turns: "my husband is very sleepy", "he is diabetic", "nothing wakes him".

Every sentence is screened on its own (main.urgent_screen), and a short one means nothing alone: "it's in her chest",
"all twenty of them", "my baby". A short answer means what was said before it. So when what the caller said in the last
few minutes mentions anybody's health, the new words are read again together with it, by the same question about danger
(danger.py), and by one fixed rule for tablets, which that question misses.

It only ever makes a call more urgent. It also covers the answers that skip the other checks because of their words
("yes", "he is my father"): those words are only harmless when what came before them is.
CLINICAL REVIEW NEEDED before real use. Measured on tests/safety_sentences/pieces.json."""
import re

import orchestrator
from speech_rules import surface

SURE = 0.98         # joined sentences are clear-cut: emergencies measured 1.00, "my knee hurts. the left one" 0.96
LINES, MINUTES = 3, 4
_E = r"(?![\wऀ-ॿ])"
# Something about somebody's body, or something swallowed. Wide on purpose: it only decides whether to look again.
HEALTH = re.compile(
    r"(?<![\wऀ-ॿ])(?:pains?|painful|hurts?|hurting|ach\w+|\w+aches?|tablets?|pills?|medicines?|capsules?|strip|syrup|dos(?:e|es|age)|drugs?|blood\w*|bleed\w*|bled|"
    r"breath\w*|chest|heart|head|neck|throat|stomach|fever\w*|temperature|vomit\w*|throw(?:s|ing)? up|threw up|dizzy|dizziness|faint\w*|weak\w*|numb\w*|sweat\w*|"
    r"swell\w*|swollen|puffy|burn\w*|fell|fallen|falling|slipped|hit|blue|pale|sleepy|drowsy|sleeping|unconscious|awake|wak\w+|confus\w*|pregnan\w*|expecting|labou?r|"
    r"fits?|shak\w+|shiver\w*|poison\w*|swallow\w*|drank|drunk|drink\w*|ate|eaten|chok\w+|rash|diabet\w*|sugar|cuts?|injur\w*|accident|wound\w*|stung|sting|bit(?:ten)?|"
    r"sick|ill|unwell|worse|not (?:well|moving|responding|eating|feeding|right|okay|ok)|die|dying|dead|low|hopeless|tired of|give up|"
    r"dard|dukh\w*|dawa\w*|goli\w*|khoon|saans|chhati|seen[ae]|sir|bukhar|ulti\w*|chakkar|behosh|kamzor\w*|sunn|pasina|paseena|sooj\w*|jal\w*|gir\w*|neela|neeli|"
    r"garbh\w*|daur[ae]|zeher|nigal\w*|pi (?:liya|li|gaya|gayi)|kha (?:liya|li|gaya|gayi)|chot|bimar|beemar|tabiyat|"
    r"दर्द|दुख\S*|दवा\S*|गोली|गोलियाँ|गोलियां|खून|सांस|साँस|छाती|सीन[ेा]|सिर|बुखार|उल्टी\S*|चक्कर|बेहोश\S*|कमज़?ोर\S*|सुन्न|पसीन\S*|सूज\S*|जल\S*|गिर\S*|नील\S*|"
    r"गर्भ\S*|दौर[ेा]|ज़?हर|निगल\S*|पी (?:लिया|ली|गया|गई)|खा (?:लिया|ली|गया|गई)|चोट|बीमार|तबीयत|तबियत)" + _E)
# "He took his tablets." "All twenty of them." Only for tablets already taken, never for how many are prescribed.
TAKEN = re.compile(r"(?<![\wऀ-ॿ])(?:took|taken|had|ate|eaten|swallowed|finished|playing with|got (?:in)?to|kha (?:li|liya|gay[ai]|lee|leen)|nigal\w*|"
                   r"खा (?:ली|लीं|लिया|गया|गई)|निगल\S*)" + _E)
TABLETS = re.compile(r"(?<![\wऀ-ॿ])(?:tablets?|pills?|capsules?|medicines?|medication|paracetamols?|crocins?|dolos?|goli\w*|dawa\w*|गोली|गोलियाँ|गोलियां|दवा\S*)" + _E)
_LOTS = (r"(?:[5-9]|[1-9]\d+|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|thirty|forty|fifty|hundred|many|lots|a lot|too many|a handful|"
         r"paanch|chhe|saat|aath|nau|das|pandrah|bees|tees|pachas|bahut|saari|sab|पाँच|पांच|छह|सात|आठ|नौ|दस|पंद्रह|बीस|तीस|पचास|बहुत|सारी|सब)")
ALL_OF_IT = re.compile(
    rf"(?:(?:i think|maybe|about|around|nearly|almost|like|all|the|oh|he|she|they|i|took|had|of|them|it|said|yes|haan|हाँ|शायद|shayad|karib|करीब) )*"
    rf"(?:all of (?:them|it)|the (?:whole|entire|full) (?:\w+)|(?:whole|entire|full) (?:strip|bottle|packet|box)|everything|{_LOTS})"
    rf"(?: (?:of|them|it|tablets?|pills?|or|so|more|maybe|at|once|together|i|think|he|she|took|goliyan|goli|ek|saath|kha|li|गोलियाँ|गोलियां|गोली|एक|साथ|खा|ली|लीं|{_LOTS}))*")
EMPTY = re.compile(r"\b(?:strip|bottle|packet|box|jar)(?:'s| is| was)? (?:now |all |almost |nearly )?empty\b|\b(?:strip|bottle|packet|patta|sheeshi) khaali?\b|(?:स्ट्रिप|शीशी|बोतल|पत्ता) खाली")
BY_A_DOSE = re.compile(r"\b(?:a day|per day|daily|every|each|prescribed|days?|weeks?|months?|course|roz|din)\b|रोज़?|दिन|हफ्ते|महीने")
SIDES = re.compile(r"(?<![\wऀ-ॿ])(?:left|right|both|ones?|side|only|just|mostly|baya|bayan|daya|dayan|dono|बायाँ|बायां|बाएँ|बाएं|दायाँ|दायां|दाएँ|दाएं|दोनों|सिर्फ)" + _E)


def said_before(db, call):
    """The caller's last few lines, oldest first, without numbers and codes."""
    # what a person has already dealt with, or the caller took back, must not ring again
    rows = db.execute("""SELECT said FROM turns WHERE call_id=%s AND said<>'' AND at > clock_timestamp() - %s * interval '1 minute'
        AND at > coalesce(greatest((SELECT max((episode->>'resolved_at')::timestamptz) FROM handoff_archive WHERE call_id=%s),
                                   (SELECT resolved_at FROM handoffs WHERE call_id=%s)), '-infinity')
        ORDER BY at DESC LIMIT %s""", (call, MINUTES, call, call, LINES)).fetchall()
    return [line for (line,) in reversed(rows) if len(re.findall(r"\d", line)) < 3 and "•" not in line and not line.startswith("(")]


def tablets(before, text):
    """Tablets somebody took, and then how many: "my father took his tablets" ... "all twenty of them"."""
    earlier, now = " ".join(map(surface, before)), surface(text)
    if not (TAKEN.search(earlier) and TABLETS.search(earlier)) or BY_A_DOSE.search(now):
        return False
    return bool(EMPTY.search(now) or ALL_OF_IT.fullmatch(now))


def joined(before, text):
    """The sentences to read as one, or "" when nothing before, and nothing now, is about anybody's health."""
    if not before or len(re.findall(r"\d", text)) >= 3:
        return ""
    short = len(text.split()) <= 3
    if not (any(HEALTH.search(surface(line)) for line in before) or short and HEALTH.search(surface(text))):
        return ""
    whole = ". ".join(line.strip().rstrip(".।") for line in [*before, text])
    everyday = SIDES.sub(" ", surface(whole))
    return "" if orchestrator.everyday_worry(everyday) else whole


ABOUT_THEM = re.compile(r"\b(?:breath\w*|conscious|awake|responding|bleed\w*|chest|emergency|urgent|danger|safe|in pain|hurt\w*|fever|vomit\w*|swallow\w*)\b|"
                        r"सांस|साँस|होश|खून|छाती|इमरजेंसी|आपात|दर्द|बुखार")
YES = re.compile(r"(?:(?:yes|yeah|yep|he is|she is|i am|it is|haan|han|ji|a little|very|badly|right now|please|हाँ|हां|जी|बहुत|है) ?)+")


def yes_to_danger(previous, text):
    """A plain yes to a question of ours about how somebody is. The words alone would pass for a yes to a booking."""
    asked = re.split(r"(?<=[.!?।])\s+", (previous or "").strip())[-1]
    return asked.endswith("?") and bool(ABOUT_THEM.search(asked.casefold())) and bool(YES.fullmatch(surface(text)))


def only_when(db, text):
    """"Can we come in the evening?": a time to come and nothing else, which adds nothing to what was said before."""
    from datetime import datetime
    import natural
    said = surface(text)
    return bool(any(natural.when(said, datetime.now().date())) and not orchestrator.SINCE.search(said)
                and orchestrator.every_word_known(db, text))


def look(db, turn, previous, ask):
    """What this turn, read with the ones before it, says about danger now, as a word for the trace, or "". `ask` asks danger.py."""
    if yes_to_danger(previous, turn.text):
        return "yes_to_danger"
    before = said_before(db, turn.call_id)
    if tablets(before, turn.text):
        return "tablets"
    whole = joined(before, turn.text)
    if whole and not only_when(db, turn.text) and ask(whole) == "now":
        return "pieces"
    return ""
