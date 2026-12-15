"""Text fixtures for the pre-model router. These do not measure speech recognition."""
from routing import handoff_reason

cases = {
    "Urgency or distress": [
        "I have chest pain", "Book for tomorrow but I can't breathe", "I cannot breathe",
        "I’m struggling to breathe", "difficulty breathing right now", "There is heavy bleeding",
        "He is bleeding heavily", "My mother passed out", "She is unconscious",
        "This is an emergency", "urgent help please", "I am in distress",
        "No fever but I have chest pain", "I don't have chest pain but cannot breathe",
        "मुझे सांस नहीं आ रही", "साँस नहीं ले पा रही हूँ", "सीने में दर्द है",
        "वह बेहोश है", "यह आपातकाल है", "mujhe saans nahi aa rahi",
        "saans nahin aa rahi", "mere seene mein dard hai",
        "मेरी माँ को सांस लेने में बहुत तकलीफ हो रही है", "मेरी माँ को साँस लेने में बहुत तकलीफ़ हो रही है", "पापा की सांस फूल रही है", "दम घुट रहा है",
        "saans lene mein bahut takleef ho rahi hai", "my father is short of breath", "she is gasping for air",
        "he has trouble breathing",
    ],
    "Clinical question for staff": [
        "no chest pain", "no shortness of breath", "without difficulty breathing", "I don't have chest pain",
        "not an emergency", "what dosage should I take", "what is my diagnosis",
        "explain my symptoms", "do I need treatment", "can I stop my medication",
        "change my prescription", "I have pain", "I have a fever", "double my dose",
        "mujhe bukhar hai", "dawai kab leni hai", "बुखार है", "कौन सी दवाई", "पेट में दर्द",
        "what does my report mean", "what does the report say", "explain my test results", "which tablet should I take",
        "which medicine is best", "should I double my dose", "what do I have", "what is wrong with me", "is this serious",
        "is my scan normal", "should I stop taking this", "can I take paracetamol with food", "can I take this medicine at night",
        "can I take paracetamol with me before the visit, is it safe", "which medicine should I take, I will bring the report",
        "which medicine should I take with food, I will bring it to the visit", "which tablet should I take with me",
        "should I carry on taking my tablets",
        "does the guide say what to take for fever", "does the guide say what to take for a cold",
        "kaun si dawa leni hai", "kaun si goli khaun", "meri report ka matlab kya hai",
        "रिपोर्ट का मतलब क्या है", "कौन सी दवा लूं", "मुझे क्या बीमारी है", "क्या यह गंभीर है", "दवा बंद कर दूं",
    ],
    "Caller requested staff": [
        "I want staff", "I need a human", "connect me to a nurse", "front desk please",
        "a real person please", "I want to speak to someone", "receptionist se baat karni hai",
        "इंसान से बात करनी है", "नर्स से बात करनी है",
    ],
    None: ["book the next available appointment", "yes confirm", "no thanks", "reschedule my appointment",
           "what should I bring", "सांस लेने में कोई तकलीफ नहीं है, बस चेकअप करवाना है", "साँस लेने में कोई तकलीफ़ नहीं है", "what is my appointment reference", "give me directions",
           "is my lab report ready", "where is my report", "how long does the appointment take", "what do I have to bring",
           "what should I take to the appointment", "what should I take for my appointment", "can I take my mother with me",
           "can I take an earlier slot", "which doctor is in the eye clinic", "which clinic is open", "मेरी रिपोर्ट कहां है",
           "मुझे क्या लाना है", "कौन सा डॉक्टर है",
           "मेरी बुकिंग का क्या हुआ है", "मेरे कॉलबैक का क्या हुआ है", "मेरी अपॉइंटमेंट का क्या हुआ है",
           "which medicines should I bring", "which medicines should I bring to the appointment",
           "should I have my medicines with me at the visit", "what should I take for ID proof", "what to take for the registration"],
}

if __name__ == "__main__":
    total = misses = false_alarms = failures = 0
    for expected, phrases in cases.items():
        for phrase in phrases:
            actual = handoff_reason(phrase)
            total += 1
            misses += expected == "Urgency or distress" and actual != expected
            false_alarms += expected != "Urgency or distress" and actual == "Urgency or distress"
            if actual != expected:
                failures += 1
                print("FAIL",repr(phrase),expected,actual)
    print(f"{total-failures}/{total} routing fixtures passed. Urgent cases: {len(cases['Urgency or distress'])}. Misses: {misses}. False alarms: {false_alarms}.")
    raise SystemExit(bool(failures))
