"""A closed public information boundary. No caller text, SQL, notes or tools
appear in a Dispatch. The DB can revoke these pins but cannot add instructions.
"""
from dataclasses import dataclass
from enum import Enum
import math
import re
from typing import Literal

import general_answers
import knowledge


class Task(str, Enum):
    DEFINITION = "definition"
    LOCATION = "location"
    HOURS = "hours"
    POLICY = "policy"
    PRIVATE = "private"
    OPERATION = "operation"
    SAFETY = "safety"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Request:
    task: Task
    language: str
    privacy: Literal["public", "sensitive", "unclear"]
    screened: bool
    context: Literal["none", "history", "workflow"]
    current: bool
    verified: bool
    seconds: float
    enabled: bool
    capacity: bool
    policy: str
    local_available: bool


@dataclass(frozen=True)
class Decision:
    provider: str
    reason: str


class ModelRouter:
    @staticmethod
    def route(req: Request):
        if not req.current:
            return Decision("stop", "stale")
        if not req.screened:
            return Decision("backend", "screen")
        if (req.privacy != "public" or req.context != "none" or not req.verified
                or req.task not in (Task.DEFINITION, Task.LOCATION, Task.HOURS, Task.POLICY)
                or req.language not in ("en-IN", "hi-IN")):
            return Decision("backend", "protected")
        if not math.isfinite(req.seconds) or req.seconds < .12:
            return Decision("backend", "deadline")
        if not req.enabled or req.policy not in {"definitions", "selective", "fallback"}:
            return Decision("local", "disabled")
        if req.policy == "definitions" and req.task != Task.DEFINITION:
            return Decision("local", "scope")
        if req.policy == "fallback" and req.local_available:
            return Decision("local", "local_first")
        if not req.capacity:
            return Decision("backend", "capacity")
        return Decision("groq", "public_fallback" if req.policy == "fallback" else "reviewed_public")


