"""Who is on a call, as the staff desk shows it: the hospital patient's name and MRN once the caller is identified, or
the name a new caller gave while registering. Staff work by names; call ids stay in the background."""
import psycopg

import hospital_link


def names(calls):
    """{call id: {"name", "mrn"} or {"name", "new": True}} for the calls whose caller is known so far."""
    if not calls:
        return {}
    with psycopg.connect() as db:
        rows = db.execute("""SELECT c.id::text, coalesce(c.his_patient, (SELECT b.his_patient FROM bookings b WHERE b.call_id=c.id ORDER BY b.made_at DESC NULLS LAST LIMIT 1)), s.name, coalesce(i.preferred_name, nullif(c.intake_alias, ''))
            FROM calls c LEFT JOIN hospital_sessions s ON s.call_id=c.id LEFT JOIN intake i ON i.call_id=c.id
            WHERE c.id=ANY(%s::uuid[])""", ([str(c) for c in calls],)).fetchall()
    cards = hospital_link.patient_cards(row[1] for row in rows) if hospital_link.connected() else {}
    found = {}
    for call, patient, spoken, intake in rows:
        card = cards.get(patient)
        if card:
            found[call] = {"name": card["name"], "mrn": card["mrn"], "id": card["id"]}
        elif spoken or intake:
            found[call] = {"name": spoken or intake, "new": True}
    return found
