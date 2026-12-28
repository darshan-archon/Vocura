"""The departments of whichever hospital is connected, in the words callers use for them.

Vocura starts out knowing six departments (general, eye, child, bone, ent, skin). A hospital brings its own list, under
its own codes and spellings: `codes` finds the one Vocura already knows for "Dept. of Orthopedics" or gives a new
department a code of its own, and `learn` teaches every place that reads departments what callers and staff call it.
Departments the hospital does not have are left to be answered plainly ("We don't have a dental department")."""
import re

import call_summary
import calls
import department_guide
import hindi
import hospital_desk
import natural
import orchestrator
import public_schedule
import turn_plan

# code: (in the hospital's own list, what callers say for the department or its doctor, the doctor: one, several, Hindi)
BASE = {
    "general": (r"general (?:medicine|physician|practice|opd)|internal medicine|family medicine|^(?:medicine|physician)s?$|जनरल मेडिसिन",
                r"general medicine|general physicians?"),
    "eye": (r"ophthal|\beyes?\b|नेत्र", r"ophthalmolog\w*|eye (?:doctors?|specialists?|clinic|department)"),
    "child": (r"pa?ediatric|\bchild|बाल रोग", r"pa?ediatric\w*|child (?:doctors?|specialists?)"),
    "bone": (r"orthop|\bbones?\b|हड्डी", r"orthop\w*|bone (?:doctors?|specialists?)"),
    "ent": (r"\be\.?n\.?t\b|\bear\b|otolaryng|otorhin|ईएनटी", r"ent (?:doctors?|specialists?|clinic|department)"),
    "skin": (r"dermat|\bskin\b|त्वचा|चर्म", r"dermatolog\w*|skin (?:doctors?|specialists?|clinic|department)"),
}
MORE = {
    "cardiology": (r"cardi|\bheart\b|हृदय", "cardiologist", "cardiologists", "हृदय रोग विशेषज्ञ"),
    "neurology": (r"neuro|\bbrain\b|न्यूरो", "neurologist", "neurologists", "न्यूरोलॉजिस्ट"),
    "gynaecology": (r"gyna?ec|obstet|matern|\bobg|स्त्री रोग", "gynaecologist", "gynaecologists", "स्त्री रोग विशेषज्ञ"),
    "oncology": (r"oncolog|\bcancer\b|कैंसर", "cancer specialist", "cancer specialists", "कैंसर विशेषज्ञ"),
    "dentistry": (r"dent(?:al|ist)|\bteeth\b|दंत|दांत", "dentist", "dentists", "दंत चिकित्सक"),
    "psychiatry": (r"psych|mental health|मनोरोग", "psychiatrist", "psychiatrists", "मनोरोग विशेषज्ञ"),
    "urology": (r"urolog|मूत्र", "urologist", "urologists", "मूत्र रोग विशेषज्ञ"),
    "nephrology": (r"nephro|\bkidney\b|किडनी|गुर्दा", "kidney specialist", "kidney specialists", "किडनी रोग विशेषज्ञ"),
    "gastroenterology": (r"gastro|\bliver\b|पेट रोग", "gastroenterologist", "gastroenterologists", "पेट रोग विशेषज्ञ"),
    "pulmonology": (r"pulmo|\bchest\b|respirat|फेफड़", "lung specialist", "lung specialists", "फेफड़ा रोग विशेषज्ञ"),
    "endocrinology": (r"endocrin|diabet|thyroid", "endocrinologist", "endocrinologists", "हार्मोन रोग विशेषज्ञ"),
    "physiotherapy": (r"physio|फिज़?ियो", "physiotherapist", "physiotherapists", "फिज़ियोथेरेपिस्ट"),
}
# Everyday words that name a department rather than a symptom. Never the heart or the chest: those are read for danger first.
EVERYDAY = {"dentistry": "tooth teeth toothache gum gums daant dant दांत दाँत दांतों", "physiotherapy": "physio फिजियो"}
NOT_KNOWN = {"general": ("general medicine", "जनरल मेडिसिन"), "eye": ("eye", "नेत्र रोग"), "child": ("children's", "बाल रोग"),
             "bone": ("bone and joint", "हड्डी रोग"), "ent": ("ENT", "ईएनटी"), "skin": ("skin", "त्वचा रोग")}

# What each place knows before any hospital is connected.
START = {(module, name): getattr(module, name) for module, name in (
    (natural, "ALIAS_RE"), (natural, "ROUTINE_VOCAB"), (department_guide, "BY_WORD"), (public_schedule, "SPECIALTIES"),
    (turn_plan, "SPECIALTY_RX"), (turn_plan, "NOT_OFFERED_RX"), (turn_plan, "DEPARTMENTS"), (turn_plan, "PLAN_POLICY"),
    (hospital_desk, "NOT_OFFERED"), (orchestrator, "ROLE"), (orchestrator, "DEPT_HI"), (orchestrator, "DEPT_NAMES"),
    (call_summary, "DEPARTMENT"), (calls, "DEPT"))}
known = None        # the departments last learnt


def whole(pattern):
    return re.compile(rf"(?<![\w\u0900-\u097f])(?:{turn_plan.either_mark(pattern)})(?![\w\u0900-\u097f])")


