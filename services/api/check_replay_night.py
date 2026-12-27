"""The night calls of 27 December again, sentence by sentence, on the new code and with the real local model. Printed, not judged.
"~" before a sentence: it cut in. @phone / @born / @yes: invented details."""
import os, time
from unittest.mock import patch
import main, fewer_alarms
from test_demo_call import DemoCase
from test_reception_event import DOB
REAL, PLAN = main.booking_intent, main.EVENT_DESK.plan
CALLS = """en|Mother|~I'm a new patient. I need an eye appointment
hi|मुझे अपना|~्पॉइंटमेंट बदलना है
hi|मुझे अपना अप्पॉइंटमेंट बदलना है|@phone|हाँ|@born
hi|@eyes|नेत्र रोग विभाग|डॉक्टर् नेहा शाह|पहला डॉक्टर|पहला समय पर स्लॉट है बुक कर|हा पुष्टि करें|धन्यवाद|नहीं|नहीं सब हो चुका है
hi|@eyes|हदी रोग विभाग|हड्डी रोग विभाग|दूसरा डॉक्टर्|सबसे पहले उपलब्ध|पुष्टिक|~कुछ नहीं करे|~पुष्टि करें|पुष्टी करे
hi|@eyes|हड्डे रोग विभाग
hi|@eyes|~अड्डी रोग हु बाग|सबसे पहले उपलब्ध|~हा कुछ ठीक करे|~हाँ पुष्टि करें|हाँ पुष्टि करें
en|I want to know about the hospital information.|Where is the help desk?|When is the help descope?|I had lost my photo ID.|~Where can I find it?|Where can I hand over my...|~valuables
en|Is there any changing room nearby? I have to change my row|~dress|Where are the changing rooms?|I would like to give my blood sample. Where is the sample collection counter?|When will the sample collection, a home sample collection be available?|X room|~departments,|Where is the blood bunk?
en|Where is the blood blank?|Where can I find the blood bank in your hospital?|~so that I can donate
en|I'm an admitted patient.|~Can I join a general world?|I am an admitted patient. Can I know?|~where to apply for general reward|~Provide me a general what|~wand
en|What types of rooms are available for admitted patients, where can I check the prices and bed availability?|Can someone stay overnight with an admitted patient? Where can they get a pass?|After the doctor approves discharge, how long does it take, usually, to leave the hospital?|I lost my recipe, can I get another copy?|Can you print my recipe?|Does the hospital accept my A.O.?|~Does the hospital accept my Government Health Scheme card? Where can I check?
en|I want to make a complaint.|To whom can I complain about the hospital services?|I would like to give a feedback.|Can I consult a doctor over a video call?
en|After checking, how will I know where it's my turn?|after check-in.|~How will I know it's when is my turn?|Are the outpatient clinics, pharmacy and emergency services open on national holidays?
en|Farther outpatient clinics pharmacy and emergency services open on national of learnings.
hi|हेलपेस कहाँ है और कितने बजे तक खुला रहता है|~और कितने बजे तक खु रहता|हेल्प डेस्क|~कहाँ है|~है
hi|मेरा कुछ सामान अस्पताल में खू गया है मैं कहाँ पूछ और|~और उसे लेने के लिए क्या लाना होगा|मेरा कुछ सामान अस्पताल में खो गया|~मैं कहाँ पूछूँ और उसे लेने के लिए क्या लाना होगा
hi|क्या मैं अस्पताल में अपना छोटा|~बाक कहीं रख सकती हूँ|क्या बच्चे तोो बच्चे को दूध पिलाने के और उसके कपड़े बदलने के लिए कोई अलग कमरा है
hi|सेैपल देने के लिए|~काउंटर कहाँ है और कब खुलता है|सैमपल देने का काउंटर कहा है|सा देने का काउन्टर कहाँ है तो कब खुलेगा|क्या आप घर से ब्लड सैमपल लेते हैं|~उसका समय और चार्ज क्या है|एस और अड्रसंड कहा होता है|क्या डॉक्टर्र की|~पक्षी चाहिए
hi|एस र और अल्ट्रासाउंड कहा होते है|क्या बऱ्ती मरीज के साथ रात में कोई रुक सकता है|~पास कहाँ मिलेगा
hi|मुझे रिफंड के लिए कहाँ जाना होगा और क्या साथ लाना होगा|मेरी बेल की रसीद खो गई|~क्या मुझे उसकी दूसरी कॉपी मिल सकती है|क्या आपका अस्पताल सरकारी और स्वास्थ्य योजना का कार्ड स्वीकार करता है|~मुझे कहाँ पूछना चाहिए|मुझे अपने मेडिकल रिकॉर्ड के कॉपी चाहिए उसके लिए|~क्या करना होगा
hi|क्या मुझे|~फ़ोन पर मेडिकल लॉ सर्टिफ़िकेट दे सकते हैं|मुझे अस्पताल की सेवा के बारे में|~शिकायत करनी है मैं किससे बात करूँ|मुझे अस्पताल की सेवा के बारे में शिकायत करनी है|~मै किससे बात करू
hi|क्या मै डॉक्टर् से|~वीडियो कॉल पर बात कर सकती हूँ|क्या मैं डॉक्टर् से वीडियो कॉल पर परमारश ले सकती हूं
hi|ा|~चेक इन करने के बाद मुझे कैसे पता चलेगा कि मेरी बा मेरी बारे में कब होगी|चेक इन करने के बाद मुझे कैसे पता चलेगा कि मेरी बारी कम है
hi|क्या राष्ट्रीय छुट्टी के तें अः|~ओपड और फारमासी और|~एमरजेन्सी खुले रहते हैं
hi|क्या मैं वॉ्ड या क्लीनिक में फोटो और विडियो ले सकती हूँ|क्या मैं वड में""".split("\n")

