import os
import re
import unittest
from datetime import date
from uuid import uuid4

import hospital_desk
from test_hospital_link import SERVICE, ConnectedCase


def say_digits(number):
    words = "zero one two three four five six seven eight nine".split()
    return " ".join(words[int(d)] for d in number)


class ParsingTests(unittest.TestCase):
    def test_mobile_numbers_as_people_say_them(self):
        self.assertEqual(hospital_desk.phone_number("nine eight seven six five four three two one zero"), "9876543210")
        self.assertEqual(hospital_desk.phone_number("98765 43210"), "9876543210")
        self.assertEqual(hospital_desk.phone_number("plus 91 98765 43210"), "9876543210")
        self.assertEqual(hospital_desk.phone_number("nine eight double seven six five four three two one"), "9877654321")
        self.assertIsNone(hospital_desk.phone_number("nine eight seven"))
        self.assertIsNone(hospital_desk.phone_number("1234567890"))  # Indian mobiles start with 6 to 9

    def test_dates_of_birth_as_people_say_them(self):
        born = date(1985, 3, 12)
        for said in ("12 march 1985", "12th of march 1985", "march 12th 1985", "12 3 1985", "12031985",
                     "my date of birth is 12 march 1985", "12 मार्च 1985"):
            self.assertEqual(hospital_desk.date_of_birth(said), born, said)
        self.assertIsNone(hospital_desk.date_of_birth("31 february 1985"))
        self.assertIsNone(hospital_desk.date_of_birth("12 march 2090"))
        self.assertIsNone(hospital_desk.date_of_birth("i don't remember"))

    def test_names(self):
        self.assertEqual(hospital_desk.full_name("my name is meera joshi"), "Meera Joshi")
        self.assertEqual(hospital_desk.full_name("call me मीरा जोशी"), "मीरा जोशी")
        self.assertIsNone(hospital_desk.full_name("i want to book an appointment for tomorrow"))
        family = [{"id": 1, "first_name": "Asha"}, {"id": 2, "first_name": "Rohan"}, {"id": 3, "first_name": "Kavita"}]
        self.assertEqual(hospital_desk.match_name("rohan", family), 2)
        self.assertEqual(hospital_desk.match_name("रोहन", family), 2)
        self.assertEqual(hospital_desk.match_name("it is for आशा", family), 1)
        self.assertEqual(hospital_desk.match_name("कविता", family), 3)
        self.assertIsNone(hospital_desk.match_name("vikram", family))

    def test_directions_are_not_account_requests(self):
        self.assertIsNone(hospital_desk.purpose_of("where do i pay my bill"))
        self.assertEqual(hospital_desk.purpose_of("bill status"), "bill")
        self.assertEqual(hospital_desk.purpose_of("i want to reschedule my appointment"), "reschedule")


