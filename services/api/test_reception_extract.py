"""Phrase table for reception/extract.py. No database: the catalogue and the guide index are small fakes.

psycopg, httpx, fastapi and friends are stood in for only when they are not installed, so that the real parsers can be imported.
"""
import importlib.util
import sys
import time
import types
import unittest
from datetime import date
from unittest import mock


class Stub(types.ModuleType):
    """Any attribute is a do-nothing class, enough to run the importing modules' top level."""
    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        value = mock.MagicMock(name=name) if name.islower() else type(name, (Exception,), {
            "__init__": lambda *a, **k: None})
        setattr(self, name, value)
        return value


def stubs():
    """Stand-ins for missing third-party packages, for use inside patch.dict(sys.modules)."""
    return {name: Stub(name) for name in ("psycopg", "psycopg.rows", "psycopg.types", "psycopg.types.json",
                                          "httpx", "fastapi", "fastapi.responses", "pydantic", "livekit",
                                          "livekit.api") if importlib.util.find_spec(name.split(".")[0]) is None}


with mock.patch.dict(sys.modules, stubs()):
    from reception import extract
from reception import memory_manager

TODAY = date(2026, 12, 22)  # a Tuesday
ROWS = [("h-rao", "General Medicine", "Dr Anil Rao", "general", "डॉ अनिल राव"),
        ("h-shah", "Ophthalmology", "Dr Neha Shah", "eye", "डॉ नेहा शाह"),
        ("h-sen", "Dermatology", "Dr Ravi Sen", "skin", "डॉ रवि सेन"),
        ("h-bose", "Paediatrics", "Dr Mita Bose", "child", "डॉ मीता बोस")]


class Catalogue:
    def execute(self, sql, params=()):
        assert "FROM clinics" in sql, sql
        return types.SimpleNamespace(fetchall=lambda: ROWS)


def who(relation):
    return {"kind": "subject", "relation": relation}


def ref(word):
    return {"kind": "reference", "word": word}


def start(goal="book"):
    return {"kind": "start", "goal": goal}


def prefer(key, value):
    return {"kind": "prefer", "key": key, "value": value}


def forget(key):
    return {"kind": "forget", "key": key}


def after(clock):
    return prefer("after_local", clock)


INFO = {"kind": "detour", "goal": "information"}
RESUME, WITHDRAW, UNSETTLE = {"kind": "resume"}, {"kind": "withdraw"}, {"kind": "unsettle"}
MOTHER, FATHER = who("mother"), who("father")
EYE, SKIN, GENERAL = (prefer("department", d) for d in ("ophthalmology", "dermatology", "general medicine"))
MON, TUE, THU = prefer("day", "2026-12-28"), prefer("day", "2026-12-22"), prefer("day", "2026-12-24")
TOMORROW = prefer("day", "2026-12-23")
MORNING, EVENING = prefer("period", "morning"), prefer("period", "afternoon")
FIVE = prefer("after_local", "17:00")
FRI, SAT = prefer("day", "2026-12-25"), prefer("day", "2026-12-26")
SHAH, RAO = prefer("doctor", "h-shah"), prefer("doctor", "h-rao")

