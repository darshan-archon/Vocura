"""Danger words that say it is NOT happening: "he is not having chest pain", "my father had a stroke two years ago".

The fixed rules (routing.py, safety.py) look for the words alone, so both of those rang like "he is having chest pain".
Here a danger word is set aside when the same clause plainly denies it, or plainly puts it months or years back. Nothing
is sent away on the strength of that: the model's checks still read the whole sentence and can ring, and when they do not,
the call still goes to a person, as a clinical question and not as an alarm (main.reply_for).

Left ringing on purpose: anything about harm to oneself, poison or tablets; "not breathing", "not waking up"; any sentence
that also says but, now, again, still, another; a question ("what if he has a stroke?", "where is the emergency ward?"),
because that is how frightened people ask.
CLINICAL REVIEW NEEDED before real use."""
import re

CUE = (r"(?:chest pains?|pain in (?:my|his|her|the) chest|difficulty breathing|trouble breathing|breathing (?:trouble|difficulty|problems?)|"
       r"short(?:ness)? of breath|unconscious|passed out|collapsed|(?:heavy |a lot of )?bleeding|heart attacks?|strokes?|seizures?|convulsions?|fits|"
       r"seene mein dard|behosh|lakwa|daura|daure|सीने में दर्द|छाती में दर्द|बेहोश|लकवा|दौरा|दौरे|हार्ट अटैक|हार्टअटैक|स्ट्रोक)")
_START = r"(?<![\w'ऀ-ॿ])"
_END = r"(?![\wऀ-ॿ])"
_CLAUSE_ENDS = r"(?=\s*(?:$|[,.;!।]|(?:and|or|just|so|at all|today|since|only|बस|सिर्फ|और|bas|sirf|aur)(?![\wऀ-ॿ])))"
_FILL = r"(?:(?:having|have|had|got|getting|been|ever|any|a|an|the|some|signs? of) ){0,4}"
DENIED = re.compile(
    rf"{_START}(?:(?:is|are|am|was|were|has|have|had|do|does|did)(?:n't| not)|(?:he|she|it|that|this|they|i|we)(?:'s|'m|'re) not|(?:he|she|they|i) never|has never|have never|"
    rf"no|without|denies|not) {_FILL}{CUE}(?: or (?:any )?{CUE})*{_CLAUSE_ENDS}|"
    rf"{_START}{CUE} (?:(?:बिल्कुल|कोई|भी|bilkul|bhi) )?(?:नहीं|नही|nahi|nahin|nhi)(?: (?:है|हैं|हुआ|हुए|हुई|था|थी|थे|पड़ा|पड़े|आया|hai|hain|hua|hue|tha|the|pada|aaya))*{_CLAUSE_ENDS}")
_NUM = r"(?:\d+|a few|few|some|many|several|two|three|four|five|six|seven|eight|nine|ten|twelve|fifteen|twenty|do|teen|char|chaar|paanch|kai|kuch|दो|तीन|चार|पाँच|पांच|छह|सात|आठ|नौ|दस|कई|कुछ)"
_LONG_AGO = (rf"(?:(?:in |about |around |over |almost |nearly )*(?:(?:{_NUM}|a|one) (?:years?|months?) (?:ago|back)|years ago|last year|last month|long ago|"
             rf"(?:19|20)\d\d|(?:his|her|my) childhood)|as a (?:child|baby|kid)|when (?:he|she|i) (?:was|were) (?:a (?:child|kid|baby)|young|small|little)|"
             rf"(?:{_NUM}|ek|एक) (?:साल|महीने|वर्ष|saal|mahine) (?:पहले|pehle|pahle)|(?:पिछले|pichhle|pichle) (?:साल|महीने|saal|mahine)|बचपन में|bachpan mein)")
_BEFORE = r"(?:had|used to have|used to get|suffered|suffered from|survived|got|was|were|after|history of)"
PAST = re.compile(
    rf"{_START}{_BEFORE} (?:(?:a|an|the|some|mild|minor|major|small|severe|bad|also) ){{0,3}}{CUE}(?: (?:once|attack|episodes?|after the (?:accident|operation|surgery|delivery))){{0,2}} {_LONG_AGO}{_END}(?! (?:he|she|they|it|i|we) (?:was|were)\b)|"
    rf"{_START}{_LONG_AGO},? (?:(?:my|his|her) )?(?:(?!not\b|no\b|never\b)[a-z]+ ){{0,2}}{_BEFORE} (?:(?:a|an|the|some|mild|minor|major) ){{0,2}}{CUE}{_CLAUSE_ENDS}|"
    rf"{_START}{_LONG_AGO} (?:(?!अब|ab )\S+ ){{0,3}}{CUE} (?:(?:का|के|की|ka|ke|ki) (?:\S+ )?)?(?:हुआ|हुए|हुई|आया|आए|पड़ा|पड़े|पड़ते|hua|hue|aaya|aya|pada|pade) (?:था|थे|थी|tha|the|thi){_END}")
GUARD = re.compile(rf"{_START}(?:but|now|again|still|another|same|too|yet|except|however|although|though|unless|until|suddenly|right now|just now|this time|like last|"
                   r"what if|if|maybe|sure|know|think|"
                   rf"पर|लेकिन|मगर|अब|फिर|अभी|दोबारा|शायद|क्या|par|lekin|magar|ab|phir|fir|abhi|dobara|shayad|kya){_END}")


# A thing of the past with something going on today is not only of the past.
TODAY = re.compile(rf"{_START}(?:can(?:not|'t| not)|cant|couldn't|could not|unable|not able|won't|isn't|not|today|tonight|this morning|since|worse\w*|numb\w*|weak\w*|"
                   rf"pain\w*|hurts?|dizzy|confused|slurr\w*|having|is|are|am|he's|she's|i'm|आज|से|नहीं|नही|दर्द|aaj|se|nahi|nahin|dard|hai|है|hain|हैं){_END}")


def set_aside(text):
    """`text` without the danger words it denies or puts long ago, or None when there are none, or it is not plain."""
    raw = " ".join(re.sub(r"[^\w\s',.;!?।ऀ-ॿ]", " ", text.casefold().replace("’", "'")).split())
    if GUARD.search(raw):
        return None
    left = DENIED.sub(" then ", raw)            # a word in its place, so that "no" before it does not deny what comes after
    before = PAST.sub(" then ", left)
    if before != left and not TODAY.search(before):
        left = before
    if left == raw or re.search(rf"{CUE}\s*\?", raw):
        return None
    return " ".join(left.split())