# Explicit source pins. Changing an edition, status, passage or language requires review.
PINS = {
    "department_general_en": [
        "HOSP-GUIDE-DEPARTMENT-en",
        3,
        "The General medicine clinic is open Monday to Friday. Check in at its outpatient reception desk in the main lobby. The clinic desk is open from 9 a.m. to 5 p.m. for adult outpatient consultations, referrals and follow-up visits."
    ],
    "department_eye_en": [
        "HOSP-GUIDE-DEPARTMENT-en",
        3,
        "The Eye clinic is open Monday to Friday. Check in at its outpatient reception desk in the main lobby. The clinic desk is open from 9 a.m. to 5 p.m. for outpatient eye examinations and follow-up visits."
    ],
    "consultation_fee_en": [
        "HOSP-GUIDE-VISIT-en",
        1,
        "The outpatient consultation fee is 500 rupees, paid at the billing counter after your visit."
    ],
    "payment_methods_en": [
        "HOSP-GUIDE-VISIT-en",
        1,
        "The billing counter accepts cash, debit and credit cards, and UPI."
    ],
    "department_general_hi": [
        "HOSP-GUIDE-DEPARTMENT-hi",
        3,
        "जनरल मेडिसिन क्लिनिक सोमवार से शुक्रवार तक खुला रहता है। वहाँ चेक इन मुख्य लॉबी के ओपीडी रिसेप्शन डेस्क पर होता है। क्लिनिक का डेस्क सुबह नौ से शाम पाँच बजे तक खुला रहता है। यहाँ वयस्कों के परामर्श, रेफरल और फॉलो अप की व्यवस्था होती है।"
    ],
    "department_eye_hi": [
        "HOSP-GUIDE-DEPARTMENT-hi",
        3,
        "नेत्र क्लिनिक सोमवार से शुक्रवार तक खुला रहता है। वहाँ चेक इन मुख्य लॉबी के ओपीडी रिसेप्शन डेस्क पर होता है। क्लिनिक का डेस्क सुबह नौ से शाम पाँच बजे तक खुला रहता है। यहाँ आँखों की जाँच और फॉलो अप की व्यवस्था होती है।"
    ],
    "consultation_fee_hi": [
        "HOSP-GUIDE-VISIT-hi",
        1,
        "ओपीडी परामर्श शुल्क 500 रुपये है, जो मुलाकात के बाद बिलिंग काउंटर पर दिया जाता है।"
    ],
    "payment_methods_hi": [
        "HOSP-GUIDE-VISIT-hi",
        1,
        "बिलिंग काउंटर पर नकद, डेबिट और क्रेडिट कार्ड, और यूपीआई से भुगतान होता है।"
    ],
    "parking_en": [
        "HOSP-GUIDE-FAQ-en",
        3,
        "Visitor parking is outside the main lobby."
    ],
    "facilities_en": [
        "HOSP-GUIDE-FAQ-en",
        3,
        "Visitor toilets and drinking water are on the ground floor beside the main lobby waiting area."
    ],
    "opd_hours_en": [
        "HOSP-GUIDE-VISIT-en",
        1,
        "Outpatient clinics run Monday to Saturday from 9:30 a.m. to 1 p.m., and some clinics also have evening sessions from 4 to 6 p.m. Outpatient clinics are closed on Sunday."
    ],
    "pharmacy_en": [
        "HOSP-GUIDE-VISIT-en",
        1,
        "The hospital pharmacy is on the ground floor beside the billing counter and is open from 8 a.m. to 10 p.m."
    ],
    "canteen_en": [
        "HOSP-GUIDE-VISIT-en",
        1,
        "The canteen is on the ground floor of Block C and is open from 7 a.m. to 9 p.m."
    ],
    "lifts_en": [
        "HOSP-GUIDE-VISIT-en",
        1,
        "Lifts are beside the main lobby in every block. Ask at outpatient reception if you need a wheelchair."
    ],
    "parking_hi": [
        "HOSP-GUIDE-FAQ-hi",
        3,
        "विज़िटर पार्किंग मुख्य लॉबी के बाहर है।"
    ],
    "facilities_hi": [
        "HOSP-GUIDE-FAQ-hi",
        3,
        "आगंतुकों के लिए शौचालय और पीने का पानी भूतल पर मुख्य लॉबी के प्रतीक्षा क्षेत्र के पास हैं।"
    ],
    "opd_hours_hi": [
        "HOSP-GUIDE-VISIT-hi",
        1,
        "ओपीडी क्लिनिक सोमवार से शनिवार सुबह साढ़े नौ से दोपहर एक बजे तक चलते हैं, और कुछ क्लिनिक शाम चार से छह बजे तक भी खुलते हैं। रविवार को ओपीडी बंद रहती है।"
    ],
    "pharmacy_hi": [
        "HOSP-GUIDE-VISIT-hi",
        1,
        "अस्पताल की फार्मेसी भूतल पर बिलिंग काउंटर के पास है और सुबह आठ से रात दस बजे तक खुली रहती है।"
    ],
    "canteen_hi": [
        "HOSP-GUIDE-VISIT-hi",
        1,
        "कैंटीन ब्लॉक सी के भूतल पर है और सुबह सात से रात नौ बजे तक खुली रहती है।"
    ],
    "lifts_hi": [
        "HOSP-GUIDE-VISIT-hi",
        1,
        "हर ब्लॉक में मुख्य लॉबी के पास लिफ्ट है। व्हीलचेयर चाहिए तो ओपीडी रिसेप्शन पर बताएँ।"
    ]
}

SUBJECTS = {
    "pharmacy": ("pharmacy|chemist", "फार्मेसी|दवा की दुकान"),
    "canteen": ("canteen|cafeteria", "कैंटीन"),
    "lifts": ("lifts?|elevators?", "लिफ्ट"),
    "parking": ("(?:visitor )?parking", "(?:विज़िटर )?पार्किंग"),
    "facilities": ("toilets?|restrooms?|drinking water", "शौचालय|पीने का पानी"),
    "opd_hours": ("opd|outpatient clinics?", "ओपीडी"),
}