CASES = [
    # subjects
    ("my mother needs an eye appointment after five", [MOTHER, start(), EYE, FIVE]),
    ("for my father", [FATHER]),
    ("meri maa ke liye appointment chahiye", [MOTHER, start()]),
    ("mummy ko dikhana hai", [MOTHER, start()]),
    ("मेरी माँ को दिखाना है", [MOTHER, start()]),
    ("पापा के लिए", [FATHER]),
    ("I need an appointment for my wife", [who("wife"), start()]),
    ("पति के लिए अपॉइंटमेंट चाहिए", [who("husband"), start()]),
    ("beti ke liye skin doctor", [who("daughter"), SKIN]),
    ("appointment for my uncle", [who("relative"), start()]),
    ("it's for me", [who("self")]),
    ("book it for myself", [who("self"), start()]),
    ("मेरे लिए अपॉइंटमेंट बुक करें", [start()]),
    ("not for my mother, for my father", [FATHER]),
    ("माँ के लिए नहीं, पापा के लिए", [FATHER]),
    ("child specialist for my son", [who("son"), prefer("department", "paediatrics")]),
    ("yes sister, book an appointment", [start()]),
    # references
    ("book an appointment for her", [ref("her"), start()]),
    ("he needs a skin appointment", [ref("he"), start(), SKIN]),
    ("cancel their appointment for them", [ref("they"), start("cancel")]),
    ("uske liye kal appointment chahiye", [ref("woh"), start(), TOMORROW]),
    ("उनके लिए गुरुवार", [ref("woh"), THU]),
    ("woh wala appointment cancel karo", [start("cancel")]),
    # goals
    ("I want to book an appointment", [start()]),
    ("reschedule my appointment", [start("move")]),
    ("meri appointment badalni hai", [start("move")]),
    ("cancel my appointment", [start("cancel")]),
    ("अपॉइंटमेंट रद्द करनी है", [start("cancel")]),
    ("appointment cancel karni hai", [start("cancel")]),
    ("when is my appointment", [start("check")]),
    ("मेरी अपॉइंटमेंट कब है", [start("check")]),
    ("I want to register as a new patient", [start("register")]),
    ("नया रजिस्ट्रेशन करवाना है", [start("register")]),
    ("don't cancel my appointment", [UNSETTLE]),
    # detours, resume, withdraw
    ("where can I park", [INFO]),
    ("parking kahan hai", [INFO]),
    ("पार्किंग कहाँ है", [INFO]),
    ("where is the eye clinic", [INFO]),
    ("what is the cancellation policy", [INFO]),
    ("can my mother come with me", [INFO]),
    ("my mother is visiting, where can she park", [INFO]),
    ("let's get back to the booking", [RESUME]),
    ("wapas appointment pe chalo", [RESUME]),
    ("बुकिंग जारी रखें", [RESUME]),
    ("never mind", [WITHDRAW]),
    ("I don't want to book", [WITHDRAW]),
    ("अपॉइंटमेंट नहीं चाहिए", [WITHDRAW]),
    ("rehne do", [WITHDRAW]),
    # preferences
    ("the eye clinic please", [EYE]),
    ("आँख के डॉक्टर", [EYE]),
    ("general medicine", [GENERAL]),
    ("Dr Shah", [EYE, prefer("doctor", "h-shah")]),
    ("डॉ अनिल राव", [GENERAL, prefer("doctor", "h-rao")]),
    ("not Dr Shah", [forget("doctor"), prefer("not_doctor", ["h-shah"])]),
    ("another doctor please", [forget("doctor")]),
    ("tomorrow morning", [TOMORROW, MORNING]),
    ("कल सुबह", [TOMORROW, MORNING]),
    ("kal shaam", [TOMORROW, EVENING]),
    ("day after tomorrow", [THU]),
    ("any time is fine", [prefer("period", "any")]),
    ("after 5 pm", [FIVE]),
    ("after 5:30", [prefer("after_local", "17:30")]),
    ("paanch baje ke baad", [FIVE]),
    ("पाँच बजे के बाद", [FIVE]),
    ("शाम पाँच बजे के बाद", [EVENING, FIVE]),
    ("subah 10 baje ke baad", [MORNING, prefer("after_local", "10:00")]),
    ("after five days", [UNSETTLE]),
    ("after Monday", [UNSETTLE]),
    # corrections
    ("not Monday, Tuesday", [TUE]),
    ("Monday nahi Tuesday", [TUE]),
    ("सोमवार नहीं मंगलवार", [TUE]),
    ("Monday, I meant Thursday", [THU]),
    ("I meant Thursday", [THU]),
    ("Thursday instead of Monday", [THU]),
    ("change it from Monday to Thursday", [THU]),
    ("Monday ki jagah Thursday", [THU]),
    ("not the eye clinic, skin", [SKIN]),
    ("subah nahi, shaam ko", [EVENING]),
    ("not after five, after six", [prefer("after_local", "18:00")]),
    ("not Monday", [forget("day")]),
    ("Monday won't work", [forget("day")]),
    ("मंगलवार को नहीं", [forget("day")]),
    ("not Monday morning", [forget("day")]),
    ("not Monday, morning is fine", [forget("day"), MORNING]),
    ("सोमवार नहीं, सुबह ठीक है", [forget("day"), MORNING]),
    ("Monday nahi, subah theek hai", [forget("day"), MORNING]),
    ("not in the morning", [forget("period")]),
    # cancelling
    ("I want to cancel", [start("cancel")]),
    ("cancel karna hai", [start("cancel")]),
    ("रद्द करना है", [start("cancel")]),
    ("I don't want to cancel", [UNSETTLE]),
    ("cancel nahi karna hai", [UNSETTLE]),
    ("cancel it", [UNSETTLE]),
    ("cancel", [UNSETTLE]),
    # unsupported: never read as something else
    ("before five", [UNSETTLE]),
    ("before 5 pm", [UNSETTLE]),
    ("five se pehle", [UNSETTLE]),
    ("पाँच बजे से पहले", [UNSETTLE]),
    ("before noon", [UNSETTLE]),
    ("shaam se pehle", [UNSETTLE]),
    ("24 December", [prefer("day", "2026-12-24")]),
    ("December 24", [prefer("day", "2026-12-24")]),
    ("after 5 December", [UNSETTLE]),
    ("December 5 ke baad", [UNSETTLE]),
    ("5 तारीख के बाद", [UNSETTLE]),
    ("Monday 4th January", [prefer("day", "2027-01-04")]),
    ("Tuesday 4th January", [UNSETTLE]),
    ("I don't want to book on Monday", [forget("day")]),
    # conflicting, unclear, unrelated, symptoms, visits
    ("Monday or Tuesday", [UNSETTLE]),
    ("Monday Thursday", [UNSETTLE]),
    ("eye or skin", [UNSETTLE]),
    ("for my mother and my father", [UNSETTLE]),
    ("my mother has fever", []),
    ("meri maa ko bukhar hai", []),
    ("माँ की आँखों में दर्द है", []),
    ("my eyes are burning", []),
    ("my mother is visiting us next week", [UNSETTLE]),
    ("thank you", []),
    ("can you repeat that for me", []),
    ("मुझे पता नहीं", []),
    ("which doctors are there", [INFO]),
    ("my father's appointment has to be moved", [FATHER, start("move")]),
    ("half past five ke baad", [prefer("after_local", "17:30")]),
    ("good morning", []),
    ("she said it was nice", []),
    ("what is your name", []),
    ("हाँ", []),
    ("", []),
]