class VoiceJourneyTests(ConnectedCase):
    def turn_full(self, text):
        response = self.client.post("/internal/turn", headers=SERVICE,
                                    json={"call_id": self.call, "turn_id": str(uuid4()), "text": text})
        response.raise_for_status()
        return response.json()

    def known_caller(self, phone=None, name="Asha Verma", born="1985-04-02"):
        phone = phone or "98" + str(uuid4().int)[:8]
        return self.hospital.register(name, born, phone), phone

    def identify(self, phone, born="2 april 1985", ask="I want to book an appointment"):
        asked = self.turn_full(ask)
        self.assertTrue(asked["reply"].endswith(hospital_desk.ASK_PHONE), asked["reply"])
        self.assertTrue(asked["awaiting_digits"])
        heard = self.turn(say_digits(phone))
        self.assertEqual(heard, f"I heard {hospital_desk.grouped(phone)}. Is that right?")
        return self.turn("yes")

    def test_a_known_caller_books_with_mobile_and_date_of_birth(self):
        patient, phone = self.known_caller()
        self.new_call(patient=False)
        self.assertEqual(self.identify(phone), "Thank you. What is the patient's date of birth?")
        offer = self.turn("2nd April 1985")
        self.assertTrue(offer.startswith("Thank you, Asha. General Medicine with Dr Anil Rao has an appointment on"), offer)
        self.assertIn("Your General Medicine appointment is confirmed.", self.turn("yes please"))
        self.assertEqual([a["source"] for a in self.hospital.appointments.values() if a["patient_id"] == patient],
                         ["voice reception"])

    def test_a_wrong_date_of_birth_three_times_goes_to_staff(self):
        _, phone = self.known_caller()
        self.new_call(patient=False)
        self.identify(phone)
        self.assertIn("does not match our records", self.turn("5 may 1990"))
        self.assertIn("does not match our records", self.turn("6 may 1990"))
        self.assertIn("I could not verify the patient.", self.turn("7 may 1990"))
        self.assertEqual(self.db.execute("SELECT reason FROM handoffs WHERE call_id=%s", (self.call,)).fetchone()[0],
                         "Patient verification failed")
        self.assertIsNone(self.db.execute("SELECT his_patient FROM calls WHERE id=%s", (self.call,)).fetchone()[0])

    def test_a_family_number_asks_who_without_reading_names(self):
        _, phone = self.known_caller()
        rohan = self.hospital.register("Rohan Verma", "2012-09-30", phone)
        self.new_call(patient=False)
        who = self.identify(phone)
        self.assertEqual(who, "There is more than one patient on this number. Who is the appointment for? "
                              "Please say the patient's first name.")
        self.assertNotIn("Asha", who)
        self.assertEqual(self.turn("Rohan"), "Thank you. What is the patient's date of birth?")
        self.assertIn("has an appointment on", self.turn("30 september 2012"))
        self.assertEqual(self.db.execute("SELECT his_patient FROM calls WHERE id=%s", (self.call,)).fetchone()[0], rohan)

    def test_a_new_patient_is_registered_by_voice(self):
        self.new_call(patient=False)
        phone = "97" + str(uuid4().int)[:8]
        found = self.identify(phone)
        self.assertEqual(found, "I could not find a patient record with that number. I can register the patient now. "
                                "What is the patient's full name?")
        self.assertEqual(self.turn("my name is meera joshi"), "I have the name as Meera Joshi. Is that right?")
        self.assertEqual(self.turn("yes"), "What is the patient's date of birth?")
        offer = self.turn("14 august 1992")
        registered = next(p for p in self.hospital.patients.values() if p["phone"] == phone)
        self.assertEqual((registered["full_name"], registered["registered_via"]), ("Meera Joshi", "voice reception"))
        self.assertTrue(offer.startswith(f"The patient is now registered. The patient number is {' '.join(registered['mrn'])}. "
                                         "It has been sent to your phone. General Medicine with"), offer)

    def test_checking_and_moving_an_appointment(self):
        patient, phone = self.known_caller()
        slot = next(s for s in self.hospital.slots.values() if s["status"] == "open" and s["doctor_id"] == 3)
        appointment = self.hospital.make(slot["id"], patient, "new", "front desk", None)
        hospital_link_step()
        self.new_call(patient=False)
        self.identify(phone, ask="when is my appointment")
        told = self.turn("2 april 1985")
        self.assertTrue(told.startswith("Thank you, Asha. Your next appointment is with Dr Neha Shah, Ophthalmology, on"), told)
        offer = self.turn("I want to reschedule my appointment")
        self.assertIn("Dr Neha Shah can see you on", offer)
        moved = self.turn("yes")
        self.assertTrue(moved.startswith("Your appointment is moved to"), moved)
        self.assertNotEqual(self.hospital.appointments[appointment]["slot_id"], slot["id"])
        self.assertEqual(self.hospital.slots[slot["id"]]["status"], "open")

    def test_cancelling_needs_the_code_sent_to_the_phone_on_record(self):
        patient, phone = self.known_caller()
        slot = next(s for s in self.hospital.slots.values() if s["status"] == "open" and s["doctor_id"] == 1)
        appointment = self.hospital.make(slot["id"], patient, "new", "front desk", None)
        hospital_link_step()
        self.new_call(patient=False)
        self.identify(phone, ask="cancel my appointment")
        sent = self.turn_full("2 april 1985")
        self.assertIn("I have sent a six digit code", sent["reply"])
        self.assertTrue(sent["awaiting_digits"])
        code = re.search(r"\d{6}", self.hospital.messages[-1]["body"])[0]
        self.assertIn("That code does not match.", self.turn("one two three"))
        self.assertTrue(self.turn(say_digits(code)).startswith("Shall I cancel your appointment with Dr Anil Rao on"))
        self.assertEqual(self.turn("yes"), "Your appointment is cancelled. A text message confirms it.")
        self.assertEqual(self.hospital.appointments[appointment]["status"], "cancelled")

    def test_bill_status_needs_the_code_too(self):
        _, phone = self.known_caller()
        self.new_call(patient=False)
        self.identify(phone, ask="bill status")
        self.assertIn("six digit code", self.turn("2 april 1985"))
        code = re.search(r"\d{6}", self.hospital.messages[-1]["body"])[0]
        self.assertEqual(self.turn(code), "I could not find a visit in the last 60 days.")

    def test_a_hindi_caller_is_identified_and_booked_in_hindi(self):
        patient, phone = self.known_caller()
        self.new_call("hi-IN", patient=False)
        asked = self.turn("मुझे कल आँखों के डॉक्टर को दिखाना है")
        self.assertEqual(asked, "अस्पताल में दर्ज मोबाइल नंबर क्या है? कृपया एक-एक अंक करके बोलें।")
        heard = self.turn(" ".join("शून्य एक दो तीन चार पांच छह सात आठ नौ".split()[int(d)] for d in phone))
        self.assertTrue(heard.startswith("मैंने ") and heard.endswith("सुना। क्या यह सही है?"), heard)
        self.assertEqual(self.turn("हाँ"), "धन्यवाद। मरीज की जन्म तिथि क्या है?")
        offer = self.turn("2 अप्रैल 1985")
        self.assertTrue(offer.startswith("धन्यवाद, Asha।"), offer)
        self.assertIn("नेत्र रोग विभाग", offer)
        self.assertNotIn("पुष्टि नहीं हो सकी", offer)


def hospital_link_step():
    import hospital_link
    hospital_link.step()


if __name__ == "__main__":
    unittest.main()
