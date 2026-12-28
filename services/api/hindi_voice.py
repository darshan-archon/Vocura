"""Hindi as it is spoken at a hospital desk.

The reviewed Hindi sentences (hindi_replies.txt) are exact but written like a form: "पूर्वाह्न 10:00 बजे भारतीय समय". Here
the same facts are put the way a receptionist says them. Only fixed rules, no model: Qwen 3B was tried on Hindi and
dropped facts and claimed bookings (docs/V25_REPORT.md). Urgent help and staff handoffs never come through here.
"""
from datetime import datetime, timedelta
import re
from zoneinfo import ZoneInfo

import voice

DAYS = "सोमवार मंगलवार बुधवार गुरुवार शुक्रवार शनिवार रविवार".split()
MONTHS = "जनवरी फ़रवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर".split()
CLOCK = re.compile(r"(पूर्वाह्न|अपराह्न) (\d\d?):(\d\d) बजे")
WHEN = r"(?:आज|कल|[^\s,]+वार \d+ [^\s,]+ को) (?:सुबह|दोपहर|शाम|रात) [\d:]+ बजे"
SHORT = {"नेत्र रोग विभाग": "आँखों का", "बाल रोग विभाग": "बच्चों का", "हड्डी रोग विभाग": "हड्डी का",
         "नाक, कान, गला विभाग": "ईएनटी", "त्वचा रोग विभाग": "त्वचा का"}
EVERYDAY = [(r"\bमरीज(?=[\s।?,])", "मरीज़"), ("पंजीकरण", "रजिस्ट्रेशन"), ("बाह्य रोगी", "ओपीडी"),
            ("नाक, कान, गला विभाग", "ईएनटी विभाग"), ("अनुस्मारक", "याद दिलाने का संदेश"),
            (r"इस नंबर पर कोई मरीज़ रिकॉर्ड नहीं मिला। मैं अभी मरीज़ का रजिस्ट्रेशन कर सकती हूँ।",
             "यह नंबर हमारे यहाँ नया है, तो मैं अभी रजिस्ट्रेशन कर देती हूँ।"),
            (r"मरीज़ का पूरा नाम क्या है\?", "मरीज़ का पूरा नाम बताइए।"),
            (r"मरीज़ की जन्म तिथि क्या है\?", "मरीज़ की जन्म तिथि बताइए।"),
            (r"मरीज़ का रजिस्ट्रेशन हो गया है। मरीज़ नंबर ([\d ]+?) है। कृपया यह नंबर संभालकर रखें।",
             r"रजिस्ट्रेशन हो गया है। आपका मरीज़ नंबर \1 है, इसे संभालकर रखिएगा।"),
            (r"(\S[^।]*?) में आप किस डॉक्टर से मिलना चाहेंगे, (डॉ [^,।?]+?) या (डॉ [^,।?]+?)\? नाम बताएं, या कहें [^।]*।",
             r"\1 में \2 और \3 हैं। इनमें से किसी से मिलना है, या जिनका समय सबसे पहले मिले?"),
            (r"नाम बताएं, या कहें [^।]*सबसे पहले।", "या जिनका समय सबसे पहले मिले?"),
            (r"मुलाक़ात के दिन कृपया ([^।]+?) आएँ।", r"उस दिन \1 पर आइएगा।")]


def clock(m):
    hour, minute = int(m[2]), m[3]
    of_day = hour % 12 + (12 if m[1] == "अपराह्न" else 0)
    part = "सुबह" if 4 <= of_day < 12 else "दोपहर" if 12 <= of_day < 16 else "शाम" if 16 <= of_day < 20 else "रात"
    return f"{part} {hour}" + ("" if minute == "00" else ":" + minute) + " बजे"


def spoken(text, draft="", talk=""):
    """`text` is the reviewed Hindi for `draft`, the English line the workflow keeps. `talk` is the call so far."""
    text = re.sub(r" भारतीय समय\b", "", CLOCK.sub(clock, text))
    now = datetime.now(ZoneInfo("Asia/Kolkata"))
    for ahead, word in ((0, "आज"), (1, "कल")):
        day = now + timedelta(days=ahead)
        text = re.sub(rf"{DAYS[day.weekday()]}, {day.day} {MONTHS[day.month - 1]},? ?", word + " ", text)
    text = re.sub(r"([^\s,]+वार), (\d+ [^\s,]+), (?=सुबह|दोपहर|शाम|रात)", r"\1 \2 को ", text)
    text = re.sub(r"(?<!\S)(आज|कल) को (?=कोई |उस |सुबह|दोपहर|शाम|रात)", r"\1 ", text)       # "सोमवार को", but "कल", never "कल को"
    for rough, everyday in EVERYDAY:
        text = re.sub(rough, everyday, text)
    text = re.sub(r"बजे पर\b", "बजे", text)
    text = re.sub(r"(आप किस विभाग में दिखाना चाहेंगे: )([^?]+)\?", lambda m: "आपको किस विभाग में दिखाना है: " +
                  re.sub("|".join(SHORT), lambda d: SHORT[d[0]], m[2].replace("ईएनटी विभाग", "ईएनटी")) + "?", text)
    # an offer: whose time it is the first time, and only the time after that
    known = "can see you" in voice.plain(draft) and "can see you" not in voice.plain(draft, talk)
    text = re.sub(rf"[^।?\s][^।?]*?, (डॉ [^,।]+?) के पास ({WHEN}) स्लॉट है।",
                  (lambda m: m[2] + " का समय खाली है।") if known else (lambda m: f"{m[1]} के पास {m[2]} का समय खाली है।"), text)
    text = re.sub(r"(सुबह|दोपहर|शाम|रात) ([\d:]+) बजे और \1 ([\d:]+) बजे का समय भी खाली है।", r"\1 \2 और \3 बजे भी खाली है।", text)
    text = re.sub(r"(पहला समय बुक कर दूँ, या कोई और ठीक रहेगा\?) ([^।?]+?भी खाली है।)", r"\2 \1", text)
    text = re.sub(rf"प्रस्तावित समय ({WHEN}) है। क्या मैं (?:यह समय|इसे) बुक कर दूँ\?", r"क्या मैं \1 का समय बुक कर दूँ?", text)
    text = re.sub(rf"(\S[^।]*?) में आपके अपॉइंटमेंट की पुष्टि हो गई है। आप (डॉ [^।]+?) से ({WHEN}) मिलेंगे।",
                  r"\1 में आपका अपॉइंटमेंट पक्का हो गया है। \2 से \3 मिलना है।", text)
    return " ".join(text.split())
