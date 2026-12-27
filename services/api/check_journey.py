"""Many ways to answer each question of a booking, without the model (it says "other"). Prints what differs from what is expected."""
from unittest.mock import patch
import main, fewer_alarms
from test_real_calls import RealCallCase

YES = """yes|yes confirm|yes please|yes book it|yes, please book it|confirm|yes that's fine|yes that works|okay book it|go ahead and book it|please confirm it|sure, book it|yes confirm it please
हाँ|हाँ पुष्टि करें|हा पुष्टि करें|हा पुष्टि कर|पुष्टि करें|पुष्टी करे|जी हाँ पुष्टि करें|हाँ पक्का करें|हा पक्का करे|हाँ बुक करें|हा बुक करें|हाँ कन्फर्म|हाँ कन्फ़र्म|हाँ कॉन्फ्रम|हाँ बुक कर दीजिए|हाँ यही ठीक है|जी हाँ बुक कर दो
haan|haan confirm|haan book kar do|haan pakka karo|ji haan confirm kar dijiye|haan theek hai book karo"""
NOT = """no|not yet|wait|maybe|I don't know|I think so|is that the only time|yes but a bit later|yes but with another doctor|yes, is parking free?|not this one|no don't book it|let me ask my wife|what was that|hmm|okay but on Tuesday|confirm what|who is the doctor|don't confirm
नहीं|अभी नहीं|रुकिए|शायद|पता नहीं|कोई और समय|हाँ लेकिन शाम को|नहीं बुक मत करो|बुक मत करना|पुष्टि मत करो|पुष्टि नहीं|कुछ ठीक करे|हा कुछ ठीक करे|क्या बुक करें|पुष्टिक|कुछ नहीं करे|पत्नी से पूछकर बताता हूँ|थाा|हाँ रुको|हाँ सुनिए|किसकी पुष्टि
nahi|abhi nahi|ruko|shayad|mat karo|book mat karo|haan par shaam ko|haan lekin doosra doctor|kya|kuch nahi|confirm nahi karna"""
DAY = {"tomorrow": 1, "the day after tomorrow": 2, "कल": 1, "परसों": 2, "kal": 1, "parson": 2, "kal subah": 1, "tomorrow morning please": 1, "can we do tomorrow": 1, "कल सुबह": 1, "कल का देखिए": 1, "कल का कोई समय": 1}
CHANGE = """I want to change my appointment|I need to reschedule|Can I move my appointment to another day|I can't come on that day, please change it|My appointment needs to be moved|I have to shift my appointment|please postpone my appointment|I would like a different date for my appointment|Can you change the time of my appointment
मुझे अपॉइंटमेंट बदलना है|मुझे अपना अपॉइंटमेंट आगे बढ़ाना है|मेरा अपॉइंटमेंट दूसरे दिन कर दीजिए|अपॉइंटमेंट की तारीख बदलनी है|मुझे अपॉइंटमेंट का समय बदलना है|मुझे अपना अपॉइंटमेंट चेंज करना है|अपॉइंटमेंट शिफ्ट करना है
mujhe appointment badalna hai|appointment change karna hai|appointment aage badhana hai|appointment ki date change karni hai|mera appointment shift kar do|appointment reschedule karna hai"""
CANCEL = """I want to cancel my appointment|please cancel my appointment|I need to cancel my booking|Can you cancel my appointment|I won't be able to come, cancel it please|cancel my visit
मुझे अपॉइंटमेंट रद्द करना है|मेरा अपॉइंटमेंट कैंसल कर दीजिए|अपॉइंटमेंट कैंसिल करना है|मुझे अपना अपॉइंटमेंट कैंसल करना है|mera appointment cancel kar do|appointment cancel karna hai|mujhe appointment radd karna hai"""
START = """I want to book an appointment|I'd like to see a doctor|Can I get an appointment|I need to see a doctor|book me an appointment please|I want to make an appointment|I need a doctor's appointment|Can I book a visit|I would like to schedule an appointment|I want to meet a doctor
मुझे अपॉइंटमेंट बुक करना है|मुझे डॉक्टर को दिखाना है|मुझे अपॉइंटमेंट चाहिए|मुझे डॉक्टर से मिलना है|एक अपॉइंटमेंट बुक कर दीजिए|डॉक्टर का नंबर लगाना है|मुझे अपॉइंटमेंट लेना है|अपॉइंटमेंट लगा दीजिए
mujhe appointment chahiye|doctor ko dikhana hai|appointment book karna hai|mujhe doctor se milna hai|appointment lena hai|doctor ka number lagana hai"""
split = lambda s: [t for line in s.split("\n") for t in line.split("|")]


class Case(RealCallCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(fewer_alarms, "ON", True))

    def end(self): self.db.execute("UPDATE calls SET closed_at=now() WHERE id=%s", (self.call,))
    def staff(self): return self.db.execute("SELECT reason FROM handoffs WHERE call_id=%s", (self.call,)).fetchone()

    def answers(self, texts, books):
        for text in texts:
            self.eyes(); self.say("the earliest")
            before = len(self.made())
            reply = self.say(text); made = len(self.made()) - before
            if bool(made) != books or self.staff() or "not follow" in reply:
                print("OFFER", "BOOKED!!" if made and not books else "", self.staff() or "", text, "->", reply[:130])
            for slot in self.made(): slot["status"] = "open"
            self.db.execute("UPDATE bookings SET starts=NULL,cancelled_at=now() WHERE call_id=%s", (self.call,))
            self.end()

    def purpose(self, texts, wanted):
        for text in texts:
            self.begin("hi-IN" if text[0] > "z" else "en-IN")
            reply = self.say(text)
            row = self.one("SELECT purpose FROM hospital_sessions WHERE call_id=%s")
            if not row or row[0] != wanted or self.staff():
                print(wanted.upper(), row, self.staff() or "", text, "->", reply[:130])
            self.end()


class Yes(Case):
    def test_x(self): self.answers(split(YES), True)
class No(Case):
    def test_x(self): self.answers(split(NOT), False)
class Purpose(Case):
    def test_x(self):
        self.purpose(split(CHANGE), "reschedule"); self.purpose(split(CANCEL), "cancel")
class Start(Case):
    def test_x(self):
        self.purpose(split(START), "book")
        for text, ahead in DAY.items():
            self.eyes(); reply = self.say(text); day = self.day(ahead)
            if f"{day:%B %d}" not in reply: print("DAY", text, day, "->", reply[:150])
            self.end()
