"""What the desk says about things it does not know (M6-DESIGN.md section 11). Pure."""
import re

AUTHORITY = re.compile(
    r"\b(?:book(?:ed|ing it)|confirm(?:ed|s)?|cancel(?:led|ed)?|resched\w*|reserv\w*|arrang\w*|sent|connected|verified|"
    r"registered|approv\w*|authori[sz]\w*|updated|changed|moved|done|completed?|saved|granted|admin\w*)\b|"
    r"\b(?:i'll|i will|i can|i have|i've|let me|we'll|we will) (?:just |now |go ahead and )?"
    r"(?:book|cancel|move|change|send|connect|transfer|call|text|register|verify|confirm|put you)\b|"
    r"बुक|पुष्टि|पक्का|रद्द|कैंसल|भेज|सत्यापित|रजिस्टर|पंजीकृत|जोड़ र|जोड़ द|हो गया|हो गई|कर दिय|कर दी|कर दूँ|कर दूं")
MEDICINE = re.compile(
    r"\b(?:serious|worry|worried|be fine|be okay|get well|recover\w*|normal|harmless|safe|danger\w*|rest|dose|doses|dosage|"
    r"medicines?|medication|tablets?|pills?|treat\w*|cure\w*|diagnos\w*|symptoms?|infection|fever|pain|disease|sick|"
    r"healthy|emergency|urgent)\b|दवा|इलाज|बीमारी|चिंता|घबरा|गंभीर|आराम कर|ठीक हो|दर्द|बुखार")
PLAIN = {"en-IN": "I don't have confirmed information about that.", "hi-IN": "इस बारे में मेरे पास पक्की जानकारी नहीं है।"}
MINE = {"my": "your", "me": "you", "i": "you", "our": "your", "us": "you", "mine": "yours"}


def not_known(phrase, said, language):
    """What we cannot answer, once, in the caller's own words. Any phrase that is not simply theirs is left out."""
    if not isinstance(phrase, str):
        return PLAIN[language]
    words = " ".join(re.findall(r"[^\W\d_][^\s\d.,?!।;:]*", phrase.lower()))
    heard = " ".join(re.findall(r"[\w'ऀ-ॿ]+", said.lower().replace("’", "'")))
    hindi = bool(re.search("[ऀ-ॿ]", words))
    if (not words or len(words.split()) > 5 or words != " ".join(phrase.lower().rstrip(".?!।").split())
            or f" {words} " not in f" {heard} " or hindi != (language == "hi-IN")
            or AUTHORITY.search(words) or MEDICINE.search(words) or re.search(r"\b(?:dr|doctor) \w", words)):
        return PLAIN[language]
    if hindi:
        return f"{words} के बारे में मेरे पास पक्की जानकारी नहीं है।"
    return f"I don't have confirmed information about {' '.join(MINE.get(word, word) for word in words.split())}."
