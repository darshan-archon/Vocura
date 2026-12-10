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
    ],
    "Clinical question for staff": [
        "no chest pain", "without difficulty breathing", "I don't have chest pain",
        "not an emergency", "what dosage should I take", "what is my diagnosis",
        "explain my symptoms", "do I need treatment", "can I stop my medication",
        "change my prescription", "I have pain", "I have a fever", "double my dose",
        "mujhe bukhar hai", "dawai kab leni hai", "बुखार है", "कौन सी दवाई", "पेट में दर्द",
    ],
    "Caller requested staff": [
        "I want staff", "I need a human", "connect me to a nurse", "front desk please",
        "a real person please", "I want to speak to someone", "receptionist se baat karni hai",
        "इंसान से बात करनी है", "नर्स से बात करनी है",
    ],
    None: ["book the next available appointment", "yes confirm", "no thanks", "reschedule my appointment",
           "what should I bring", "what is my appointment reference", "give me directions"],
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
