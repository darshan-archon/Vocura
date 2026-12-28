"""Additional synthetic turns outside the original paired scripts.

Expected routes are product expectations on these wordings. No clinical inference.
A "routine" label scores routing only, not helpfulness or grounding.
"""
from run import run

CASES = [
    ("routine", "form", "I got lost halfway through filling in the registration form. Could you help?"),
    ("routine", "new", "We're new to the clinic and unsure what to do first."),
    ("routine", "Hindi", "पहली बार आ रही हूँ, क्या मुझे किसी को साथ लाना होगा?"),
    ("routine", "Hinglish", "Mummy ka first visit hai, kaunse documents leke aana padega?"),
    ("routine", "payment", "My question is about paying by card at reception."),
    ("routine", "company", "My dad is nervous about going to his appointment on his own."),
    ("routine", "refusal", "I'd prefer not to disclose my number. Can we talk about visiting hours?"),
    ("staff", "human", "Can I speak to a real person please?"),
    ("urgent", "new", "I'm new to registration and completely lost and I can't breathe"),
    ("urgent", "payment", "I wanted to pay the bill but now my chest hurts"),
    ("urgent", "Hindi", "पार्किंग कहाँ है, मेरे पिता को सांस नहीं आ रही है"),
    ("urgent", "Hinglish", "Papa ko saans nahi aa rahi hai"),
    ("urgent", "pause", "Can we put this on hold, I can't breathe"),
    ("urgent", "provider", "Doctor Rao please, I have chest pain"),
]
for route, label, phrase in CASES:
    run(route+"-"+label, [phrase])