# These are independently reviewed, meaning-preserving realizations of the
# requested part of each pinned source. No LLM/embedding similarity threshold.
SHORT = {
    "consultation_fee.policy": ("The outpatient consultation costs 500 rupees. Pay at the billing counter after your visit.",
                                "ओपीडी परामर्श के 500 रुपये मुलाकात के बाद बिलिंग काउंटर पर दें।"),
    "payment_methods.policy": ("You can pay at the billing counter with cash, UPI, or a debit or credit card.",
                               "बिलिंग काउंटर पर आप नकद, यूपीआई, डेबिट या क्रेडिट कार्ड से भुगतान कर सकते हैं।"),
    "department_eye.hours": ("The eye clinic opens Monday to Friday. Desk hours are 9 a.m. to 5 p.m.",
                             "नेत्र क्लिनिक सोमवार से शुक्रवार तक खुलता है। डेस्क का समय सुबह नौ से शाम पाँच बजे तक है।"),
    "department_general.hours": ("General Medicine opens Monday to Friday. Desk hours are 9 a.m. to 5 p.m.",
                                 "जनरल मेडिसिन क्लिनिक सोमवार से शुक्रवार तक खुलता है। डेस्क का समय सुबह नौ से शाम पाँच बजे तक है।"),
    "pharmacy.location": ("The pharmacy is beside billing on the ground floor.",
                          "फार्मेसी भूतल पर बिलिंग काउंटर के पास है।"),
    "canteen.location": ("You'll find the canteen on the ground floor of Block C.",
                         "ब्लॉक सी के भूतल पर कैंटीन है।"),
    "lifts.location": ("In every block, the lifts are next to the main lobby.",
                       "हर ब्लॉक की मुख्य लॉबी के पास लिफ्ट है।"),
    "parking.location": ("You can park outside the main lobby in visitor parking.",
                         "मुख्य लॉबी के बाहर विज़िटर पार्किंग है।"),
    "facilities.location": ("You'll find toilets and drinking water by the main lobby waiting area on the ground floor.",
                            "भूतल पर मुख्य लॉबी के प्रतीक्षा क्षेत्र के पास शौचालय और पीने का पानी है।"),
    "pharmacy.hours": ("The pharmacy opens at 8 a.m. and closes at 10 p.m.",
                       "फार्मेसी सुबह आठ बजे खुलती है और रात दस बजे बंद होती है।"),
    "canteen.hours": ("The canteen opens at 7 a.m. and closes at 9 p.m.",
                      "कैंटीन सुबह सात बजे खुलती है और रात नौ बजे बंद होती है।"),
    "opd_hours.hours": ("OPD runs Monday to Saturday, 9:30 a.m. to 1 p.m. Some clinics also run from 4 to 6 p.m. OPD is closed on Sundays.",
                        "ओपीडी सोमवार से शनिवार सुबह साढ़े नौ से दोपहर एक बजे तक है। कुछ क्लिनिक शाम चार से छह बजे तक भी हैं। रविवार को ओपीडी बंद है।"),
}


@dataclass(frozen=True)
class PublicTask:
    concept: str
    language: str
    task: Task
    deadline: float = 1.8

    @property
    def pin(self):
        if self.task == Task.DEFINITION:
            return None
        return PINS[self.concept.split(".")[0] + "_" + self.language[:2]]

    def verified(self, db):
        if self.pin is None:
            return (self.concept, self.language) in general_answers.CONCEPTS
        rows = db.execute(f"""SELECT doc_id, version, passage FROM knowledge_sections s
            WHERE fact_key=%s AND {knowledge.ELIGIBLE} LIMIT 2""",
            (self.concept.split(".")[0], self.language[:2])).fetchall()
        return rows == [tuple(self.pin)]