class Night(DemoCase):
    def run_calls(self, calls):
        self.enterContext(patch.object(fewer_alarms, "ON", True))
        for line in calls:
            language, *turns = line.split("|")
            with patch.object(main, "booking_intent", return_value="other"):
                self.begin("hi-IN" if language == "hi" else "en-IN")
                if turns[0] == "@eyes":
                    turns = turns[1:]
                    for said in ("I need an appointment", " ".join(self.phone), "yes", DOB): self.say(said)
            print("\n=====", language, flush=True)
            with patch.object(main, "booking_intent", REAL), patch.object(main.EVENT_DESK, "plan", PLAN):
                for said in turns:
                    cut = said[0] == "~"; said = said.lstrip("~")
                    text = {"@phone": " ".join(self.phone), "@born": DOB}.get(said, said)
                    at = time.monotonic()
                    try: reply = self.say(text, interrupted=cut) if cut else self.say(text)
                    except Exception as e: reply = f"!!! {type(e).__name__} {e}"[:200]
                    staff = self.db.execute("SELECT reason FROM handoffs WHERE call_id=%s", (self.call,)).fetchone()
                    print(f"{time.monotonic()-at:4.1f}s C: {'~' if cut else ''}{said}\n      V: {reply}" + (f"   [STAFF: {staff[0]}]" if staff else ""), flush=True)
            self.db.execute("UPDATE calls SET closed_at=now() WHERE id=%s", (self.call,))
    def test_a(self): self.run_calls(CALLS[:14])
class Night2(Night):
    def test_a(self): self.run_calls(CALLS[14:])


WAKE = """en|I lost my wallet.|Where can I find it?|Can you print my receipt?|Can the blood test be done at my house?|Are the outpatient clinics, pharmacy and emergency services open on national holidays?
hi|मेरा कुछ सामान अस्पताल में खो गया|उसे लेने के लिए क्या लाना होगा|सैंपल देने का काउंटर कहाँ है और कब खुलता है|मुझे अस्पताल की सेवा के बारे में शिकायत करनी है
hi|मुझे आँखों के डॉक्टर को दिखाना है|@phone|हाँ|@born|सबसे पहले वाला|हाँ पुष्टि करें|धन्यवाद|नहीं
hi|मुझे अपना अपॉइंटमेंट बदलना है|@phone|हाँ|@born
en|Where is the emergency department? My father has chest pain.
hi|इमरजेंसी विभाग कहाँ है जल्दी
en|My wife is stuck in the lift
hi|क्या मैं अस्पताल में अपना छोटा|~बाक कहीं रख सकती हूँ""".split("\n")


class Wake(Night):
    def test_a(self): self.run_calls(WAKE)
