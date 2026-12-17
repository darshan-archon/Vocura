"""Replay both patient journeys with PostgreSQL and the local model in a disposable schema."""
import os
import re
import unittest
from uuid import uuid4

from main import booking_intent
from test_escalation import ReceptionApiCase


class Replay(ReceptionApiCase):
    def journey(self, hi):
        self.intent.side_effect = booking_intent
        auth = (os.environ["RECEPTION_LOGIN"], os.environ["RECEPTION_PASSWORD"])
        lang = "hi-IN" if hi else "en-IN"

        def new_call():
            self.call = uuid4()
            self.db.execute("INSERT INTO calls(id, language) VALUES (%s,%s)", (self.call, lang))

        def speak(en, hindi, english_check, hindi_check):
            reply = self.turn(hindi if hi else en)
            self.assertIn(hindi_check if hi else english_check, reply)
            return reply

        def verify(ref, scope, en, hindi):
            new_call()
            response = self.client.post("/api/staff/access", auth=auth, json=dict(
                reference=ref, scope=scope, actor="patient", identity_record=self.reviewed_identity(ref, "replay-" + draft)))
            response.raise_for_status()
            grant = response.json()
            speak(en, hindi, "one digit at a time", "अलग बोलें")
            reply = self.turn(f"{grant['patient']} {grant['code']}")
            return reply

        new_call()
        first = speak("I am a new patient", "मैं नया मरीज हूँ", "tell me your name", "अपना नाम बताइए")
        draft = re.search(r"D-\d+", first)[0]
        speak("Call me Rima", "मेरा नाम रीमा है", "referral", "रेफरल")
        speak("First consultation", "पहली सलाह", "yes or no", "नहीं कहें")
        reply = verify(draft, "intake", "Resume my intake", "मेरा पंजीकरण जारी रखें")
        self.assertIn("नहीं कहें" if hi else "yes or no", reply)
        speak("No", "नहीं", "or cancel", "रद्द करें")
        speak("Confirm", "पुष्टि करे।", "Registration complete", "पंजीकरण पूरा")
        speak("Book the next available appointment", "अगला अपॉइंटमेंट बुक करें", "confirm to book", "इसे बुक")
        booked = speak("Confirm", "पुष्टि करें", "Your reference", "बुकिंग संदर्भ")
        ref = re.search(r"V-[0-9A-F]{10}", booked)[0]
        self.db.execute("""WITH s AS (INSERT INTO slots VALUES (
          (now() AT TIME ZONE 'Asia/Kolkata')::date + time '19:00' + nextval('events_seq_seq') * interval '1 second'
          ) RETURNING starts) UPDATE bookings SET starts=s.starts FROM s WHERE ref=%s""", (ref,))
        reply = verify(ref, "visit", "Check me in", "मेरा चेक इन करें")
        self.assertIn("चेक इन करने के लिए" if hi else "confirm to check in", reply)
        speak("Confirm", "पुष्टी करें", "checked in", "चेक इन हो गया")
        speak("What is my queue position?", "मेरे आगे कितने मरीज हैं", "ahead of you", "आपसे आगे")
        url = f"/api/staff/visits/{ref}"
        for status in ("In progress", "Completed"):
            self.client.post(url + "/status", auth=auth, json={"status": status}).raise_for_status()
        reply = verify(ref, "visit", "Follow up on my visit", "फॉलो अप")
        self.assertIn("प्रशासनिक सहायता" if hi else "request a callback", reply)
        speak("Request a call back", "मुझे वापस फोन करें", "with reception", "अनुरोध रिसेप्शन को मिल गया")
        self.client.post(url + "/callback/close", auth=auth,json={"outcome":"Reached patient"}).raise_for_status()
        for kind, status in (("billing","Settled"), ("report","Ready for collection")):
            self.client.post(url + "/records", auth=auth, json=dict(kind=kind,status=status)).raise_for_status()
        reply = verify(ref, "status", "What is my bill status?", "मेरे बिल की स्थिति क्या है")
        self.assertIn("भुगतान हो चुका" if hi else "Settled", reply)
        speak("Where is my report?", "मेरी रिपोर्ट कहाँ है", "Ready for collection", "लेने के लिए तैयार")

    def test_hindi(self):
        self.journey(True)

    def test_english(self):
        self.journey(False)


if __name__ == "__main__":
    unittest.main(verbosity=2)
