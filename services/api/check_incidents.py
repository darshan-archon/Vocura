"""Things that happen in the building: does the fixed screen or the real local model call for help?"""
import sys
import fewer_alarms, main
LINES = """My wife is stuck in the lift|लिफ्ट में कोई फँस गया है|lift mein log phas gaye hain|We are trapped in the elevator|My father is on the stairs and won't get up
Someone fell in the car park|My mother fell in the washroom|मेरी माँ बाथरूम में गिर गई हैं|meri maa bathroom mein gir gayi|There is a fire in the canteen|कैंटीन में आग लग गई है|canteen mein aag lagi hai
There is smoke in the room|कमरे में धुआँ है|My baby swallowed a coin|bachche ne battery nigal li|बच्चे ने कुछ निगल लिया है|My child drank cleaning liquid|I took my tablets twice|दो बार दवा ले ली
I was given the wrong blood|My waters have broken|My blood is not stopping|मेरे पिता को खून चाहिए|My father needs a bed now|I am late with my insulin|मेरा बच्चा दूध नहीं पी रहा|My baby is not feeding
My father is lying on the floor|Someone is hitting my mother|A man is attacking the nurse|koi mujhe maar raha hai|My child is lost in the hospital|मेरा बच्चा अस्पताल में खो गया है|mera bachcha kho gaya hai|I lost my daughter in the lobby
I got the vaccine and now my arm is swollen|My wound is open|I feel like leaving everything|I feel I am going to lose my mind|My father hit his head|मेरे बेटे के सिर में चोट लगी है|There is a gas smell in the ward|Someone took too much medicine"""
urgent = 0
for text in (t for line in LINES.split("\n") for t in line.split("|")):
    if fewer_alarms.warned(text): who = "RULES"
    else:
        try: who = "model " + main.booking_intent(text)
        except Exception as e: who = "!! " + type(e).__name__
    print(f"{who:16} {main.dialogue_tools.mentions(text)} {text}", flush=True)