def familiar(name):
    """The department Vocura already knows under this name, else ""."""
    text = name.casefold()
    found = [code for code, (pattern, *_) in {**BASE, **MORE}.items() if re.search(pattern, text)]
    if len(found) != 1 or (re.search(r"surg|\bicu\b|intensive|emergency|casualty", text) and found != ["bone"]):
        return ""           # "Paediatric Cardiology" and "Heart Surgery" are departments of their own
    return found[0]


def codes(departments):
    """{hospital's department id: Vocura's code}. Two departments never share one."""
    out, taken = {}, set()
    for d in departments:
        # The hospital's own code is trusted only when it is already one of ours and the name does not say otherwise.
        code = familiar(d["name"]) or (d["code"] if d["code"] in BASE and not familiar(d["name"]) else "")
        if not code or code in taken:
            code = re.sub(r"[\W_]+", " ", d["name"].casefold()).strip() or str(d["code"]).casefold()
        if code in taken:
            code = f"{code} {d['code']}".casefold()
        taken.add(code)
        out[d["id"]] = code
    return out


def said(code, name, name_hi):
    """What callers say for a department Vocura did not start with, as one pattern."""
    names = {n.casefold() for n in (name, name_hi) if n}
    names |= {part for n in names for part in re.split(r"\s*(?:&|/|,|\band\b)\s*", n) if len(part) > 3}
    own = [re.escape(n) for n in sorted(names, key=len, reverse=True)]
    if code in MORE:
        own += [turn_plan.NOT_OFFERED[code], MORE[code][1] + "s?"]
    return "|".join(own)


def learn(rows):
    """rows: (code, department, department in Hindi) for every department with a doctor working."""
    global known
    # A hospital that keeps no Hindi names is given the usual ones for the departments we know.
    usual = {**{c: names[1] for c, names in START[orchestrator, "DEPT_NAMES"].items()}, **START[orchestrator, "DEPT_HI"]}
    here = {code: (name, name_hi if hindi.DEVANAGARI.search(name_hi or "") else usual.get(code, "")) for code, name, name_hi in rows if code}
    if here == known:
        return
    for name, name_hi in here.values():
        if name_hi:
            hindi.VALUES.setdefault(name, name_hi)
            hindi.VALUES.setdefault(name.casefold(), name_hi)
    table = {name: value for (_, name), value in START.items()}
    extra = {code: names for code, names in here.items() if code not in BASE}
    absent = [code for code in BASE if here and code not in here]
    if extra or absent:
        patterns = {code: said(code, *names) for code, names in extra.items()}
        table["SPECIALTY_RX"] = {**{c: whole(p) for c, p in patterns.items()}, **table["SPECIALTY_RX"]}
        table["ALIAS_RE"] = {**table["ALIAS_RE"], **{      # these are read in text where "doctor" is already "dr"
            c: whole(natural.spelling(p.replace("doctor", "(?:doctor|dr)"))) for c, p in patterns.items()}}
        table["NOT_OFFERED_RX"] = {**{c: rx for c, rx in table["NOT_OFFERED_RX"].items() if c not in extra},
                                   **{c: whole(BASE[c][1]) for c in absent}}
        table["NOT_OFFERED"] = re.compile("|".join(rx.pattern for rx in table["NOT_OFFERED_RX"].values()) or r"(?!)")
        table["DEPARTMENTS"] = tuple(here)
        table["PLAN_POLICY"] = table["PLAN_POLICY"].replace("DEPT: " + ", ".join(START[turn_plan, "DEPARTMENTS"]), "DEPT: " + ", ".join(here))
        table["DEPT_NAMES"] = {**table["DEPT_NAMES"], **NOT_KNOWN}
        table["DEPT_HI"] = {**table["DEPT_HI"], **{c: name_hi or name for c, (name, name_hi) in extra.items()}}
        table["ROLE"] = {**table["ROLE"], **{c: MORE[c][1:] if c in MORE else (f"{name} doctor", f"{name} doctors", f"{name_hi or name} के डॉक्टर")
                                             for c, (name, name_hi) in extra.items()}}
        table["SPECIALTIES"] = {**table["SPECIALTIES"], **{w: c for c in extra if c in MORE for w in MORE[c][1:3] if " " not in w}}
        table["BY_WORD"] = {**table["BY_WORD"], **{natural.spelling(w): c for c in extra for w in EVERYDAY.get(c, "").split()}}
        table["ROUTINE_VOCAB"] = table["ROUTINE_VOCAB"] | {
            natural.spelling(w) for c, names in extra.items() for n in (*names, *MORE.get(c, ("",))[1:]) for w in re.findall(r"[\w\u0900-\u097f]+", n.casefold())}
        for name in ("DEPARTMENT", "DEPT"):
            table[name] = {**table[name], **{c: names[0] for c, names in here.items()}}
    # Each name is replaced whole, never changed in place: a call being answered keeps the list it started with.
    for module, name in START:
        setattr(module, name, table[name])
    known = here


def refresh(db):
    learn(db.execute("""SELECT DISTINCT ON (department_code) department_code, department, department_hi FROM clinics
        WHERE active AND source='hospital' ORDER BY department_code, id""").fetchall())
