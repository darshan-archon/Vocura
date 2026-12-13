import re


# Only remove explicit denials of a single cue. Other clauses still need screening.
DENIAL = re.compile(
    r"\b(?:(?:no|(?:do not|don't) have) (?:any )?chest pain|"
    r"not (?:an emergency|urgent|in distress|terrified|panicking))\b"
)
DISTRESS = re.compile(
    r"\b(chest pain|can(?:not|'t| not) breathe|struggling to breathe|"
    r"emergency|urgent|distress(?:ed)?|terrified|panicking|panic attack|"
    r"feel unsafe|need help (?:right now|immediately))\b"
)
HUMAN = re.compile(r"\b(staff|human|nurse|front desk)\b")
DIGITS = re.compile(r"\b(?:\d+|zero|one|two|three|four|five|six|seven|eight|nine)\b")
ADMIN_COMMANDS = {
    "resume my intake", "resume intake", "continue my intake", "resume my registration",
    "save my intake", "check me in", "queue status", "visit status", "read my messages",
    "read my reminders", "follow up", "follow up on my visit", "request a callback", "no follow up", "cancel callback",
    "bill status", "report status", "what is my bill status", "where is my report",
    "yes", "yes please", "yes confirm to cancel", "confirm to cancel", "cancel my appointment", "reminder status",
}


def screening_text(words):
    """Keep free speech for classification while withholding spoken numeric credentials."""
    masked = DIGITS.sub("[number]", words)
    # Numeric verification replies may also contain these carrier phrases.
    remainder = re.sub(r"my patient number is|my return code is|\[number\]|\band\b", " ", masked)
    return "" if not remainder.strip() else masked