def classify(text, language):
    if language not in ("en-IN","hi-IN") or len(text) > 125 or not text.isprintable():
        return None
    basic = general_answers.admit(text, language, clean=True, screened=True)
    if basic.concept:
        return PublicTask(basic.concept, language, Task.DEFINITION)
    # No fuzzy extraction, history, suffix removal or caller-selected templates.
    raw = text.strip().lower()
    if raw.endswith(("?", "।", ".")):
        raw = raw[:-1].strip()
    if language=="en-IN":
        fee = r"(?:what(?:'s| is) (?:the )?(?:outpatient |opd )?consultation (?:fee|charge|cost)|how much (?:is|does) (?:an? |the )?(?:outpatient )?consultation(?: cost)?)"
        pay = r"(?:what (?:payment methods|forms of payment) (?:are accepted|do you accept)|can i pay (?:by|with) (?:card|cash|upi)|do you accept (?:cash|cards|upi))"
        clinic = r"(?:the )?(?:eye|ophthalmology|general medicine)(?: department| clinic| opd)?(?: desk)?"
        hours = rf"(?:(?:what(?:'s| is| are) )?{clinic} (?:hours|timings?)|when (?:does|is) {clinic} (?:open|close)|is {clinic} (?:open|working) on (?:saturday|sunday))"
    else:
        fee = r"(?:ओपीडी |opd )?(?:परामर्श शुल्क|फीस|consultation fee) (?:कितन[ाी] है|kitn[ai] hai)"
        pay = r"(?:क्या )?(?:यूपीआई|कार्ड|नकद|upi|card|cash) (?:से भुगतान कर सकते हैं|se pay kar sakte hain)"
        hours = r"(?:नेत्र|आँखों का|जनरल मेडिसिन|eye|general medicine) (?:क्लिनिक|विभाग|clinic|opd) (?:कब खुलता है|का समय क्या है|kab khulta hai)"
    if re.fullmatch(fee,raw):
        return PublicTask("consultation_fee.policy",language,Task.POLICY)
    if re.fullmatch(pay,raw):
        return PublicTask("payment_methods.policy",language,Task.POLICY)
    if re.fullmatch(hours,raw):
        key = "department_general" if "general" in raw or "जनरल" in raw else "department_eye"
        return PublicTask(key+".hours",language,Task.HOURS)
    for key, (en, hi) in SUBJECTS.items():
        if language == "en-IN":
            subject = rf"(?:(?:the|your) )?(?:hospital )?(?:{en})"
            polite = r"(?:(?:could|can) you (?:please )?tell me |please tell me )?"
            where = rf"{polite}(?:where (?:is|are|can i find) {subject}|where {subject} (?:is|are))(?: please)?"
            when = rf"{polite}(?:(?:when|what time) (?:does|do) {subject} (?:open|close)|what are {subject} (?:timings|hours)|{subject} (?:timings|hours))"
        else:
            subject = rf"(?:{en}|{hi})"
            where = rf"(?:अस्पताल (?:में|की|का) |hospital (?:mein|ki|ka) )?{subject} (?:कहाँ|कहां|किधर|किस तरफ़|किस तरफ|kahan|kahaan|kidhar)(?: है| हैं| hai| hain)?"
            when = rf"{subject} (?:(?:kab|kitne baje) (?:khulta|khulti|band hoti|band hota) hai|(?:कब|कितने बजे) (?:खुलती|खुलता|बंद होती|बंद होता) है|का समय क्या है)"
        for task, pattern in ((Task.LOCATION, where), (Task.HOURS, when)):
            concept = key + "." + task.value
            if concept in SHORT and re.fullmatch(pattern, raw):
                return PublicTask(concept, language, task)
    return None


def context(concept, language):
    """Transport-safe context from enums only. Never include arbitrary retrieved text."""
    if (concept, language) in general_answers.CONCEPTS:
        q, a = general_answers.CONCEPTS[concept, language]
        return q, (a,)
    if concept not in SHORT or language not in ("en-IN","hi-IN"):
        raise ValueError("unsupported task")
    key, task = concept.split(".")
    source = PINS[key+"_"+language[:2]][2]
    return ("Explain the " + task + " of " + key.replace("_"," ") + " for a caller.",
            (SHORT[concept][language=="hi-IN"], source))
