"""The hackathon demo call on the event engine: a request with a side question, a correction with a change of language,
one booking, and a person at the end. The weekly schedule is the stand-in hospital's own (services/hospital/seed.py)."""
import unittest
from datetime import date, datetime, time, timedelta
from unittest.mock import patch

import conversation
import hospital_desk
import hospital_link
import main
from reception import extract, planner
from test_reception_event import DOB, EventCase

# doctor id -> (weekdays from 09:30 to 13:00, weekdays from 16:00 to 18:00)
WEEK = {1: ((1, 2, 3, 4, 5, 6), (1, 3, 5)), 2: ((1, 2, 3, 4, 5), (2, 4)), 3: ((1, 2, 3, 4, 5, 6), (2,)), 4: ((1, 3, 5), (1, 3))}
MONTHS = "january february march april may june july august september october november december".split()
NTH = ("zeroth first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth fifteenth "
       "sixteenth seventeenth eighteenth nineteenth twentieth").split()
NTH += ["twenty " + word for word in NTH[1:10]] + ["thirtieth", "thirty first"]


def said(day):
    return f"{day:%A} the {NTH[day.day]} of {MONTHS[day.month - 1]}"


class DemoCase(EventCase):
    natural = True

    def setUp(self):
        super().setUp()
        old = {(slot["doctor_id"], slot["starts"]): slot for slot in self.hospital.slots.values()}
        before = set(self.hospital.slots)
        for slot in old.values():
            slot["status"] = "blocked"
        number = max(before) + 1000
        for ahead in range(1, 16):
            day = self.day(ahead)
            for doctor, (mornings, evenings) in WEEK.items():
                for days, first, last in ((mornings, 570, 780), (evenings, 960, 1080)):
                    for minute in range(first, last, 15) if day.isoweekday() in days else ():
                        at = datetime.combine(day, time(minute // 60, minute % 60))
                        if (doctor, at) in old:
                            old[doctor, at]["status"] = "open"
                            continue
                        number += 1
                        self.hospital.slots[number] = {"id": number, "doctor_id": doctor, "status": "open",
                                                       "starts": at}
        self.addCleanup(lambda: [self.hospital.slots.pop(n) for n in list(self.hospital.slots) if n not in before])
        hospital_link.step(full=True)
        # The rules must read this call. A plan from the model may be missing on the day.
        self.enterContext(patch.object(main, "booking_intent", return_value="other"))
        self.enterContext(patch.object(main.EVENT_DESK, "plan", return_value=None))

    def next(self, weekday, after=2):
        return next(self.day(n) for n in range(after, after + 7) if self.day(n).isoweekday() == weekday)

    def open_with(self, day):
        self.begin()
        return self.say(f"I need an eye appointment for my mother after five on {said(day)}. Is parking free?")


class DemoTests(DemoCase):
    def test_the_whole_call(self):
        wednesday = self.next(3)
        monday = self.next(1, (wednesday - self.day(0)).days + 1)
        first = self.open_with(wednesday)
        self.assertIn("Visitor parking is outside the main lobby.", first)
        self.assertIn("I can't verify parking charges.", first)
        self.assertIn("your mother", first)
        self.assertIn(f"{wednesday:%A %B} {wednesday.day}", first)
        self.assertIn("after 5 PM", first)
        self.assertTrue(first.endswith("Do you have your mother's permission to make this appointment?"), first)
        self.assertTrue(self.say("Yes, I do").endswith("one digit at a time."), self.last)
        self.say(" ".join(self.phone))
        self.say("yes")
        offer = self.say(DOB, heard=False)
        self.assertNotIn("Thank you, Asha", offer)  # the caller is not the patient
        self.assertIn(f"Dr Arjun Mehta has an appointment on {wednesday:%A %B %d} at 05:00 PM", offer)
        self.played(interrupted=True)
        changed = self.say(f"Actually, {said(monday)}. Hindi mein bataiye.", interrupted=True)
        self.assertNotRegex(changed, "[A-Za-z]")
        self.assertIn("सोमवार", changed)
        self.assertIn("05:00", changed)
        self.assertEqual(self.made(), [])
        done = self.say("हाँ, पक्का करें")
        self.assertNotRegex(done.replace("Asha", ""), "[A-Za-z]")
        again = self.client.post("/internal/turn", headers=main_headers(), json={
            "call_id": self.call, "turn_id": str(self.key), "text": "हाँ, पक्का करें", "bilingual": True})
        self.assertEqual(again.json()["reply"], done)
        self.assertEqual([(s["doctor_id"], s["starts"]) for s in self.made()], [(4, datetime.combine(monday, time(17)))])
        self.assertIn("स्टाफ", self.say("मुझे किसी इंसान से बात करनी है"))

    def test_a_correction_and_hindi_during_the_identity_questions(self):
        wednesday = self.next(3)
        monday = self.next(1, (wednesday - self.day(0)).days + 1)
        self.open_with(wednesday)
        reply = self.say(f"Actually, make it {said(monday)}, and please speak in Hindi.", interrupted=True)
        self.assertNotRegex(reply, "[A-Za-z]")
        self.assertIn("आपकी माँ", reply)
        offer = self.identify()
        self.assertIn("Asha का रिकॉर्ड मिल गया।", offer)
        self.assertNotRegex(offer.replace("Asha", ""), "[A-Za-z]")
        self.assertNotIn("पुष्टि नहीं हो सकी", offer)
        self.assertIn("सोमवार", offer)
        self.assertIn("05:00", offer)

    def test_a_day_without_an_evening_says_so_before_it_offers_another_time(self):
        friday = self.next(5)
        self.open_with(friday)
        offer = self.identify()
        self.assertIn(f"There is no free time in Ophthalmology on {friday:%A %B} {friday.day} after 5 PM.", offer)
        self.assertIn(f"on {friday:%A %B %d} at 12:45 PM", offer)  # the closest to five on that day
        self.assertEqual(self.made(), [])

    def test_a_day_without_any_time_keeps_the_evening(self):
        sunday = self.next(7)
        self.open_with(sunday)
        offer = self.identify()
        monday = sunday + timedelta(days=1)
        self.assertIn(f"There is no free time in Ophthalmology on {sunday:%A %B} {sunday.day} after 5 PM.", offer)
        self.assertIn(f"on {monday:%A %B %d} at 05:00 PM", offer)

    def test_a_side_question_with_a_change_is_answered_and_the_offer_comes_last(self):
        wednesday = self.next(3)
        self.open_with(wednesday)
        self.identify()
        reply = self.say("Dr Shah instead please, and where is the pharmacy?")
        self.assertIn("pharmacy", reply.lower())
        self.assertIn("Dr Neha Shah", reply)
        self.assertRegex(reply, r"Say yes confirm to book")

    def test_one_yes_is_enough_after_a_turn_with_a_side_question(self):
        for words in ("No wait, Tuesday would be better, and what documents should she bring?",
                      "नहीं, मंगलवार को, और पार्किंग कहाँ है?"):
            with self.subTest(words):
                self.start = len(self.hospital.appointments)
                self.open_with(self.next(3))
                self.identify()
                self.say(words)
                self.say("yes confirm")
                self.assertEqual([s["doctor_id"] for s in self.made()], [3])

    def test_a_weekday_and_its_date_are_one_day(self):
        monday = self.next(1, 8)  # not the coming one
        self.open_with(self.next(3))
        self.identify()
        reply = self.say(f"Hmm, can she come on Monday, the {NTH[monday.day]}, same time?")
        self.assertIn(f"{monday:%A %B %d} at 05:00 PM", reply)

    def test_the_morning_instead_ends_the_wish_for_the_evening(self):
        wednesday = self.next(3)
        self.open_with(wednesday)
        self.identify()
        reply = self.say("That's too late in the day for her. Do you have something in the morning instead?")
        self.assertIn(f"{wednesday:%A %B %d} at 09:30 AM", reply)
        reply = self.say("sorry, after five please")
        self.assertIn(f"{wednesday:%A %B %d} at 05:00 PM", reply)

    def test_the_wrong_relative_is_corrected_and_the_wishes_stay(self):
        wednesday = self.next(3)
        for words in ("actually it's for my father, not my mother", "माँ के लिए नहीं, पिताजी के लिए"):
            with self.subTest(words):
                self.open_with(wednesday)
                self.say(words)
                active, subjects = self.memory()
                relation, tasks = subjects[active]
                self.assertEqual(relation, "father")
                self.assertEqual({key: one["value"] for key, one in tasks[-1]["preferences"].items()},
                                 {"department": "ophthalmology", "day": wednesday.isoformat(), "after_local": "17:00"})

    def test_another_relative_does_not_get_the_wishes(self):
        self.open_with(self.next(3))
        self.say("I also need an appointment for my father")
        active, subjects = self.memory()
        self.assertEqual((subjects[active][0], subjects[active][1][-1]["preferences"]), ("father", {}))

    def test_unclear_words_get_the_offer_again_and_book_nothing(self):
        self.open_with(self.next(3))
        self.identify()
        reply = self.say("okay hmm")
        self.assertIn("Say yes confirm to book", reply)
        self.assertEqual(self.made(), [])
        self.assertIn("is confirmed", self.say("yes confirm"))
        self.assertEqual(len(self.made()), 1)

    def test_needing_a_kind_of_doctor_is_a_request(self):
        monday = self.next(1, 8)
        for words in ("my mother needs an eye doctor", "I need an eye specialist for my mother", "मेरी माँ को आँखों के डॉक्टर की ज़रूरत है"):
            with self.subTest(words):
                self.begin()
                self.say(words)
                active, subjects = self.memory()
                self.assertEqual((subjects[active][0], [t["goal"] for t in subjects[active][1]]), ("mother", ["book"]))
                self.identify()
                self.say(f"is there anything on {said(monday)}, after five?")
                self.assertEqual(self.proposal()["facts"]["starts"], f"{monday}T17:00")

    def test_a_little_earlier_or_later_on_the_same_day(self):
        wednesday = self.next(3)
        for words, clock in (("can you make it a bit earlier that day?", "04:45 PM"), ("anything slightly later?", "05:15 PM"),
                             ("थोड़ा पहले का समय है?", "04:45"), ("thoda baad mein milega?", "05:15")):
            with self.subTest(words):
                self.start = len(self.hospital.appointments)
                self.open_with(wednesday)
                self.identify()
                self.assertIn(clock, self.say(words))
                self.say("yes confirm")
                self.assertEqual([s["starts"].date() for s in self.made()], [wednesday])
                self.made()[0]["status"] = "open"
                self.db.execute("TRUNCATE bookings CASCADE")
                hospital_link.step(full=True)

    def test_later_alone_moves_no_offer(self):
        self.open_with(self.next(3))
        self.identify()
        before = self.proposal()
        self.say("I will tell her later")
        self.assertIn(self.proposal(), (before, None))

    def test_a_changed_day_is_said_back(self):
        self.open_with(self.next(3))
        self.identify()
        tuesday = self.next(2)
        self.assertTrue(self.say("Tuesday would be better").startswith(f"All right, {tuesday:%A %B} {tuesday.day}. "))

    def test_the_language_stays_after_the_switch(self):
        self.open_with(self.next(3))
        self.say("Hindi mein bataiye")
        for words in (" ".join(self.phone), "हाँ", DOB):
            self.assertNotRegex(self.say(words).replace("Asha", ""), "[A-Za-z]")


def main_headers():
    from test_hospital_link import SERVICE
    return SERVICE


class ReviewCase(DemoCase):
    def offered(self, day=None, words=None):
        self.start = len(self.hospital.appointments)
        self.open_with(day or self.next(3))
        self.identify()
        return self.say(words) if words else None

    def slot(self):
        return self.proposal()["facts"]["starts"]


class ReviewTests(ReviewCase):
    """Sentences from the independent review of 25 December."""
    def test_a_number_word_after_a_weekday_is_no_date(self):
        tuesday = self.next(2)
        for words in ("Tuesday, do you have parking?", "Tuesday, two of us will come", "Tuesday, one more thing, is there parking?"):
            with self.subTest(words):
                self.offered(None, words)
                self.assertEqual(self.slot(), f"{tuesday}T17:00")

    def test_a_birth_date_without_a_year_is_not_the_visit(self):
        wednesday = self.next(3)
        for words in ("the second of January", "2nd January 50", "4 January"):
            with self.subTest(words):
                self.open_with(wednesday)
                self.say("yes")
                self.say(" ".join(self.phone))
                self.say("yes")
                self.say(words)
                self.say(DOB)
                self.assertEqual(self.slot(), f"{wednesday}T17:00")

    def test_a_new_day_during_the_birth_date_question_still_counts(self):
        monday = self.next(1, 8)
        self.open_with(self.next(3))
        self.say("yes")
        self.say(" ".join(self.phone))
        self.say("yes")
        self.say(f"Actually, {said(monday)}")
        self.say(DOB)
        self.assertEqual(self.slot(), f"{monday}T17:00")

    def test_nothing_free_is_said_only_of_what_was_searched(self):
        wednesday = self.next(3)
        self.begin()
        self.say(f"I need an appointment with Dr Shah for my mother after five on {said(wednesday)}")
        reply = self.identify()
        self.assertIn("Dr Neha Shah has no free time on", reply)
        self.assertNotIn("in Ophthalmology on", reply.split("The closest")[0])

    def test_the_other_relative_keeps_their_own_request(self):
        monday = self.next(1, 1)  # said on a Sunday, it is tomorrow
        self.open_with(self.next(3))
        self.say("I need an appointment with Dr Rao for my father on Monday morning")
        self.say("now the appointment for my mother please")
        self.say("no, for my father, not my mother")
        active, subjects = self.memory()
        wanted = {key: one["value"] for key, one in subjects[active][1][-1]["preferences"].items()}
        self.assertEqual((subjects[active][0], wanted["doctor"], wanted["day"], wanted["period"]),
                         ("father", "h-rao", monday.isoformat(), "morning"))
        self.assertNotIn("after_local", wanted)

    def test_not_only_denies_nobody(self):
        for text in ("पिताजी के लिए भी चाहिए, सिर्फ माँ के लिए नहीं", "for my father too, not only for my mother"):
            self.assertFalse(extract.denies(text, "mother"), text)
        self.assertTrue(extract.denies("for my father, not my mother", "mother"))

    def test_the_demo_line_without_punctuation(self):
        monday = self.next(1, 8)
        for words in (f"actually {said(monday)} hindi mein bataiye", f"actually {said(monday)} and please speak in hindi",
                      "नहीं सोमवार {} {} को हिंदी में बताइए".format(monday.day, "जनवरी" if monday.month == 1 else "दिसंबर")):
            with self.subTest(words):
                self.assertNotRegex(self.offered(None, words), "[A-Za-z]")
                self.assertEqual(self.slot(), f"{monday}T17:00")

    def test_a_day_beyond_the_open_times_gets_no_other_offer(self):
        far = self.day(40)
        reply = self.offered(None, f"make it {far.day} {MONTHS[far.month - 1]}")
        self.assertRegex(reply, "Appointments are open only until|only up to two weeks ahead")  # whichever comes first
        self.assertNotIn("Say yes confirm", reply)
        self.assertEqual(self.made(), [])
        self.say("Wednesday then")
        self.assertIn("T17:00", self.slot())

    def test_a_range_is_no_day(self):
        today = date(2026, 12, 28)
        for text in ("4 to 8 January", "4 or 5 January", "January 4 or 5", "between 4 and 8 January", "4-8 January", "4 - 8 January",
                     "Monday first half", "the second may be better", "the 4th or the 5th"):
            with self.subTest(text):
                tokens = [t for clause in extract._clauses(text) for t in clause.split() if t.startswith(extract.ON)]
                self.assertEqual([t for t in tokens if extract.on_date(t, today)], [])

    def test_a_date_beside_a_time_is_still_a_day(self):
        for text in ("4 January after five", "after five on 4 January", "4 January or 5 pm"):
            with self.subTest(text):
                self.assertTrue([t for clause in extract._clauses(text) for t in clause.split() if t.startswith(extract.ON)])

    def test_earlier_stays_on_the_day_and_later_talk_moves_nothing(self):
        wednesday = self.next(3)
        for slot in self.hospital.slots.values():
            if slot["starts"] == datetime.combine(wednesday, time(17)):
                slot["status"] = "booked"
        hospital_link.step(full=True)
        self.offered(wednesday, "a bit earlier that day please")
        self.assertEqual(self.slot(), f"{wednesday}T16:45")
        for words in ("थोड़ा बाद में बताती हूँ", "call me a little later", "should we come a little earlier to fill in the forms?"):
            with self.subTest(words):
                self.offered(wednesday)
                before = self.slot()
                self.say(words)
                self.assertIn((self.proposal() or {"facts": {"starts": before}})["facts"]["starts"], (before,))

    def test_parking_hours_are_not_parking_charges(self):
        self.begin()
        reply = self.say("I need an eye appointment for my mother. What time does the parking open?")
        self.assertNotIn("charges", reply)
        self.assertIn("I don't have confirmed information about that.", reply)

    def test_the_part_of_the_day_is_read_back(self):
        self.begin()
        self.assertIn("in the morning", self.say("I need an eye appointment for my mother on Tuesday morning"))


class RecheckTests(ReviewCase):
    """Sentences from the second independent review of 25 December."""
    def plain(self, wish="on Tuesday"):
        self.begin()
        self.say(f"I need an eye appointment for my mother {wish}")
        return self.identify()

    def test_a_full_date_is_never_replaced_by_an_earlier_one(self):
        sunday = self.next(7, 7)
        monday = sunday + timedelta(days=1)
        for words in (f"make it {said(sunday)}", f"make it the {NTH[sunday.day]} of {MONTHS[sunday.month - 1]}",
                      f"{said(sunday)} in the morning please"):
            with self.subTest(words):
                self.plain()
                reply = self.say(words)
                self.assertIn(f"There is no free time in Ophthalmology on {sunday:%A %B} {sunday.day}", reply)
                self.assertNotIn("waiting list", reply)
                self.assertEqual(self.slot(), f"{monday}T09:30")
        self.assertIn(f"on {sunday:%A %B} {sunday.day}", self.plain(f"on {said(sunday)}"))
        self.assertEqual(self.slot(), f"{monday}T09:30")

    def test_an_evening_with_nothing_after_it_offers_no_earlier_day(self):
        monday = self.next(1, 8)
        for slot in self.hospital.slots.values():
            if slot["doctor_id"] in (3, 4) and slot["starts"].date() >= monday - timedelta(days=2):
                slot["status"] = "blocked"
        hospital_link.step(full=True)
        self.offered()
        reply = self.say(f"make it {said(monday)}")
        self.assertIn("There is no free time in Ophthalmology", reply)
        self.assertIn("Which other day", reply)
        self.assertNotIn("Say yes confirm", reply)
        self.assertNotIn("is confirmed", self.say("yes confirm"))
        self.assertEqual(self.made(), [])

    def test_a_new_day_at_the_birth_date_question(self):
        monday = self.next(1, 8)
        month = MONTHS[monday.month - 1]
        for words in (f"can we do {monday.day} {month}", f"sorry, change it to {monday.day} {month}, after five",
                      f"{monday.day} {month} को दिखाना है"):
            with self.subTest(words):
                self.open_with(self.next(3))
                self.say("yes")
                self.say(" ".join(self.phone))
                self.say("yes")
                self.say(words)
                self.say(DOB)
                self.assertEqual(self.slot(), f"{monday}T17:00")

    def test_just_for_my_father_keeps_the_wishes(self):
        wednesday = self.next(3)
        for words in ("sorry, it's just for my father, not my mother", "सिर्फ पिताजी के लिए, माँ के लिए नहीं",
                      "for my father, not my mother, and also is parking free?"):
            with self.subTest(words):
                self.open_with(wednesday)
                self.say(words)
                active, subjects = self.memory()
                wanted = {key: one["value"] for key, one in subjects[active][1][-1]["preferences"].items()}
                self.assertEqual((subjects[active][0], wanted.get("day")), ("father", wednesday.isoformat()))

    def test_from_one_date_to_another(self):
        wednesday, monday = self.next(3), self.next(1, 8)
        old, new = (f"{d.day} {MONTHS[d.month - 1]}" for d in (wednesday, monday))
        for words in (f"change it from {old} to {new}", f"{old} se {new} kar do", f"{new} and 2 people will come"):
            with self.subTest(words):
                self.offered(wednesday, words)
                self.assertEqual(self.slot(), f"{monday}T17:00")

    def test_usual_ways_to_ask_for_a_little_earlier(self):
        wednesday = self.next(3)
        for words, clock in (("thoda pehle ka time bataiye", "16:45"), ("aap thoda pehle ka time de sakte hain?", "16:45"),
                             ("थोड़ा पहले का समय बताइए", "16:45"), ("can she come a bit earlier that day?", "16:45"),
                             ("can we come a little later?", "17:15")):
            with self.subTest(words):
                self.offered(wednesday, words)
                self.assertEqual(self.slot(), f"{wednesday}T{clock}")


class WordTests(unittest.TestCase):
    TODAY = date(2026, 12, 28)

    def days(self, text):
        found = [extract.on_date(t, self.TODAY) for clause in extract._clauses(text) for t in clause.split() if t.startswith(extract.ON)]
        return [day.isoformat() for day in found if day]

    def test_birthdays_and_visits(self):
        for text in ("4 January", "the second of January", "2nd January 50", "she was born on 4 January", "date of birth is January 4",
                     "2 January nineteen fifty", "जन्म 4 जनवरी", "um, it's the 4th of January"):
            self.assertTrue(extract.birthday_like(text), text)
        for text in ("4 January please", "please, 4 January", "that's 4 January", "4 जनवरी जी", "4 january ji"):
            self.assertTrue(extract.birthday_like(text), text)
        for text in ("can we do 4 January", "sorry I meant 4 January for the visit", "move it to 4 January", "I want 4 January not 30 December",
                     "चार जनवरी को दिखाना है"):
            self.assertFalse(extract.birthday_like(text), text)

    def test_ranges_and_changes(self):
        for text in ("4 January to 8 January", "from 4 to 8 January", "January 4 and 5"):
            self.assertEqual(self.days(text), [], text)
        for text in ("move it from the 30th to the 4th of January", "4 January or 5:30 pm", "4 January - 5:30 pm", "4 January and 2 people"):
            self.assertEqual(self.days(text), ["2027-01-04"], text)

    def test_a_first_appointment_is_no_date(self):
        self.assertEqual(self.days("Monday the first appointment please"), [])

    def test_denied(self):
        for text in ("only for my father, not my mother", "sirf papa ke liye, maa ke liye nahi", "it's just for my father not my mother"):
            self.assertTrue(extract.denies(text, "mother"), text)
        for text in ("for my father, not just for my mother", "papa ke liye, sirf maa ke liye nahi"):
            self.assertFalse(extract.denies(text, "mother"), text)

    def test_language(self):
        for text in ("Actually Monday, can you speak Hindi?", "Monday the fourth, in Hindi", "Monday the fourth of January can you speak in Hindi"):
            self.assertEqual(conversation.language_in(text), "hi-IN", text)
        self.assertEqual(conversation.language_in("नहीं सोमवार चार जनवरी को हिनदी में बताइय"), "hi-IN")  # as recognised in a live call
        self.assertEqual(self.days("नहीं सोमवार चार जनवरी को हिनदी में बताइय"), ["2027-01-04"])
        self.assertEqual(self.days("Monday the fourth of January can you speak in Hindi"), ["2027-01-04"])
        for text in ("mujhe aisa doctor chahiye jo Hindi mein baat karein", "मेरी माँ से हिंदी में बात करें",
                     "हिंदी में बता दिया था", "हिंदी में बता चुके हैं आप", "हिंदी में बता दी थी तारीख"):
            self.assertIsNone(conversation.language_in(text), text)


class BirthDateTests(DemoCase):
    """A day for a visit never identifies anyone, and a birthday never moves the visit."""

    def test_a_visit_day_is_no_birth_date(self):
        today = date(2026, 12, 26)
        for words in ("move my appointment to 24 december 2026", "book it for 26 december 2026", "i want to come on 20 december 2026",
                      "अपॉइंटमेंट 24 december 2026 को कर दो", "appointment 24 december 2026 ko badal do"):
            with self.subTest(words):
                self.assertIsNone(hospital_desk.date_of_birth(words, today))
        for words, born in (("24 december 2026", date(2026, 12, 24)), ("she was born on 20 december 2026", date(2026, 12, 20)),
                            ("12 march 1985 and i need an appointment", date(1985, 3, 12))):
            with self.subTest(words):
                self.assertEqual(hospital_desk.date_of_birth(words, today), born)

    def at_the_birth_date(self):
        day = self.next(3)
        self.open_with(day)
        self.say("yes")
        self.say(" ".join(self.phone))
        self.say("yes")
        return day

    def test_at_the_question(self):
        yesterday = self.day(-1)
        for words in (f"Move my appointment to {yesterday.day} {yesterday:%B %Y}", "4 January please"):
            with self.subTest(words):
                day = self.at_the_birth_date()
                self.say(words)
                self.assertIsNone(self.one("SELECT verified_subject FROM hospital_sessions WHERE call_id=%s")[0])
                self.assertEqual(self.db.execute("SELECT count(*) FROM call_events WHERE call_id=%s AND kind='hospital.verification_failed'",
                                                 (self.call,)).fetchone()[0], 0)
                if words.endswith("please"):
                    self.assertIn(f"{day:%A %B %d} at 05:00 PM", self.say(DOB))


class DateTests(unittest.TestCase):
    TODAY = date(2026, 12, 28)

    def day(self, text):
        found = [extract.on_date(token, self.TODAY) for clause in extract._clauses(text) for token in clause.split()
                 if token.startswith(extract.ON)]
        return found[0].isoformat() if found and found[0] else None

    def test_calendar_dates(self):
        for text, day in {
                "Friday the first of January": "2027-01-01", "January 4": "2027-01-04", "Monday 4th January": "2027-01-04",
                "on the 4th of January 2027": "2027-01-04", "30 december": "2026-12-30", "4 जनवरी": "2027-01-04",
                "सोमवार चार जनवरी को": "2027-01-04", "char january": "2027-01-04", "Monday the fourth": "2027-01-04",
                "January the fourth": "2027-01-04", "twenty ninth of December": "2026-12-29"}.items():
            with self.subTest(text):
                self.assertEqual(self.day(text), day)

    def test_english_dates_as_the_hindi_recogniser_writes_them(self):
        """Real output of the local recogniser for an English date with "हिंदी में बताइए" in the same breath."""
        for text, day in {
                "एक्चुअली मनडे द फ़ोर्स ऑफ़ जैन्यवरी हिंदी में बताइए": "2027-01-04",
                "एक्चुअली मनडे द फ़ोर्थ ऑफ़ जैन यू वेवे हिंदी में बताइए": "2027-01-04",
                "एक्चुअली वेनस डे द थर्टी फ़र्स्ट ऑफ़ डिसेंबर हिंदी में बताइए": None,  # the 31st is a Thursday
                "एक्चुअली ट्यूज डे द ट्वेंटी नाइन्सऑफ़ डिसेंबर": "2026-12-29",
                "एक् चूले फ़्राइडे द फ़र्स्ट ऑफ़ जैन यू वेवडी हिंदी में बताइए": "2027-01-01",
                "एक्चुअली ट्यूज डे द फिफ्स ऑफ जैन यूएवी": "2027-01-05",
                "एक्चुअली वेनस डे द सिक्स ऑफ़ जैन यू वेवी": "2027-01-06",
                "एक्चुअली थर्स डे द सेवन फ़र्फ जैन्यवरी": "2027-01-07",
                "सैटरडे द सेकेंड ऑफ़ जैन्य वरी": "2027-01-02",
                "वेनस डे द सर्डियस ऑफ़ डिसेंबर": "2026-12-30"}.items():
            with self.subTest(text):
                self.assertEqual(self.day(text), day)
        self.assertEqual(conversation.language_in("एक्चुअली मनडे द फ़ोर्स ऑफ़ जैन्यवरी हिंदी में बताइए"), "hi-IN")

    def test_rougher_spellings_of_the_demo_correction(self):
        """Also real output, for faster, slower and noisier speech."""
        for text in ("नहीं सोमवार चार जन वरी को हिनदी में बताएये", "नहीं सोमवार चार जन वरी को हिनदी में बताइ", "नहीं सोमवार चार जनवरी को हिनदी में बताईय",
                     "एक्चुअली मोंडे थे फोर्स ऑफ जन व हिंदी में बताइए", "एक्चुअली मन डे द फ़ोर्स ऑ़ जै यूवरवे हिंदी में बताइए",
                     "एक्चुअली मनड डे द फ़ोर्स ऑफ जैन्यू वे वे हिंदी में बताए", "एक्चुअली मोंड्य थे फोर्थ ऑफ जन हिदी में बताइए",
                     "एक्शुबलई मन डे द फ़ोर्स ऑफ़ जैन्युवर वे हिंदी में बताइए", "नहीं सोमवार चार जनवरी को हिनंददी में बताइय",
                     "नहीं सोमवार चार जनवरी को हिंदी में बताएए", "नहीं सोमवार चार जन वरी को हिनदी में बताइे"):
            with self.subTest(text):
                self.assertEqual((self.day(text), conversation.language_in(text)), ("2027-01-04", "hi-IN"))
        self.assertIsNone(self.day("एक्चुअली ट्यूज डे द फ़ोर्स ऑफ जन व"))  # the 4th is no Tuesday
        for text in ("डॉक्टर हिंदी में बताएंगे", "डॉक्टर ने हिंदी में बताया"):
            self.assertIsNone(conversation.language_in(text), text)

    def test_an_unsure_ordinal_is_never_guessed(self):
        """ "फ़ोर थ" is the fourth or the fourteenth. Only a weekday can settle it."""
        for text in ("फ़ोर थ ऑफ जैनुअरी", "सेवेन थ ऑफ जैनुअरी", "सेवा जैनुअरी", "सेवा january", "सेवाएं जनवरी"):
            with self.subTest(text):
                self.assertIsNone(self.day(text))
        self.assertEqual(self.day("मनडे द फ़ोर थ ऑफ जैनुअरी"), "2027-01-04")
        self.assertIsNone(self.day("थर्स डे द फ़ोर थ ऑफ जैनुअरी"))  # the 14th is a Thursday, but 4 was heard: ask
        self.assertEqual(self.day("सेवन जैनुअरी"), "2027-01-07")

    def test_two_weekdays_that_disagree_are_asked_about(self):
        for text in ("Monday 4 January Tuesday", "सोमवार 4 जनवरी मंगलवार"):
            with self.subTest(text):
                self.assertIsNone(self.day(text))
        self.assertEqual(self.day("Monday 4 January Monday"), "2027-01-04")
        self.assertEqual(self.day("4 January Monday 5 pm"), "2027-01-04")

    def test_a_caller_word_that_looks_like_our_own_mark(self):
        for word in ("ondate", "ondates", "ondate2027", "ondate20271304x0"):
            with self.subTest(word):
                self.assertIsNone(extract.on_date(word, self.TODAY))

    def test_words_like_a_loan_date_stay_words(self):
        for text in ("डॉक्टर जैन को दिखाना है", "सिक्स महीने से दर्द है", "मेरा नाम जैन है"):
            with self.subTest(text):
                self.assertIsNone(self.day(text))

    def test_dates_that_are_no_wish(self):
        for text in ("Tuesday 4 January", "31 February", "2 April 1985", "2 April", "4 January 2026", "4th", "4 tarikh"):
            with self.subTest(text):
                self.assertIsNone(self.day(text))


class LanguageTests(unittest.TestCase):
    def test_a_request_inside_a_longer_turn(self):
        for text, target in {
                "Actually, Monday. Hindi mein bataiye.": "hi-IN", "make it Monday, and please speak in Hindi": "hi-IN",
                "सोमवार को। हिंदी में बताइए।": "hi-IN", "Monday please. Can we do this in English?": "en-IN",
                "Hindi mein bataiye": "hi-IN"}.items():
            with self.subTest(text):
                self.assertEqual(conversation.language_in(text), target)

    def test_words_that_only_name_a_language(self):
        for text in ("my mother speaks Hindi", "does the doctor speak Hindi", "I don't want to speak in Hindi",
                     "Hindi", "Monday, English", "is the form in Hindi or English?", "don't speak in Hindi",
                     "eye appointment for my mother please, Hindi bolti hai", "Can I get the forms in Hindi?", "Could you not speak in Hindi please",
                     "वह बूढ़ी हैं, हिंदी बोलती हैं", "Can you send the prescription in Hindi, on Monday", "is the doctor able to speak in Hindi"):
            with self.subTest(text):
                self.assertIsNone(conversation.language_in(text))


class PartTests(unittest.TestCase):
    def test_the_plan_reads_the_request_so_far(self):
        said = planner.message("offer", {"goal": "book", "relation": "mother", "preferences": {
            "department": {"value": "ophthalmology", "source_turn": 1}, "day": {"value": "2026-12-30", "source_turn": 1},
            "period": {"value": "any", "source_turn": 1}, "after_local": {"value": "17:00", "source_turn": 1}}}, "hmm")
        self.assertIn("CALL: goal=book relation=mother clinic=ophthalmology day=2026-12-30 after=17:00\n", said)

    def test_the_question_is_found_beside_the_request(self):
        self.assertEqual(planner.parts("I need an eye appointment for my mother after five on Friday. Is parking free?"),
                         ["is parking free"])


if __name__ == "__main__":
    unittest.main()