# Phrases from the independent review and new ones, by what they must give.
PHRASES = [
    ([UNSETTLE], """
        no | no no | no, not that | no thanks | Monday is a holiday right? | is the hospital open on Sunday |
        does Dr Rao come on Monday | is Dr Shah on leave tomorrow | my last visit was on Monday |
        I saw Dr Rao last Monday | I had an appointment yesterday | I already have an appointment |
        I missed my appointment | I came yesterday morning | last Tuesday I was there | Dr Shah was rude to me |
        Dr Rao told me to come on Friday | my husband will drive me on Monday |
        Dad's appointment is tomorrow, can I come along | how much does booking cost | did you book it |
        have you booked my appointment | don't book it | please don't book anything | do not book yet |
        wait, don't book that | I didn't ask you to cancel | I never wanted to cancel my appointment |
        who cancelled my appointment | why was my appointment cancelled | the doctor cancelled my appointment |
        can I cancel later if needed |
        what happens if I cancel my appointment | is it possible to change the appointment later |
        I want to change my phone number for the appointment | I forgot my appointment | my eyes hurt since Monday |
        I have had fever since Monday | since tomorrow is a holiday | Thursday no Friday | Monday no Tuesday |
        tomorrow no today | I will call you back tomorrow | call me tomorrow morning |
        I'll think about it and call on Monday | I'll be at work until five | I finish work after five |
        my office closes after six | shop opens after nine | after 2 weeks | not before five | no earlier than five |
        is it Dr Shah or Dr Rao | I have a general question about tomorrow | I have a skin allergy |
        my son has a skin problem | thanks, see you tomorrow | next week | Saturday or later | Monday onwards |
        by Friday | latest by Friday | until Friday | within two days | the day before tomorrow | the day after |
        a day after Monday | two days after tomorrow | leave it to me | leave it as Monday |
        never mind the doctor, any will do | sorry, not my mother | it's not for my mother | it's not for me |
        not for him | will she be there tomorrow | my father and mother both need appointments |
        my mother's eye doctor is Dr Shah | the nursing sister told me to book |
        I need a ride back to my appointment | cancel the 5pm one | don't cancel, just move it |
        I don't want to move my appointment | cancel my mother's appointment and book one for me |
        book for me and my mother | nahi | nahi nahi | nahi chahiye | kal main aaya tha | kal aaya tha |
        main kal aaya tha doctor se milne | kal se bukhar hai | kal se dard hai aankh mein | parso se takleef hai |
        kal raat se neend nahi aayi | subah se pet kharab hai | Monday ko chhutti hai kya |
        Dr Shah kal baithenge kya | Dr Rao kab aate hain | appointment mat karo | appointment book mat karo |
        book mat karo | abhi book mat karna | appointment cancel mat karo | appointment cancel nahi karni |
        appointment cancel nahi karwani hai, badalni hai | appointment kyun cancel hui | meri appointment nahi hai |
        mujhe appointment nahi mili | appointment nahi mil rahi | beta appointment kaise milega |
        arre bhaiya kal subah | pati patni dono ke liye | paanch baje tak | do din ke baad | do din baad |
        raat barah baje ke baad | नहीं | नहीं नहीं | कल मैं आया था | कल से बुखार है | कल से आँख में तकलीफ है |
        परसों से परेशानी है | सुबह से सिर भारी है | सोमवार या मंगलवार | अपॉइंटमेंट मत करो | बुक मत करो |
        अभी बुक मत कीजिए | अपॉइंटमेंट कैंसल मत करो | अपॉइंटमेंट रद्द नहीं करनी है | अपॉइंटमेंट रद्द क्यों हुई |
        अपॉइंटमेंट नहीं मिली | दो दिन के बाद | दो दिन बाद | कल शाम के बाद | मेरे बेटे ने अपॉइंटमेंट बुक की थी |
        पापा ने कहा कल आना | आज छुट्टी है क्या | दादा जी नहीं आएंगे |
        some time before eleven | gyarah baje se pehle | सुबह दस बजे से पहले चाहिए | exactly at five |
        Wednesday or Thursday, whichever | my father is a doctor here | please do not book anything yet |
        no don't make an appointment | abhi appointment mat banao | अभी अपॉइंटमेंट मत बनाओ |
        I never asked to reschedule my appointment | appointment badalni nahi hai | अपॉइंटमेंट नहीं बदलनी है |
        मेरी बुकिंग कैंसल क्यों हो गई | you already booked it yesterday | will Dr Rao be on holiday on Thursday |
        Dr Shah guruvar ko chhutti par hain kya | I met Dr Shah on Thursday | Thursday ko main Dr Rao se mila tha |
        मैं गुरुवार को डॉक्टर राव से मिला था | my previous appointment was in the morning |
        if I reschedule my appointment do I pay again | raat ke barah baje ke baad |
        the doctor said I should come back on Thursday | Thursday is my birthday | we are travelling on Thursday |
        Thursday I am travelling | Thursday ko main bahar hoon | गुरुवार को मैं बाहर हूँ |
        I'm not sure about Thursday | is it possible to come at three | teen baje aa sakte hain | तीन बजे आ सकते हैं |
        tell my son to pick me up on Thursday | my appointment is on Thursday | meri appointment Thursday ko hai |
        मेरी अपॉइंटमेंट गुरुवार को है | do I need an appointment | do I have an appointment tomorrow |
        kya appointment lena zaroori hai |
        stop, I changed my mind about Thursday | my mother and I both need appointments"""),
    ([{"kind": "detour", "goal": "information"}], """
        if I cancel my appointment will I get a refund | can I walk in without an appointment | the general ward |
        register complaint | I want to register a complaint"""),  # the guide answers these
    ([], """
        my mother told me to call | my son is a doctor | I'm calling from my mother's phone | my sister works there |
        my father passed away | my mother's phone number is different | she is my daughter | I am her son |
        I am the patient's son | I read a book | the book is on the table | can I bring a book | pain in the morning |
        it hurts after five minutes | either is fine | after one more question | after ten minutes |
        general question | in general I am free | skin is itchy | keep an eye on it | I see |
        good night | have a good evening | who is she | is she available | her name is Asha |
        is registration free | I am already registered | back to my mother |
        go back | yes | yes confirm | check | mere bhai ne bola tha | nana karte | uska number yeh hai |
        wo to theek hai | usko mat batana | kitne baje dikhana hai | doctor ko dikhana zaroori hai kya |
        do ghante ke baad | ek ke baad ek | ek ghante ke baad | khana khane ke baad | वो ठीक है | उसे मत बताना |
        एक घंटे के बाद | नाना प्रकार की समस्या | पति अस्पताल में काम करते हैं | meri behen doctor hai |
        मेरी बहन डॉक्टर है | my mum told me about this hospital | I was reading a book in the waiting room |
        in general how long does it take | keep an eye on the queue for me | a general enquiry please |
        let me think about it | hold on a second"""),
    ([forget("day")], """
        I don't want an appointment on Monday | I can't do tomorrow | tomorrow is not possible for me |
        I am free any day except Monday | any day but Monday | every day except Tuesday afternoon |
        forget about Monday | kal nahi | kal nahi aa sakta | somvaar chhodkar koi bhi din | Monday ke alawa |
        Monday chhod ke koi bhi din | na na kal nahi | कल नहीं | कल नहीं आ सकता | सोमवार को छोड़कर |
        सोमवार के अलावा कोई भी दिन | anything except Thursday | Thursday chhodkar kabhi bhi |
        गुरुवार छोड़कर कोई भी दिन | I can't make it Thursday | neither Wednesday nor Thursday |
        not Wednesday or Thursday | Thursday doesn't suit me | guruvar ko nahi ho payega | गुरुवार को नहीं हो पाएगा"""),
    ([who("relative"), start()], """
        my mother-in-law needs an appointment | my son in law wants to see a doctor |
        my father's sister needs an appointment | my wife's mother needs an appointment |
        my brother's wife needs an appointment | my daughter's teacher needs an appointment |
        my friend needs an appointment | appointment for my neighbour | appointment for my friend's son |
        meri saas ko dikhana hai | mere sasur ke liye appointment | meri bhabhi ko dikhana hai |
        mere bete ki biwi ko dikhana hai | meri beti ke bete ko dikhana hai | मेरी सास को दिखाना है |
        मेरे भाई की पत्नी को दिखाना है | my father-in-law needs an appointment |
        mere sasur ke liye appointment chahiye | मेरी सास के लिए अपॉइंटमेंट चाहिए |
        my sister's husband needs an appointment | behen ke pati ko dikhana hai"""),
    ([THU], """
        my wife said Thursday is fine | not tomorrow but Thursday | Thursday, not Monday | Friday no wait Thursday |
        kal nahi parso | no not Wednesday, make it Thursday, my knee hurts | kal nahi, guruvar, mujhe khansi hai |
        बुधवार नहीं, गुरुवार, मुझे खांसी है | Thursday suits me | गुरुवार मेरे लिए ठीक है |
        guruvar mere liye theek hai | Thursday mere liye theek hai | beta Thursday kar do | बेटा गुरुवार कर दो |
        please change the day to Thursday | Thursday would be great | मेरी अपॉइंटमेंट गुरुवार को कर दीजिए |
        maybe Thursday"""),
    ([forget("doctor"), prefer("not_doctor", ["h-shah"])], """
        I don't want Dr Shah | I don't like Dr Shah | anyone but Dr Shah | other than Dr Shah |
        Dr Shah ko nahi dikhana | Dr Shah ke alawa koi bhi | डॉक्टर शाह को नहीं | डॉक्टर शाह के अलावा कोई भी |
        Dr Shah ke alawa koi aur"""),
    ([start()], """
        my brother is a doctor, book me an appointment | can I book online | yes book it |
        bhai sahab appointment chahiye | bhai appointment book kar do | sister appointment chahiye |
        भैया अपॉइंटमेंट चाहिए | दीदी अपॉइंटमेंट चाहिए"""),
    ([start("check")], """
        was my appointment cancelled | confirm my appointment | appointment cancel ho gayi kya |
        kya meri appointment cancel ho gayi | क्या मेरी अपॉइंटमेंट रद्द हो गई | has my booking been cancelled |
        kya meri booking cancel ho gayi hai"""),
    ([forget("period")], """
        not any time | any time except morning | no morning slots please | don't give me morning |
        nothing in the morning | please avoid mornings | anything but the morning"""),
    ([WITHDRAW], """
        forget it | I don't want to register | don't register me | stop | mujhe appointment nahi chahiye |
        अपॉइंटमेंट बुक नहीं करना | मुझे अपॉइंटमेंट नहीं लेना"""),
    ([who("relative")], """
        my step father needs a doctor | chacha ke liye | for my cousin | mere dost ke liye | मेरे दोस्त के लिए |
        it's for my nephew"""),
    ([GENERAL, RAO], """
        not Dr Shah, Dr Rao | Dr Rao not Dr Shah | Dr Shah nahi, Dr Rao | डॉक्टर शाह नहीं डॉक्टर राव |
        I would rather see Dr Rao"""),
    ([start(), TOMORROW], """
        never mind, book tomorrow | ok book it for tomorrow | didi kal ka appointment dena |
        woh kal ka appointment book karo"""),
    ([start("cancel")], """
        I would like to cancel my appointment please | please cancel the appointment |
        मेरी अपॉइंटमेंट कैंसल कर दीजिए | meri appointment cancel kar dijiye"""),
    ([MOTHER], "I'm calling for my mother | mere liye nahi, maa ke liye | मेरे लिए नहीं माँ के लिए"),
    ([EVENING], """
        morning is not good, afternoon | afternoon would be better than morning | could we make it the afternoon"""),
    ([TUE], "Tuesday is better than Monday | I prefer Tuesday over Monday | this Tuesday"),
    ([MORNING, after("07:00")], "after seven in the morning | subah saat baje ke baad | सुबह सात बजे के बाद"),
    ([start("move")], """
        don't cancel my appointment, reschedule it | instead of cancelling, reschedule |
        not cancel, reschedule my appointment"""),
    ([THU, INFO], """
        guruvar ko theek rahega aur parking kahan hai | Thursday theek hai aur parking kahan hai |
        गुरुवार कर दो और पार्किंग कहाँ है"""),
    ([who("grandmother"), start()], "my grandmother wants to see a doctor | dadi ko dikhana hai | दादी को दिखाना है"),
    ([EYE, SHAH], "not Dr Rao, Dr Shah please | Dr Rao nahi, Dr Shah | डॉक्टर राव नहीं, डॉक्टर शाह"),
    ([EYE, SHAH], """
        no, I said Dr Shah, not Dr Rao | no I said Dr Shah not Dr Rao | I said Dr Shah | I told you Dr Shah |
        I asked for Dr Shah, not Dr Rao | we asked you for Dr Shah | I had said Dr Shah please | no, I said with Dr Shah |
        maine Dr Shah kaha tha, Dr Rao nahi | maine Dr Shah bola | nahi, maine Dr Shah bola tha |
        मैंने डॉक्टर शाह कहा था, डॉक्टर राव नहीं | मैंने डॉक्टर शाह बोला था"""),
    ([THU], "I said Thursday, not Monday | no, I said Thursday | maine guruvar kaha tha"),
    ([FRI], "no I said Friday"),
    ([GENERAL, RAO], "no, I said Dr Rao"),
    ([forget("doctor"), prefer("not_doctor", ["h-rao"])], "I said not Dr Rao"),
    ([forget("doctor"), prefer("not_doctor", ["h-rao", "h-shah"])], "not Dr Rao or Dr Shah"),
    ([GENERAL, RAO], """
        no doctor except Dr Rao | I don't want anyone but Dr Rao | nobody but Dr Rao | no one except Dr Rao |
        no other doctor than Dr Rao | I won't see anyone but Dr Rao | I can't see anyone but Dr Rao |
        Dr Rao ke alawa koi nahi | Dr Rao ke alawa kisi ko nahi dikhana | Dr Rao ke siva koi aur nahi chahiye |
        डॉक्टर राव के अलावा कोई नहीं | डॉक्टर राव के अलावा किसी को नहीं दिखाना | डॉक्टर राव के सिवा कोई और डॉक्टर नहीं चाहिए"""),
    ([start(), GENERAL, RAO], """
        I don't want to see anyone except Dr Rao | I don't want to see any doctor other than Dr Rao"""),
    ([forget("doctor")], "कोई और डॉक्टर | koi aur doctor chahiye"),
    ([forget("doctor")], "कोई और डॉक्टर दीजिए"),
    ([start(), forget("doctor")], "kisi aur doctor ko dikhana hai | किसी और डॉक्टर को दिखाना है"),
    ([forget("doctor"), prefer("not_doctor", ["h-rao"])], """
        No, anyone but Dr Rao | no, anyone except Dr Rao | no no, any doctor other than Dr Rao"""),
    ([UNSETTLE], """
        maine kal kaha tha | मैंने कल कहा था | maine kal bola tha | maine subah bola tha"""),
    ([UNSETTLE], """
        he said Dr Shah | the nurse said Dr Shah | I told Dr Shah | I said yes to Dr Shah | they told me Dr Shah |
        I said Dr Shah was rude"""),
    ([after("17:45")], "after quarter to six | paune chhe baje ke baad | पौने छह बजे के बाद"),
    ([MORNING], "evening is not possible, morning please | shaam theek nahi, subah | शाम ठीक नहीं है, सुबह चाहिए"),
    ([ref("him"), start()], """
        I am his wife, I need an appointment for him | I'm his son, I want an appointment for him"""),
    ([start(), UNSETTLE], """
        I take medicine in the morning, can I still book"""),
    ([TOMORROW], "not today, tomorrow | haan beta kal theek hai"),
    ([after("14:00")], "after two | do baje ke baad"),
    ([after("19:00")], "after 7 | saat baje ke baad"),
    ([after("20:00")], "after eight at night | raat aath baje ke baad"),
    ([FATHER], "this is not for me, it's for my father | actually my dad needs it, not my mum"),
    ([who("self"), start()], "maa ko nahi mujhe dikhana hai | माँ को नहीं मुझे दिखाना है"),
    ([who("self")], "maa ke liye nahi mere liye | this is for myself, not for my wife"),
    ([start(), EYE], "suniye bhaiya mujhe eye doctor ko dikhana hai | बेटा मुझे आँख के डॉक्टर को दिखाना है"),
    ([forget("after_local")], "paanch baje ke baad nahi | पाँच बजे के बाद नहीं"),
    ([EVENING, after("12:00")], "dopahar barah baje ke baad | दोपहर बारह बजे के बाद"),
    ([after("17:15")], "sawa paanch baje ke baad | सवा पाँच बजे के बाद"),
    ([prefer("day", "2027-01-02")], "Thursday nahi, 2 January | गुरुवार नहीं, 2 जनवरी"),
    ([prefer("day", "2027-01-03")], "can we do 3 January instead | Sunday the third of January"),
    ([prefer("day", "2026-12-25")], "Friday the 25th | Friday 25 December"),
    ([THU, MORNING], "okay brother, Thursday morning then | do you have anything on Thursday morning"),
    ([after("16:15")], "after quarter past four | sawa char baje ke baad"),
    ([TOMORROW, EVENING], "कल दोपहर में कुछ मिलेगा | kal dopahar mein milega"),
    ([who("daughter")], "not my son, my daughter | बेटे के लिए नहीं बेटी के लिए"),
    ([EYE, SHAH, TOMORROW], "is Dr Shah available tomorrow"),
    ([forget("period"), FIVE], "not in the morning, after five"),
    ([after("13:00")], "after one"),
    ([after("11:00")], "after eleven am"),
    ([after("12:00")], "after 12"),
    ([after("12:30")], "after twelve thirty"),
    ([after("08:00")], "after 8"),
    ([TOMORROW, after("19:00")], "tomorrow after 7"),
    ([MON, UNSETTLE], "Monday next week"),
    ([prefer("day", "2026-12-29")], "next Tuesday"),
    ([prefer("day", "2026-12-29"), MORNING], "next Tuesday morning"),
    ([ref("she"), TOMORROW], "she will come tomorrow"),
    ([FATHER, TOMORROW], "he can come tomorrow, my father"),
    ([who("relative"), start(), EYE], "my grandson needs an eye appointment"),
    ([RESUME], "continue"),
    ([start(), TUE, UNSETTLE], "cancel Monday, book Tuesday"),
    ([start("move"), prefer("day", "2026-12-25")], "I don't want to cancel, I want to move my appointment to Friday"),
    ([start("cancel"), TOMORROW], "I can't come, cancel tomorrow's appointment"),
    ([who("grandfather")], "dada ji ke liye"),
    ([after("16:45")], "paune paanch baje ke baad"),
    ([forget("period"), after("13:00")], "ek baje ke baad subah nahi"),
    ([TOMORROW, MORNING], "भाई साहब कल सुबह का समय दीजिए"),
    ([ref("woh"), TOMORROW], "वह कल आएंगी"),
    ([TUE, INFO], "Tuesday please, and is there a canteen"),
    ([INFO], "my husband says the parking is full"),
    ([who("son")], "it is my son's appointment"),
    ([MORNING, after("09:00")], "after nine in the morning"),
    ([after("21:00")], "after nine at night"),
    ([after("16:30")], "साढ़े चार बजे के बाद"),
    ([MORNING, after("10:00")], "not in the afternoon, after ten in the morning"),
    ([GENERAL], "general physician please"),
    ([EYE, TOMORROW], "आँखों वाले डॉक्टर कल"),
    ([GENERAL, RAO, THU], "Dr Rao ke paas Thursday ko"),
    ([start("move"), THU, MORNING], "can you move my appointment to Thursday morning"),
    ([start(), EYE, SHAH, TOMORROW, after("16:00")], "book me with Dr Shah tomorrow after four"),
    ([SKIN], "skin specialist chahiye"),
    ([start(), SKIN], "मुझे त्वचा के डॉक्टर को दिखाना है"),
    ([SKIN, THU], "I need to see someone about my skin on Thursday"),
    ([who("husband")], "mere pati ke liye, mere liye nahi"),
    # Third review: wrong person, opposite value, not understood.
    ([UNSETTLE], "I'm pregnant, need an appointment for my son's birthday"),
    ([who("relative"), start(), EYE], "my child has an eye infection book an appointment"),
    ([UNSETTLE], """
        Friday would be a problem | I'm busy on Friday | I have work on Friday | Friday I have an exam |
        Friday is full for me | tomorrow is my daughter's wedding | nobody is free on Friday |
        I am out of station Friday | is Dr Rao any good | Dr Rao's assistant | Dr Rao is my neighbour |
        I'd prefer a lady doctor | Dr Shah again please | the same doctor as last time |
        I never said Friday | who said Friday | yes, only if it's Dr Rao |
        my son needs his eyes checked | my mother and I will come tomorrow |
        my mother wants me to see the eye doctor | my wife wants my son to see a skin doctor |
        my father wants an appointment for my mother | my mother needs me to book an appointment |
        my mother asked for an appointment for my father | my son needs me home by five |
        my husband needs the car on Friday | my sister needs to know if you are open Friday |
        my boss wants me back on Friday | no later than six | after half five | sometime Friday |
        Christmas day | New Year's Eve | first thing in the morning | tomorrow night |
        can you cancel | I may have to cancel | I might cancel tomorrow | don't move it | don't change anything |
        keep the appointment | keep tomorrow | eye and skin both | my skin doctor is on leave tomorrow |
        kal ke badle Friday kar do | Friday ko main busy hoon | Friday ko kaam hai | Friday hi rakhna |
        kal mushkil hai | kal ya parson | shaam ko hi aa sakti hoon | papa ko nahi dikhana |
        papa bol rahe hain Friday | papa ne bulaya hai kal | mummy ki aankh dikhani hai | mummy kal aayengi |
        meri beti Dr Rao hai | paanch baje se pehle | appointment rehne dijiye | appointment abhi nahi, baad mein |
        haan book karo lekin Dr Rao ke saath | haan nahi | शुक्रवार को काम है | शुक्रवार को मैं व्यस्त हूँ |
        कल मुश्किल है | पापा को नहीं दिखाना | पापा के लिए नहीं | मम्मी कल आएंगी | मम्मी की आँख दिखानी है |
        शाम के बाद | अपॉइंटमेंट अभी नहीं | कैंसल नहीं करना, बदलना है | कैंसल मत करना | वही डॉक्टर ठीक है |
        कोई दूसरा दिन | my uncle needs me to call him tomorrow | meri behen ko gaadi chahiye Monday ko |
        मेरी बहन को सोमवार को गाड़ी चाहिए | papa ko chhutti chahiye | my mum wants me to book for Thursday |
        my wife wants us to come on Thursday | my husband and I are coming on Monday | I have a meeting on Thursday |
        Thursday ko office hai | I am busy Thursday morning | both eye and skin | aankh aur skin dono |
        I might need to cancel my appointment | shayad cancel karna pade | शायद अपॉइंटमेंट रद्द करनी पड़े |
        maybe I should reschedule my appointment | Diwali ke din | होली के दिन | on Boxing Day |
        the day after Christmas | some other day please | koi aur din | after half six | Thursday night |
        guruvar raat ko | गुरुवार रात को | I want a female doctor | koi lady doctor hai kya | महिला डॉक्टर चाहिए |
        Thursday at the earliest | my father requires a CT scan on Friday | my husband needs to be at work by nine |
        mere pati ko Friday ko kaam hai | मेरे पति को शुक्रवार को काम है | me and my husband want to come Saturday |
        main aur meri maa dono aayenge | shanivaar ko shaadi hai | शनिवार को शादी है |
        I have an exam Saturday morning | Saturday is booked up for me | Dr Rao and Dr Shah both |
        I am thinking of cancelling | we might have to move the appointment | ho sakta hai cancel karna pade |
        Eid ke baad | after the holidays | sometime after New Year | क्रिसमस के बाद | tonight | aaj raat |
        around lunchtime | a senior doctor please | bachchon ka doctor chahiye | can my wife come instead of me |
        I won't be able to come on Saturday"""),
    ([forget("day")], """
        I'd rather not come on Friday | Friday doesn't suit me | Friday is too late | tomorrow is too early |
        Friday? no | Friday... hmm, no | hmm Friday no | yes but not tomorrow | my mother can't come tomorrow |
        tomorrow early morning not possible | Friday ko nahi aa paunga | Friday nahi chalega | Friday mat rakhna |
        Friday theek nahi rahega | haan par kal nahi | शुक्रवार ठीक नहीं है | शुक्रवार नहीं चलेगा |
        हाँ लेकिन कल नहीं | Thursday? no | Thursday... no no | Thursday? nahi | गुरुवार? नहीं | Thursday is too soon |
        Thursday bahut late hai | गुरुवार बहुत देर है | Saturday? no way | Saturday, umm, no thanks | kal? nahi nahi |
        Saturday is way too far | Saturday won't be possible"""),
    ([forget("doctor")], "leave the date, change the doctor | change the doctor, keep the date"),
    ([forget("doctor"), prefer("not_doctor", ["h-shah"])], """
        not Dr Shah's clinic | my mother cannot see Dr Shah | Dr Shah se nahi milna hai | डॉक्टर शाह से नहीं मिलना है"""),
    ([forget("doctor"), prefer("not_doctor", ["h-rao"])], """
        Dr Rao se nahi milna | Dr Rao nahi chahiye | डॉक्टर राव नहीं चाहिए | डॉक्टर राव को नहीं दिखाना |
        I do not wish to see Dr Rao | Dr Rao? no | Dr Rao ke paas nahi jana | डॉक्टर राव के पास नहीं जाना |
        please don't give me Dr Rao"""),
    ([FRI], """
        Friday or not at all | is Friday possible | can we do Friday | could it be Friday instead of tomorrow |
        how about Friday | yes but Friday | do you have Friday | kal ki jagah Friday | Friday chalega |
        nahi nahi Friday | शुक्रवार ठीक रहेगा | कल की जगह शुक्रवार कर दीजिए | Saturday, no, Friday"""),
    ([FATHER], """
        it's my father who needs it | my father needs it, not me | actually it's my father |
        the patient is my father | the patient is my father, not my mother | my father is the patient |
        main papa ke liye bol raha hoon | मरीज मेरे पिता हैं"""),
    ([FATHER, start()], """
        yes book it for my father | book it for my father instead | mujhe nahi papa ko dikhana hai |
        bhaiya mere papa ko dikhana hai | मुझे नहीं पापा को दिखाना है | मेरे पापा को खांसी है, अपॉइंटमेंट बुक कर दो |
        my father has knee pain and I want an appointment"""),
    ([SAT], """
        Friday, no no, Saturday | शुक्रवार को नहीं, शनिवार को | yes Saturday is good | no, Saturday |
        any doctor is fine on Saturday | Saturday ko koi bhi doctor chalega"""),
    ([who("self")], """
        I'm the patient | I am the patient, not my mother | patient is me | मरीज मैं हूँ | I am the patient |
        mareez main hoon"""),
    ([], """
        my brother needs a job | keep it as it is | my husband wants a second opinion | my cousin needs money |
        my son wants to become a doctor | my son is not the patient"""),
    ([forget("after_local")], """
        anything after six won't do | after six is too late | not after six | chhe ke baad nahi aa sakta |
        छह बजे के बाद नहीं आ सकता | after five is too late for me"""),
    ([GENERAL, RAO], """
        what about Dr Rao | no I want Dr Rao | change doctor to Rao | Dr Rao chahiye | डॉक्टर राव चाहिए, शाह नहीं"""),
    ([SKIN], """
        change to skin | switch to skin department | not eye, skin | it is not an eye problem, it's skin"""),
    ([start(), SKIN], "I need a skin doctor not an eye doctor"),
    ([after("18:00")], """
        yes but after six | do you have anything after six | after six is fine | change it to after six"""),
    ([EVENING], "ok but in the afternoon | haan lekin shaam ko | हाँ पर शाम को | late evening"),
    ([INFO], """
        any time after lunch | mummy ke saath aaunga kal | my father wants a wheelchair |
        my wife wants to know the visiting hours"""),
    ([TOMORROW], "aaj nahi kal | kal hi chahiye, parson nahi | आज नहीं कल | कल ही चाहिए"),
    ([forget("period")], "shaam ko nahi aa sakti | subah mat dena | सुबह मत दीजिए | morning is too early for me"),
    ([who("wife")], "it is for my wife, she is pregnant | my wife is the patient | मरीज मेरी पत्नी हैं"),
    ([FIVE], "after five, not six | paanch baje ke baad hi"),
    ([FRI, UNSETTLE], "Friday, 10 am | Friday at ten"),
    ([start("cancel"), FRI], "cancel this booking, I want Friday | I need to cancel Friday's appointment"),
    ([THU], "kal nahi to parson | Thursday is fine, thank you"),
    ([MOTHER], "beta mummy ke liye chahiye | mareez meri maa hain"),
    ([after("17:30")], "saadhe paanch ke baad | साढ़े पाँच बजे के बाद"),
    ([after("14:30")], "dhai baje ke baad | after half past two"),
    ([who("daughter"), start()], """
        मेरी बेटी को दिखाना है, बेटे को नहीं | meri beti ko bukhar hai, appointment chahiye"""),
    ([who("son")], "the patient is my son | मरीज मेरा बेटा है"),
    ([who("sister")], "it's my sister who needs the appointment | the appointment is for my sister"),
    ([SAT, MORNING], "शनिवार सुबह ठीक है | not Friday, Saturday morning"),
    ([forget("day"), UNSETTLE], "make it any day this week but not Friday"),
    ([start(), forget("doctor")], "okay book it but change the doctor"),
    ([who("daughter"), start(), TOMORROW, UNSETTLE], "my daughter's eye is red, book Dr Shah for tomorrow"),
    ([MOTHER, forget("day")], "my mother should not come on Friday"),
    ([who("wife"), FRI], "my wife would like Friday"),
    ([after("18:30")], "after six thirty pm"),
    ([prefer("period", "any"), after("15:00")], "any time after three"),
    ([EVENING, after("15:00")], "afternoon after three"),
    ([TOMORROW, MORNING], "early morning tomorrow"),
    ([FRI, EVENING], "Friday noon"),
    ([SKIN, TOMORROW], "skin department for tomorrow"),
    ([start(), GENERAL, RAO], "doctor Rao ko dikhana hai, Shah ko nahi"),
    ([MOTHER, start()], "papa ko nahi mummy ko dikhana hai"),
    ([FATHER, FRI], "papa ko Friday theek rahega"),
    ([who("relative"), start()], "papa ke bhai ko dikhana hai"),
    ([MORNING, after("11:00")], "subah gyarah ke baad"),
    ([WITHDRAW], "appointment nahi leni"),
    ([start()], "हाँ बुक कर दो"),
    ([who("daughter"), start(), EYE, MON], "my daughter needs an eye check up on Monday"),
    ([FATHER, start(), GENERAL, RAO], "my dad wants to see Dr Rao"),
    ([who("grandmother"), start(), THU], "my grandmother needs an appointment on Thursday"),
    ([who("brother"), start(), SKIN], "bhai ko skin doctor ko dikhana hai"),
    ([who("son"), start()], "my son has a rash, please book an appointment"),
    ([MOTHER, THU], "my mother would like Thursday"),
    ([FATHER, start(), THU, MORNING], "please book for my father on Thursday morning"),
    ([who("daughter"), start(), SKIN], "my daughter must see a skin specialist"),
    ([who("grandfather"), start(), EYE], "dada ji ko aankh ke doctor ko dikhana hai"),
    ([who("brother"), start()], "मेरे भाई को अपॉइंटमेंट चाहिए"),
    ([who("husband")], "the patient is my husband, not me"),
    ([who("wife"), start(), SAT], "my wife has back pain, can I get an appointment on Saturday"),
    ([MOTHER, start(), FRI], "mummy ki aankh mein infection hai, Friday ko appointment book kar do"),
    ([who("daughter"), start(), TOMORROW], "मेरी बेटी को चक्कर आ रहे हैं, कल अपॉइंटमेंट चाहिए"),
    ([who("wife"), SAT, MORNING], "Saturday morning, for my wife"),
    ([who("husband"), FRI], "Friday works for my husband"),
]


