"""What the connected hospital is called: set once in the environment, spoken everywhere."""
import os
import re

NAME = os.environ.get("HOSPITAL_NAME") or "Nivara Hospital"
NAME_HI = os.environ.get("HOSPITAL_NAME_HI") or ("निवारा अस्पताल" if NAME == "Nivara Hospital" else NAME)
# "Nivara" for "Nivara Hospital", as people say it.
SHORT = re.sub(r"(?i)\s+(?:(?:multi ?special(?:i)?ty|super ?special(?:i)?ty|general)\s+)?(?:hospitals?|clinic|medical cent(?:re|er))$", "", NAME) or NAME
SHORT_HI = re.sub(r"\s+(?:हॉस्पिटल|अस्पताल|क्लिनिक)$", "", NAME_HI) or NAME_HI


def asked(text):
    """The caller said the hospital's own name: "Hello, is this Nivara?"."""
    return any(re.search(rf"(?<![\w\u0900-\u097f]){re.escape(n.casefold())}(?![\w\u0900-\u097f])", text.casefold()) for n in (SHORT, SHORT_HI))
