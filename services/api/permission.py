"""Who may book for whom, and who may be told about a patient's visits. Decided here, by the backend, never by the model.

A phone number and a date of birth find a record. They prove nothing about the caller, and neither does "I'm his son"
(on_behalf.py). So what a caller says about themselves is weighed against the patient's age and the department:

    booking     for themselves, an adult                      yes
                for a child under 18, by a parent/guardian    yes, noted as not confirmed
                for a child, anybody else, or a child alone   a person decides
                for an adult, by close family or a carer      yes, noted as not confirmed; the patient gets a text
                for an adult, by anybody else or not said     only with a code sent to the patient's own number
                in a sensitive department, for an adult       only with that code, family too
                in a sensitive department, for a child        a person decides
    being told  about visits that exist, for somebody else    only with that code, except a parent of a child

It is asked before a time is offered, and again where the visit is written to the hospital (hospital_link.book), so no path
through the conversation can skip it. A caller who says they are the patient is believed: only staff can check that.
HOSPITAL POLICY NEEDED before real use. A hospital sets its own in .env: VOCURA_FAMILY_BOOKING=code asks close family for
the code as well, and VOCURA_SENSITIVE_DEPARTMENTS adds departments to the ones below."""
import os
import re

from psycopg.types.json import Jsonb

ADULT = 18
CHILD_OF = {"son", "daughter", "child"}                     # the patient is the caller's child
PARENT = {"mother", "father", "parent", "guardian"}
CLOSE = CHILD_OF | PARENT | {"wife", "husband", "partner", "brother", "sister", "grandmother", "grandfather", "grandson", "granddaughter",
                             "mother-in-law", "father-in-law", "carer"}
SENSITIVE = re.compile(r"gyn(?:a?e)?colog|obstet|matern|psychiat|psycholog|mental|sexual|venere|\bhiv\b|\bsti\b|fertil|\bivf\b|addict|"
                       r"family planning|abortion|genetic|स्त्री|प्रसूति|मनोरोग|मानसिक|यौन|नशा", re.I)
REASON = "Booking for someone else needs permission"
CHILD_LINE = "A parent or guardian has to book a visit for a child, so a member of staff will help with this. "


def is_sensitive(*names):
    more = [n.strip().casefold() for n in os.environ.get("VOCURA_SENSITIVE_DEPARTMENTS", "").split(",") if n.strip()]
    return any(SENSITIVE.search(n) or n.casefold() in more for n in names if n)


def born(db, call, patient, date_of_birth, today):
    """Keep whether the patient is a child, once their date of birth has matched. The date itself is not kept."""
    age = today.year - date_of_birth.year - ((today.month, today.day) < (date_of_birth.month, date_of_birth.day))
    _keep(db, call, patient, child=age < ADULT)


def confirmed(db, call, patient):
    """The code sent to the patient's own number was read back on this call."""
    _keep(db, call, patient, code=True)


def _keep(db, call, patient, **what):
    db.execute("UPDATE calls SET standing = standing || jsonb_build_object(%s::text, coalesce(standing->%s,'{}') || %s) WHERE id=%s",
               (str(patient), str(patient), Jsonb(what), call))


def _known(db, call):
    row = db.execute("""SELECT c.relations->>(c.his_patient::text), coalesce(c.standing->(c.his_patient::text),'{}'), k.department, k.department_code
        FROM calls c LEFT JOIN clinics k ON k.id=c.clinic WHERE c.id=%s""", (call,)).fetchone()
    return row or (None, {}, None, None)


def rule(relation, child, code, sensitive, family="yes"):
    """"yes", "ask" who they are, "code" from the patient's phone, or "person"."""
    who = relation[3:] if (relation or "").startswith("of:") else relation
    if child:
        if relation in (None, "other", "named"):
            return "ask"
        # "my son", "I'm his mother", or just "mother" for a patient of six
        return "yes" if (relation in CHILD_OF or who in PARENT) and not sensitive else "person"
    if code or relation in (None, "self", "named"):
        return "yes" if code or not (sensitive and relation == "named") else "code"
    if relation == "other":
        return "ask"
    return "yes" if who in CLOSE and not sensitive and family != "code" else "code"


def demo_enabled():
    return (os.getenv("VOCURA_ENV") == "development" and os.getenv("DEV_NO_PASSWORD") == "1"
            and os.getenv("VOCURA_DEMO_NO_SMS") == "1"
            and os.getenv("HOSPITAL_API_URL") == "http://hospital:8100")


def accepted_proofs():
    return ["verified", "local-demo"] if demo_enabled() else ["verified"]


def synthetic_hospital():
    if not demo_enabled():
        return False
    import hospital_link
    try:
        return hospital_link.request("GET", "/demo-verification") == {"synthetic": True}
    except (hospital_link.Unreachable, hospital_link.Disabled, hospital_link.Refused):
        return False


def to_book(db, call):
    """May this caller book for the patient this call is about, in the department now chosen?"""
    relation, standing, department, code = _known(db, call)
    if standing.get("account"):
        import recognition
        if recognition.linked_patient(db, call) is None:
            return "expired"
    result = rule(relation, standing.get("child"), standing.get("code"), is_sensitive(department, code),
                os.environ.get("VOCURA_FAMILY_BOOKING", "yes").strip().lower())
    if result == "code" and synthetic_hospital():
        return "yes"
    return result


def to_be_told(db, call):
    """May this caller hear about visits the patient already has?"""
    relation, standing, _, _ = _known(db, call)
    if standing.get("code"):
        return True
    if standing.get("child"):
        return relation in CHILD_OF or (relation or "").removeprefix("of:") in PARENT
    return relation in (None, "self")


def words(relations, standing):
    """For staff, after what the caller said about themselves (on_behalf.words)."""
    told = [p for p, r in (relations or {}).items() if r not in ("self", "named", "other")]
    if not told:
        return ""
    if all(((standing or {}).get(p) or {}).get("code") for p in told):
        return "Confirmed with a code sent to the patient's phone."
    return "Nobody has checked this with the patient."