class Phrases(unittest.TestCase):
    def test_table(self):
        self.assertGreaterEqual(len(CASES), 60)
        for text, expected in CASES:
            with self.subTest(text=text):
                self.assertEqual(extract.proposals(Catalogue(), text, "en-IN", TODAY, {}), expected)

    def test_more_phrases(self):
        self.assertGreaterEqual(sum(phrases.count("|") + 1 for _, phrases in PHRASES), 700)
        for expected, phrases in PHRASES:
            for text in " ".join(phrases.split()).split(" | "):
                with self.subTest(text=text):
                    self.assertEqual(extract.proposals(Catalogue(), text, "en-IN", TODAY, {}), expected)

    def test_the_memory_manager_accepts_every_proposal(self):
        for turn, (text, expected) in enumerate(CASES, 1):
            with self.subTest(text=text):
                memory_manager.merge(memory_manager.initial(), turn, expected)

    def test_bare_cancel_withdraws_only_a_pending_task(self):
        pending, _ = memory_manager.merge(memory_manager.initial(), 1, [start()])
        for text in ("cancel it", "cancel", "cancel kar do", "रद्द कर दो"):
            with self.subTest(text=text):
                self.assertEqual(extract.proposals(Catalogue(), text, "en-IN", TODAY, pending), [WITHDRAW])
                self.assertEqual(extract.proposals(Catalogue(), text, "en-IN", TODAY, memory_manager.initial()), [UNSETTLE])

    def test_naming_a_relative_carries_the_goal_but_no_preference(self):
        for goal in ("book", "move", "cancel", "check", "register"):
            for text in ("it's for my mother", "meri maa ke liye", "माँ के लिए"):
                with self.subTest(text=text, goal=goal):
                    held, _ = memory_manager.merge(memory_manager.initial(), 1, [start(goal), TOMORROW])
                    found = extract.proposals(Catalogue(), text, "en-IN", TODAY, held)
                    self.assertEqual(found, [MOTHER, start(goal)])
                    after, _ = memory_manager.merge(held, 2, found)
                    subject, task = memory_manager.active_task(after)
                    self.assertEqual((subject["relation"], task["goal"], task["preferences"]), ("mother", goal, {}))
                    self.assertEqual(after["subjects"]["s1"]["tasks"][0]["status"], "suspended")

    def test_a_department_with_a_time_asks_for_an_appointment(self):
        first = memory_manager.initial()
        for text in ("eye clinic tomorrow morning", "eye doctor tomorrow for my mother"):
            self.assertIn(start(), extract.proposals(Catalogue(), text, "en-IN", TODAY, first), text)
        for text in ("eye clinic", "tomorrow morning"):
            self.assertNotIn(start(), extract.proposals(Catalogue(), text, "en-IN", TODAY, first), text)
        moving, _ = memory_manager.merge(first, 1, [start("move")])
        self.assertNotIn(start(), extract.proposals(Catalogue(), "eye clinic tomorrow morning", "en-IN", TODAY, moving))

    def test_no_goal_is_carried_when_it_should_not_be(self):
        pending, _ = memory_manager.merge(memory_manager.initial(), 1, [start()])
        for text in ("my mother is visiting", "my mother is coming with me", "I am waiting for my mother",
                     "my mother will drive me tomorrow", "माँ साथ आएंगी", "meri maa mere saath aayegi"):
            with self.subTest(text=text):
                found = extract.proposals(Catalogue(), text, "en-IN", TODAY, pending)
                self.assertNotIn(start(), found)
                self.assertNotIn(MOTHER, found)
        with self.subTest("a goal of its own"):
            self.assertEqual(extract.proposals(Catalogue(), "cancel my mother's appointment", "en-IN", TODAY, pending),
                             [MOTHER, start("cancel")])
        with self.subTest("the relative already has a task"):
            theirs, _ = memory_manager.merge(pending, 2, [MOTHER, start("check"), who("self")])
            self.assertEqual(extract.proposals(Catalogue(), "for my mother", "en-IN", TODAY, theirs), [MOTHER])
        with self.subTest("nothing pending"):
            self.assertEqual(extract.proposals(Catalogue(), "for my mother", "en-IN", TODAY, memory_manager.initial()),
                             [MOTHER])

    def offered(self, *proposals):
        """Memory with one task and a live offer for it."""
        memory, _ = memory_manager.merge(memory_manager.initial(), 1, list(proposals))
        task = memory_manager.active_task(memory)[1]
        memory, _ = memory_manager.record(memory, {
            "kind": "offer_made", "offer_id": "offer:" + task["goal"], "offer_revision": 1,
            "memory_revision": memory["revision"], "preferences": memory_manager.wanted(task)})
        self.assertTrue(memory_manager.active_task(memory)[1]["offer"])
        return memory

    def after(self, memory, text):
        """(relation, goal, day, whether an offer is alive) once the turn is merged."""
        memory, _ = memory_manager.merge(memory, 2, extract.proposals(Catalogue(), text, "en-IN", TODAY, memory))
        subject, task = memory_manager.active_task(memory)
        tasks = [task for one in memory["subjects"].values() for task in one["tasks"]]
        return (subject["relation"], task and task["goal"], task and memory_manager.wanted(task).get("day"),
                any(task["offer"] for task in tasks))

    def test_a_correction_or_unclear_words_end_the_offer(self):
        old, friday = TOMORROW["value"], "2026-12-25"
        held = self.offered(start(), EYE, TOMORROW)
        for day, texts in (("2026-12-24", ("not tomorrow, 24 December", "कल नहीं, 24 दिसंबर", "make it 24 December", "24 दिसंबर कर दो")),
                           (friday, ("not tomorrow, Friday, I have fever", "not tomorrow, Friday, my eye pain is worse",
                                     "kal nahi, Friday, mujhe bukhar hai", "कल नहीं, शुक्रवार, मुझे बुखार है")),
                           (None, ("any day but tomorrow", "kal nahi, 24 tarikh",
                                   "I can't come tomorrow, my mother has fever")),
                           (old, ("24 tarikh kar do", "before five please",
                                  "Friday or Saturday", "not Dr Shah", "another doctor please", "subah nahi", "सुबह नहीं",
                                  "don't book it", "book mat karo", "बुक मत करो", "yes, change it", "no",
                                  "was my appointment cancelled", "अपॉइंटमेंट रद्द क्यों हुई"))):
            for text in texts:
                with self.subTest(text=text):
                    self.assertEqual(self.after(held, text), ("self", "book", day, False))

    def test_agreement_keeps_the_offer(self):
        for goal, texts in (("book", ("yes", "yes book it", "book it for me", "हाँ बुक कर दो", "haan theek hai")),
                            ("move", ("yes move it", "yes reschedule it", "yes confirm")),
                            ("cancel", ("yes cancel it", "haan cancel kar do", "हाँ रद्द कर दो"))):
            for text in texts:
                with self.subTest(goal=goal, text=text):
                    self.assertEqual(self.after(self.offered(start(goal)), text), ("self", goal, None, True))
        for goal, text in (("move", "yes cancel it"), ("cancel", "yes book it"), ("cancel", "yes move it"), ("book", "yes move it")):
            with self.subTest(goal=goal, text=text):
                self.assertEqual(self.after(self.offered(start(goal)), text), ("self", goal, None, False))

    def test_the_subject_changes_only_when_the_caller_says_who_it_is_for(self):
        held = self.offered(MOTHER, start(), EYE, TOMORROW)
        for text in ("Friday works for me", "Friday is better for me", "can you change it to Friday for me",
                     "bhaiya Friday kar do", "भैया शुक्रवार कर दो", "sister, Friday please", "didi kal nahi, Friday",
                     "my wife said Friday is fine", "Friday mere liye theek hai", "शुक्रवार मेरे लिए ठीक है"):
            with self.subTest(text=text):
                self.assertEqual(self.after(held, text), ("mother", "book", "2026-12-25", False))
        for text in ("not her, for me", "for myself", "maa ke liye nahi, mere liye", "माँ के लिए नहीं, मेरे लिए"):
            with self.subTest(text=text):
                self.assertEqual(self.after(held, text)[:2], ("self", "book"))

    def test_a_relative_who_is_turned_down_or_replaced_never_keeps_the_offer(self):
        held = self.offered(MOTHER, start(), EYE, TOMORROW)
        for text in ("papa ko nahi dikhana", "पापा को नहीं दिखाना", "my wife wants my son to see a skin doctor",
                     "my daughter has a fever, book an appointment for Friday"):
            with self.subTest(text=text):
                self.assertNotIn(WITHDRAW, extract.proposals(Catalogue(), text, "en-IN", TODAY, held))
                self.assertFalse(self.after(held, text)[3])
        for text in ("I'm the patient", "patient is me", "मरीज मैं हूँ"):
            with self.subTest(text=text):
                self.assertEqual(self.after(held, text)[:2], ("self", "book"))
        self.assertEqual(self.after(held, "it's my father who needs it")[:2], ("father", "book"))

    def test_a_long_turn_is_quick(self):
        words = "I wanted to ask about my mother and her appointment, not Monday or after five "
        began = time.perf_counter()
        extract.proposals(Catalogue(), (words * 20)[:1000], "en-IN", TODAY, {})
        self.assertLess(time.perf_counter() - began, 0.25)  # about 10 ms on a quiet machine

    def test_mixed_booking_and_question_keeps_both(self):
        found = extract.proposals(Catalogue(), "book an eye appointment, and where can I park", "en-IN", TODAY, {})
        self.assertEqual(found, [start(), EYE, INFO])


if __name__ == "__main__":
    unittest.main()
