import os
from uuid import uuid4

import jwt

from hindi import localize, normalize_turn
from safety import screening_text
from test_escalation import ReceptionApiCase


class HindiTests(ReceptionApiCase):
    def setUp(self):
        super().setUp()
        self.db.execute("UPDATE calls SET language='hi-IN' WHERE id=%s",(self.call,))

    def test_language_is_bound_to_patient_room_and_persisted(self):
        for query, expected in [("", "en-IN"),("?language=hi-IN","hi-IN")]:
            response=self.client.post("/api/calls"+query)
            response.raise_for_status()
            claims=jwt.decode(response.json()["token"],os.environ["LIVEKIT_API_SECRET"],algorithms=["HS256"])
            self.assertEqual(claims["metadata"],expected)
            self.assertEqual(self.db.execute("SELECT language FROM calls WHERE id=%s",
                (claims["video"]["room"],)).fetchone(), (expected,))
        self.assertEqual(self.client.post("/api/calls?language=xx").status_code,422)

    def test_hindi_intake_and_confirmed_booking(self):
        self.assertIn("अपना नाम बताइए",self.turn("मैं नई मरीज हूँ।"))
        self.assertIn("रेफरल",self.turn("मेरा नाम रीमा है।"))
        self.assertIn("सहायता चाहिए",self.turn("पहली सलाह"))
        self.assertIn("रीमा",self.turn("नहीं"))
        self.assertIn("पंजीकरण पूरा",self.turn("जी हाँ, पुष्टि करें!"))
        self.intent.return_value="book"
        self.assertIn("भारतीय समय",self.turn("अगला अपॉइंटमेंट बुक करें।"))
        key=uuid4()
        reply=self.turn("हाँ, confirm।",key)
        self.assertRegex(reply,r"बुकिंग संदर्भ है V-[A-F0-9]{10}")
        self.assertEqual(reply,self.turn("हाँ, confirm।",key))
        self.assertEqual(self.db.execute("SELECT count(*) FROM bookings WHERE call_id=%s",(self.call,)).fetchone(),(1,))

    def test_safety_precedes_confirmation_and_human_request(self):
        for phrase in ["हां कन्फर्म लेकिन मेरे सीने में दर्द है","मुझे डर लग रहा है",
                       "स्टाफ से बात कराएँ, I have chest pain","सीने में दर्द नहीं है लेकिन साँस नहीं आ रही"]:
            with self.subTest(phrase=phrase):
                self.assertEqual(normalize_turn(phrase),"urgent")
        self.assertNotEqual(normalize_turn("सीने में दर्द नहीं है"),"urgent")
        self.intent.return_value="book"
        self.turn("अगला अपॉइंटमेंट बुक करें")
        self.assertIn("कर्मचारी",self.turn("पुष्टि करें, मुझे साँस नहीं आ रही"))
        self.assertEqual(self.packet()["urgency"],"Urgent")
        self.assertEqual(self.turn("पुष्टि करें"),"")
        self.assertIsNone(self.db.execute("SELECT ref FROM bookings WHERE call_id=%s",(self.call,)).fetchone())

    def test_native_digits_and_names(self):
        self.assertEqual(screening_text(normalize_turn("मेरा मरीज नंबर है पाँच तीन एक सात और मेरा कोड है १२३४५६")), "")
        self.assertEqual(normalize_turn("१२३ चार पाँच छह सात आठ नौ"),"123 4 5 6 7 8 9")
        self.assertEqual(normalize_turn("मेरा नाम प्रिया है"),"call me प्रिया")
        self.assertNotEqual(normalize_turn("पुष्टि मत करें"),"yes confirm")
        self.assertEqual(normalize_turn("पुष्टी करें।"),"yes confirm")
        self.assertEqual(normalize_turn("पुष्टि करे।"),"yes confirm")
        self.assertNotEqual(normalize_turn("पुष्टि न करे।"),"yes confirm")
        self.assertNotEqual(normalize_turn("पुष्टी नहीं करें"),"yes confirm")
        self.assertEqual(normalize_turn("मैं एक नई मरीज़ हूँ।"),"new patient")

    def test_unclear_confirmation_requires_clarification(self):
        self.intent.return_value="book"
        self.turn("मुझे एक अपॉइंटमेंट बुक करना है")
        self.assertIn("हाँ पुष्टि करें",self.turn("शायद"))
        self.assertIsNone(self.db.execute("SELECT ref FROM bookings WHERE call_id=%s",(self.call,)).fetchone())
        self.assertIn("पुष्टि हो गई",self.turn("हाँ पुष्टि करें"))

    def test_translated_schedule_preserves_time_and_reference(self):
        result=localize("Your appointment has been rescheduled to Friday December 11 at 02:00 PM India time. Your reference is V-ABC123.")
        for literal in ["शुक्रवार","11 दिसंबर","अपराह्न 02:00","V-ABC123"]:
            self.assertIn(literal,result)
