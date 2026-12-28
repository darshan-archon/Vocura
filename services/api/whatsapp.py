"""WhatsApp for patients: news of a booking, the place in today's queue, an earlier time, and cancelling.

It uses WhatsApp's own Cloud API (Meta), and is off unless WHATSAPP_TOKEN, WHATSAPP_PHONE_ID, WHATSAPP_APP_SECRET and
WHATSAPP_VERIFY_TOKEN are all set (docs/WHATSAPP.md). For a demo without a registered business, WHATSAPP_SANDBOX_KEY alone
uses 360dialog's test number instead: the same messages, to the one phone that asked for the key, 25 for each key.
WHATSAPP_WAHA_KEY uses an ordinary WhatsApp account through WAHA (Start-WhatsApp-Demo.ps1). WhatsApp does not allow that and
may block the number, so it is for a short demo only. Buttons do not work there: the choices are a poll to tap, and their
number, or YES and NO, can be typed instead.

The patient writes first. That is what allows free messages for the next 24 hours, and WhatsApp itself vouches for the
number they write from, which is as good as a code sent to it. A number is often shared by a family, so the date of birth
then says which patient this is, checked by the hospital under the same limits as on a call. The date is not kept.

With a linked account (WAHA) nobody has to write first: when a call that booked, moved or cancelled a visit is over, the
news goes to the number confirmed on that call, if the hospital has the patient under it, and so does every later change
(whatsapp_follows). Such a message names the first name, doctor and time, not the department, and changes nothing: that
still takes the date of birth. STOP is remembered, by a digest of the number, and calls cannot make it write to one number
over and over.

Staff can also write to a caller whose call was cut off (ask_after): is this an emergency, shall we ring, are you all right?
It names no patient and no symptom. A tapped or typed answer goes to the desk's call-back list, and changes nothing else.

After a visit one more message asks how the patient feels, and can book the same doctor again. Others say that a report is
ready, or that a visit, a check-up or a vaccination is due (checkins.py).

Messages start in English and offer Hindi. One tap says the same message again in Hindi, and every later one is in Hindi
until the person asks for English (post, speak).

Every fact is read from the hospital when it is shown, and a visit is moved or cancelled only by pressing a button that
names it, then "yes". What a button asks for is checked against the visits of the matched patient each time. Typed words
never change anything: they bring up the choices. No number, name or message is ever written to a log."""
import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import psycopg
from fastapi import BackgroundTasks, HTTPException, Request, Response
from psycopg.types.json import Jsonb

import account
import callbacks
import checkins
import day_wait
import hospital_link
import leader
import limits
import redact
import routing
import visit_messages

GRAPH = "https://graph.facebook.com/v24.0/"
SANDBOX = "https://waba-sandbox.360dialog.io/v1/"
SANDBOX_NUMBER = "551146733492"                 # docs.360dialog.com/docs/get-started/sandbox
WAHA = "http://waha:3000/api/"
GREETING = re.compile(r"(?:hi|hello|नमस्ते)[\s,]+(?:reception|रिसेप्शन)[\s.!।]*", re.I)
YES, NO = {"yes", "y", "haan", "हाँ", "हां"}, {"no", "n", "nahi", "नहीं"}
SOURCE = "messages"
WINDOW = "interval '23 hours 55 minutes'"       # WhatsApp takes free messages for 24 hours after the patient's last one
SETTINGS = "WHATSAPP_TOKEN", "WHATSAPP_PHONE_ID", "WHATSAPP_APP_SECRET", "WHATSAPP_VERIFY_TOKEN"
STOP = {"stop", "unsubscribe", "बंद", "बंद करो", "बंद करें"}
LANGUAGES = {"hindi": "hi", "हिंदी": "hi", "हिन्दी": "hi", "english": "en", "अंग्रेज़ी": "en", "अंग्रेजी": "en", "इंग्लिश": "en"}
AGAIN = 2 * 86400                               # seconds for which the last message can be read in the other language
HELP = {"callme": "call_me", "callyou": "will_call", "fine": "fine"}      # answers to ask_after, as the desk keeps them
CHECKS_A_DAY = 4                                # times a day that staff may write to one number about cut-off calls
FEW = 9
SHOWN = 3
POLLS = 20                                      # how many earlier polls can still be tapped
REMIND = timedelta(hours=2)
CALLS_A_DAY, FIRSTS_A_DAY = 6, 150              # calls that may start messages to one number, and to all of them
transport = None                                # tests put WhatsApp's answers here
known = {"number": None, "until": 0.0}

T = {
    "en": {
        "offer": "Would you like to receive our messages in Hindi?\nक्या आप हमारे संदेश हिंदी में पाना चाहेंगे?", "b_other": "हिंदी में पढ़ें", "other_language": "हिंदी",
        "switched": "Thank you. We will write to you in English from now on.\n\nTo change this at any time, reply HINDI.",
        "hello": "Hello, this is {hospital} reception.\n\nTo show the right visits, please send the *patient's date of birth*, like 25/08/1990.\n\n"
                 "I'll then message you here about that patient's visits. Send STOP at any time to end this.",
        "born": "I couldn't read that as a date of birth. Please send it like 25/08/1990.",
        "nobody": "I can't find one patient with this WhatsApp number and that date of birth. Please check the date, or call reception.",
        "many": "That's too many tries. Please wait 15 minutes, or call reception.",
        "foreign": "I can only look up Indian mobile numbers here. Please call reception.",
        "down": "I can't get an answer from the hospital's records just now. Please try again in a few minutes, and check My visits before relying on a change.",
        "found": "Thank you. You're connected to {name}'s visits.",
        "limit": "I can message you first for 24 hours after your last message. Send \"Hi reception\" any time to start again.",
        "always": "I'll message you here when anything about them changes.",
        "called": "Hello, this is {hospital} reception. Here is what we arranged on your call.", "for": "For {name}",
        "stranger": "If this message is not meant for you, please send STOP and we will not write again.", "b_open": "Change or cancel",
        "menu": "What would you like to do?", "emergency": "Emergency? Call 112.", "choose": "Choose",
        "visits": "My visits", "queue": "My place in line", "earlier": "Get an earlier time", "cancel": "Cancel a visit",
        "other": "Another patient", "stop": "Stop messages",
        "b_earlier": "Earlier time", "b_cancel": "Cancel visit", "b_queue": "Place in line", "b_menu": "More options",
        "none": "There is no visit booked. Call reception and we'll find you a doctor and a time.",
        "more": "And {n} more booked after these.",
        "which": "Which visit?", "gone": "That visit has changed since, so I left it alone. Here is how things stand now.",
        "sure": "Cancel this visit?\n\n{visit}", "yes": "Yes, cancel it", "keep": "No, keep it", "kept": "Nothing has changed. Your visit stays as it is.",
        "cancelled": "❌ *Your visit is cancelled*\n\n{visit}",
        "times": "These times with {doctor} are earlier than yours ({now}).", "pick": "See the times", "watch": "Tell me if more open",
        "notimes": "{doctor} has no free time before yours ({now}).\n\nShall I message you if one opens?", "b_watch": "Yes, tell me", "b_no": "No, thanks",
        "watching": "I'll message you if an earlier time with {doctor} opens. Your visit on {now} stays booked.",
        "opened": "An earlier time with {doctor} has just opened: *{new}*.\n\nYours is {now}. Would you like to change? The first person to say yes gets it.",
        "swap": "Move your visit with {doctor}?\n\nFrom {now}\nTo *{new}*", "b_move": "Yes, move it",
        "moved": "✅ *Done. Your visit has moved*\n\n{visit}", "taken": "Someone has just taken that time. Your visit stays on {now}.",
        "noqueue": "You have no visit today, so you're not in line.", "notin": "{doctor}, today at {time}.\nYou join the line when you check in at the desk.",
        "first": "{doctor}: you're next. Please stay close to {room}.", "ahead": "{doctor}: {n} ahead of you.", "token": "Your token is {token}.", "near": "the room", "room": "Room {room}",
        "stopped": "You won't get any more messages from us. Send \"Hi reception\" if you want them again.",
        "reply": "Reply with a number.", "say": "Reply YES or NO.",
        "tap": "Tap to choose, or type its number", "tap_yes": "Tap your answer, or type YES or NO", "untapped": "I couldn't read that tap. Please type the number, or YES or NO.",
        "checked": "✅ *You're checked in*\n\n{place}", "turn": "🔔 *You're next*\n\n{place}", "soon": "⏰ *Your visit is today at {time}*",
        "new": "✅ *Your visit is confirmed*", "changed": "🔄 *Your visit has moved*", "over": "❌ *Your visit is cancelled*\n\n📅 {now}", "prepare": "Before you come: ", "ref": "Booking number",
        "cut": "Hello, this is {hospital} reception. Your call to us ended before our staff could help.\n\n*If this is an emergency, call 112 now.*\n\n"
               "Our staff are here. What do you need?\n\nTap an answer, or write to us in your own words.",
        "b_callme": "Please call me", "b_callyou": "I'll call you", "b_fine": "I'm fine now",
        "callme": "Thank you. Our staff can see this and will call you on this number.\n\nIf it gets worse, don't wait for us: call 112.",
        "callyou": "Thank you. Our staff know that you'll call reception.\n\nIf it's an emergency, call 112 first.",
        "fine": "Thank you for telling us. Our staff have your answer.\n\nIf anything changes, call reception. In an emergency, call 112.",
        "wrote": "Thank you. Our staff have your message.\n\nIn an emergency, don't wait for an answer: call 112.",
        "danger": "*This may be an emergency. Please call 112 now.*\n\nOur staff have your message too, but don't wait for us.",
        "late": "Our staff have already closed this request. If you still need help, call reception. In an emergency, call 112.",
    },
    "hi": {
        "offer": "क्या आप हमारे संदेश अंग्रेज़ी में पाना चाहेंगे?\nWould you like to receive our messages in English?", "b_other": "Read in English", "other_language": "English",
        "switched": "धन्यवाद। अब से हम आपको हिंदी में संदेश भेजेंगे।\n\nइसे कभी भी बदलने के लिए ENGLISH लिखें।",
        "hello": "नमस्ते, यह {hospital} का रिसेप्शन है।\n\nसही विज़िट दिखाने के लिए *मरीज की जन्मतिथि* भेजें, जैसे 25/08/1990।\n\n"
                 "इसके बाद मैं उस मरीज की विज़िट के बारे में यहाँ संदेश भेजूँगी। बंद करने के लिए कभी भी STOP लिखें।",
        "born": "यह जन्मतिथि समझ नहीं आई। इस तरह भेजें: 25/08/1990।",
        "nobody": "इस WhatsApp नंबर और जन्मतिथि से कोई एक मरीज नहीं मिला। तारीख जाँचें, या रिसेप्शन को कॉल करें।",
        "many": "बहुत बार कोशिश हो चुकी है। 15 मिनट रुकें, या रिसेप्शन को कॉल करें।",
        "foreign": "यहाँ सिर्फ़ भारतीय मोबाइल नंबर देखे जा सकते हैं। रिसेप्शन को कॉल करें।",
        "down": "अभी अस्पताल के रिकॉर्ड से जवाब नहीं मिल रहा। कुछ मिनट बाद फिर कोशिश करें, और किसी बदलाव पर भरोसा करने से पहले मेरी विज़िट देखें।",
        "found": "धन्यवाद। अब यहाँ {name} की विज़िट दिखेंगी।",
        "limit": "आपके आखिरी संदेश के 24 घंटे बाद तक मैं खुद संदेश भेज सकती हूँ। फिर शुरू करने के लिए कभी भी \"नमस्ते रिसेप्शन\" लिखें।",
        "always": "इनमें कुछ भी बदलते ही मैं यहाँ संदेश भेजूँगी।",
        "called": "नमस्ते, यह {hospital} का रिसेप्शन है। आपकी कॉल पर यह तय हुआ।", "for": "{name} के लिए",
        "stranger": "यदि यह संदेश आपके लिए नहीं है, तो कृपया STOP लिखें। हम फिर नहीं लिखेंगे।", "b_open": "बदलें या रद्द करें",
        "menu": "आप क्या करना चाहेंगे?", "emergency": "आपातकाल? 112 पर कॉल करें।", "choose": "चुनें",
        "visits": "मेरी विज़िट", "queue": "कतार में मेरा नंबर", "earlier": "पहले का समय", "cancel": "विज़िट रद्द करें",
        "other": "दूसरा मरीज", "stop": "संदेश बंद करें",
        "b_earlier": "पहले का समय", "b_cancel": "रद्द करें", "b_queue": "कतार देखें", "b_menu": "और विकल्प",
        "none": "कोई विज़िट बुक नहीं है। रिसेप्शन को कॉल करें, हम डॉक्टर और समय खोज देंगे।",
        "more": "इनके बाद {n} और बुक हैं।",
        "which": "कौन-सी विज़िट?", "gone": "वह विज़िट बदल चुकी है, इसलिए मैंने उसे नहीं छेड़ा। अभी की स्थिति यह है।",
        "sure": "क्या यह विज़िट रद्द करनी है?\n\n{visit}", "yes": "हाँ, रद्द करें", "keep": "नहीं, रहने दें", "kept": "कुछ नहीं बदला। आपकी विज़िट वैसी ही है।",
        "cancelled": "❌ *आपकी विज़िट रद्द हो गई है*\n\n{visit}",
        "times": "{doctor} के ये समय आपके समय ({now}) से पहले हैं।", "pick": "समय देखें", "watch": "और समय खुले तो बताएँ",
        "notimes": "आपके समय ({now}) से पहले {doctor} के पास कोई समय खाली नहीं है।\n\nसमय खुलने पर संदेश भेजूँ?", "b_watch": "हाँ, बताएँ", "b_no": "नहीं, धन्यवाद",
        "watching": "{doctor} का पहले का समय खुलते ही मैं संदेश भेजूँगी। {now} की विज़िट बुक रहेगी।",
        "opened": "{doctor} का पहले का समय अभी खुला है: *{new}*।\n\nआपका समय {now} है। क्या बदलना है? जो पहले हाँ कहेगा, समय उसे मिलेगा।",
        "swap": "{doctor} के साथ विज़िट बदलें?\n\nअभी: {now}\nनया: *{new}*", "b_move": "हाँ, बदलें",
        "moved": "✅ *हो गया। आपकी विज़िट का समय बदल गया है*\n\n{visit}", "taken": "वह समय अभी किसी और ने ले लिया। आपकी विज़िट {now} पर ही है।",
        "noqueue": "आज आपकी कोई विज़िट नहीं है, इसलिए आप कतार में नहीं हैं।", "notin": "{doctor}, आज {time}।\nडेस्क पर पहुँचकर चेक इन करने पर आप कतार में जुड़ेंगे।",
        "first": "{doctor}: अब आपकी बारी है। {room} के पास रहें।", "ahead": "{doctor}: आपसे पहले {n} मरीज हैं।", "token": "आपका टोकन {token} है।", "near": "कमरे", "room": "कमरा {room}",
        "stopped": "अब आपको हमारे संदेश नहीं आएँगे। फिर चाहिए तो \"नमस्ते रिसेप्शन\" लिखें।",
        "reply": "जवाब में नंबर लिखें।", "say": "YES या NO लिखें।",
        "tap": "चुनने के लिए दबाएँ, या नंबर लिखें", "tap_yes": "जवाब दबाएँ, या YES या NO लिखें", "untapped": "वह चुनाव पढ़ा नहीं गया। नंबर लिखें, या YES या NO।",
        "checked": "✅ *आपका चेक इन हो गया है*\n\n{place}", "turn": "🔔 *अब आपकी बारी है*\n\n{place}", "soon": "⏰ *आज {time} आपकी विज़िट है*",
        "new": "✅ *आपकी विज़िट पक्की है*", "changed": "🔄 *आपकी विज़िट का समय बदल गया है*", "over": "❌ *आपकी विज़िट रद्द हो गई है*\n\n📅 {now}", "prepare": "आने से पहले: ", "ref": "बुकिंग नंबर",
        "cut": "नमस्ते, यह {hospital} का रिसेप्शन है। हमारे स्टाफ़ के मदद कर पाने से पहले आपकी कॉल कट गई।\n\n*आपातकाल हो तो अभी 112 पर कॉल करें।*\n\n"
               "हमारा स्टाफ़ यहाँ है। आपको क्या चाहिए?\n\nजवाब दबाएँ, या अपने शब्दों में लिखें।",
        "b_callme": "मुझे कॉल करें", "b_callyou": "हम कॉल करेंगे", "b_fine": "अब सब ठीक है",
        "callme": "धन्यवाद। हमारे स्टाफ़ को यह दिख रहा है और वे इसी नंबर पर आपको कॉल करेंगे।\n\nहालत बिगड़े तो हमारा इंतज़ार न करें: 112 पर कॉल करें।",
        "callyou": "धन्यवाद। हमारे स्टाफ़ को पता है कि आप रिसेप्शन को कॉल करेंगे।\n\nआपातकाल हो तो पहले 112 पर कॉल करें।",
        "fine": "बताने के लिए धन्यवाद। आपका जवाब हमारे स्टाफ़ तक पहुँच गया है।\n\nकुछ बदले तो रिसेप्शन को कॉल करें। आपातकाल में 112 पर कॉल करें।",
        "wrote": "धन्यवाद। आपका संदेश हमारे स्टाफ़ तक पहुँच गया है।\n\nआपातकाल में जवाब का इंतज़ार न करें: 112 पर कॉल करें।",
        "danger": "*यह आपातकाल हो सकता है। अभी 112 पर कॉल करें।*\n\nआपका संदेश हमारे स्टाफ़ को भी मिल गया है, पर हमारा इंतज़ार न करें।",
        "late": "हमारे स्टाफ़ ने यह अनुरोध बंद कर दिया है। अब भी मदद चाहिए तो रिसेप्शन को कॉल करें। आपातकाल में 112 पर कॉल करें।",
    },
}
DAYS_HI = "सोमवार मंगलवार बुधवार गुरुवार शुक्रवार शनिवार रविवार".split()
MONTHS_HI = "जनवरी फ़रवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर".split()


# ------------------------------------------------------------------ WhatsApp itself

def sandbox():
    return os.environ.get("WHATSAPP_SANDBOX_KEY") or None


def waha():
    return os.environ.get("WHATSAPP_WAHA_KEY") or None


def waha_proof(body):
    """WAHA signs what it delivers; its signing key is made from the API key (Start-WhatsApp-Demo.ps1 makes the same one)."""
    key = hashlib.sha256(("hook:" + waha()).encode()).hexdigest()
    return hmac.new(key.encode(), body, hashlib.sha512).hexdigest()


def window():
    """How long after a person's last message they may be written to. The rule is Meta's; a linked account has none."""
    return "interval '30 days'" if waha() else WINDOW


def ready():
    return bool(waha() or sandbox() or all(os.environ.get(name) for name in SETTINGS)) and hospital_link.connected()


def sandbox_path():
    """The sandbox does not sign what it delivers, so its messages are taken only at an address made from the key."""
    return "/api/whatsapp/sandbox/" + hmac.new(sandbox().encode(), b"vocura whatsapp sandbox", hashlib.sha256).hexdigest()


def listen(link):
    """Tell the sandbox where to deliver messages. Returns its HTTP status (Save-MessageKeys.ps1 runs this)."""
    return ask("POST", "configs/webhook", json={"url": link.rstrip("/") + sandbox_path()}).status_code


def ask(method, path, **kwargs):
    if waha():
        base, headers = WAHA, {"X-Api-Key": waha()}
    elif sandbox():
        base, headers = SANDBOX, {"D360-API-KEY": sandbox()}
    else:
        base, headers = GRAPH, {"Authorization": "Bearer " + os.environ["WHATSAPP_TOKEN"]}
    with httpx.Client(base_url=base, timeout=8, transport=transport, headers=headers) as client:
        return client.request(method, path, **kwargs)


def number():
    """The number patients write to, for the button on the reception page. None when WhatsApp is off or does not answer."""
    if not ready():
        return None
    if sandbox() and not waha():
        return SANDBOX_NUMBER
    if known["until"] < time.monotonic():
        try:
            if waha():
                found = linked_number()
            else:
                answer = ask("GET", os.environ["WHATSAPP_PHONE_ID"], params={"fields": "display_phone_number"})
                found = re.sub(r"\D", "", answer.json().get("display_phone_number") or "") if answer.status_code == 200 else ""
        except (httpx.HTTPError, ValueError, AttributeError):
            found = ""
        # A linked account can be unlinked from its phone at any moment, so that one is asked about often.
        known.update(number=found or (None if waha() else known["number"]), until=time.monotonic() + (3600 if found and not waha() else 20))
    return known["number"]


def linked_number():
    """The number of the account linked to WAHA, or "" while none is."""
    answer = ask("GET", "sessions/default")
    state = answer.json() if answer.status_code == 200 else {}
    return re.sub(r"[:@].*|\D", "", (state.get("me") or {}).get("id") or "") if state.get("status") == "WORKING" else ""


def link():
    """For Start-WhatsApp-Demo.ps1: the state of the linked account, and the QR code (base64) while it waits for one."""
    answer = ask("GET", "sessions/default")
    if answer.status_code == 404:
        ignored = dict.fromkeys(("status", "groups", "channels", "broadcast"), True)
        ask("POST", "sessions", json={"name": "default", "config": {"ignore": ignored}}).raise_for_status()
        return "STARTING"
    state = answer.json()["status"]
    if state in ("STOPPED", "FAILED"):
        ask("POST", "sessions/default/restart").raise_for_status()
    if state != "SCAN_QR_CODE":
        return state
    code = ask("GET", "default/auth/qr", params={"format": "image"}, headers={"Accept": "image/png"})
    return state + " " + base64.b64encode(code.content).decode() if code.status_code == 200 else state


def unlink():
    return ask("POST", "sessions/default/logout").status_code


def phone_of(chat):
    """The sender's number. WhatsApp may give a private id instead, which WAHA can usually turn into the number."""
    if isinstance(chat, str) and re.fullmatch(r"\d+@lid", chat):
        answer = ask("GET", "default/lids/" + chat.partition("@")[0])
        chat = answer.json().get("pn") if answer.status_code == 200 else None
    found = re.fullmatch(r"(\d{8,15})(?::\d+)?@(?:c\.us|s\.whatsapp\.net)", chat or "")
    return found and found[1]


def send(phone, message):
    """True when WhatsApp took it."""
    try:
        if waha():
            chat = {"session": "default", "chatId": phone + "@c.us"}
            answer = None
            if message["type"] == "poll":
                answer = ask("POST", "sendPoll", json={**chat, "id": message["id"], "poll": {**message["poll"], "multipleAnswers": False}})
            if answer is None or answer.status_code >= 300:             # the same choices in words, if a poll is not taken
                answer = ask("POST", "sendText", json={**chat, "text": message["text"]["body"], "linkPreview": False})
        else:
            answer = ask("POST", "messages" if sandbox() else os.environ["WHATSAPP_PHONE_ID"] + "/messages",
                         json={"messaging_product": "whatsapp", "recipient_type": "individual", "to": phone, **message})
    except httpx.HTTPError:
        logging.warning("WhatsApp did not answer")
        return False
    if answer.status_code >= 300:
        try:
            code = int(answer.json()["error"]["code"])
        except (ValueError, KeyError, TypeError):
            code = 0
        logging.warning("WhatsApp refused a message: HTTP %d, code %d", answer.status_code, code)
        return False
    return True


def text(body):
    return {"type": "text", "text": {"body": body[:4000], "preview_url": False}}


def buttons(body, *choices):
    """Up to three buttons: (what it asks for, its words)."""
    return {"type": "interactive", "interactive": {"type": "button", "body": {"text": body[:1024]}, "action": {"buttons": [
        {"type": "reply", "reply": {"id": ask_for, "title": words[:20]}} for ask_for, words in choices]}}}


def pick_list(body, button, rows, footer=None):
    found = {"type": "list", "body": {"text": body[:1024]}, "action": {"button": button[:20], "sections": [{"rows": [
        {"id": ask_for, "title": title[:24], **({"description": more[:72]} if more else {})} for ask_for, title, more in rows[:10]]}]}}
    if footer:
        found["footer"] = {"text": footer[:60]}
    return {"type": "interactive", "interactive": found}


def numbered(db, phone, messages, lang, fresh=True):
    """The same messages for a WhatsApp without buttons: one text, and the choices as a poll to tap. Each choice also has a
    number to type, and agreeing to a change is YES.

    An answer to the person starts again at 1. News adds to the numbers they were last shown, and never takes over the YES
    of a question that is still open, so a reply already on its way cannot come to mean something else."""
    if not waha() or not messages:
        return messages
    row = db.execute("SELECT choices FROM whatsapp_people WHERE phone=%s", (phone,)).fetchone()
    before = dict((row and row[0]) or {})
    polls = before.pop("polls", [])
    typed = {} if fresh else before
    count = max((int(k) for k in typed if k.isdigit()), default=0)
    asking = [m["interactive"] for m in messages if m.get("interactive")]
    several = sum(any(not b["reply"]["id"].startswith("lang:") for b in i["action"].get("buttons", [])) for i in asking) > 1     # offering a language is no visit
    body = "\n\n".join(m["interactive"]["body"]["text"] if m.get("interactive") else m["text"]["body"] for m in messages)
    rows = {}
    for inside in asking:
        for one in [b["reply"] for b in inside["action"].get("buttons", [])] + [r for s in inside["action"].get("sections", []) for r in s["rows"]]:
            # Several visits at once: one "Cancel visit", which then asks for which visit.
            key = one["id"].partition(":")[0] if several and one["id"].startswith(("earlier:", "cancel:")) else one["id"]
            rows[key] = one["title"] + (f", {one['description']}" if one.get("description") else "")
    said = [text(body)]
    if rows:
        agree = len(asking) == 1 and any(key.startswith(("gone:", "move:", "book:")) for key in rows) and "yes" not in typed
        options, lines = {}, []
        for key, title in sorted(rows.items(), key=lambda r: (r[0] == "menu") + 2 * r[0].startswith("lang:")):
            if agree:
                word = "no" if key.startswith(("keep", "nobook:")) else "yes"
            else:
                count += 1
                word = str(count)
            typed[word] = key
            options[title if agree else f"{word}. {title}"] = key
            lines.append(f"*{word.upper()}*  {title}")
        foot = "".join("\n\n" + i["footer"]["text"] for i in asking if i.get("footer"))
        t, short = T[lang], (body + foot).replace("*", "")
        alone = "\n" not in body and len(short) <= 255                       # a one-line question is the poll's own title
        poll = {"id": "3EB0" + secrets.token_hex(9).upper(), "poll": {
            "name": short.replace("\n\n", " ") if alone else t["tap_yes" if agree else "tap"], "options": list(options)},
            **text("\n\n".join([*([body] if alone else []), "\n".join(lines), t["say" if agree else "reply"]]) + foot), "type": "poll"}
        said = [poll] if alone else [text(body), poll]
        polls = [*polls, [poll["id"], options]][-POLLS:]
    db.execute("UPDATE whatsapp_people SET choices=%s WHERE phone=%s", (Jsonb({**typed, "polls": polls}), phone))
    return said


def tongue(db, phone):
    """The language this number is written to: English until they choose Hindi or write in it."""
    row = db.execute("SELECT language FROM whatsapp_people WHERE phone=%s", (phone,)).fetchone()
    return row[0] if row else "en"


def post(db, phone, make):
    """Send what `make(language)` says. Until they have chosen a language, the other one is offered with it, and the same
    message is kept in that language for when they tap. True when WhatsApp took it all."""
    lang, settled = db.execute("SELECT language,language_set FROM whatsapp_people WHERE phone=%s", (phone,)).fetchone()
    messages, other = list(make(lang)), "en" if lang == "hi" else "hi"
    again = None
    if not settled:
        messages.append(buttons(T[lang]["offer"], ("lang:" + other, T[lang]["b_other"])))
        again = Jsonb({"at": time.time(), "language": other, "messages": make(other)})
    db.execute("UPDATE whatsapp_people SET again=%s WHERE phone=%s", (again, phone))
    return all([send(phone, one) for one in numbered(db, phone, messages, lang, fresh=False)])


def speak(db, phone, lang, patient):
    """They chose a language. The last message is said again in it, or the menu, if there is nothing to say again."""
    again = db.execute("SELECT again FROM whatsapp_people WHERE phone=%s", (phone,)).fetchone()[0] or {}
    db.execute("UPDATE whatsapp_people SET language=%s, language_set=true, again=NULL WHERE phone=%s", (lang, phone))
    db.execute("UPDATE checkins SET language=%s WHERE phone=%s", (lang, phone))
    fits = again.get("language") == lang and again["at"] > time.time() - AGAIN
    return [text(T[lang]["switched"]), *(again["messages"] if fits else [menu(lang)] if patient else [])]


def chosen(db, phone, words):
    """What a typed number, yes or no stands for, or None."""
    row = db.execute("SELECT choices FROM whatsapp_people WHERE phone=%s", (phone,)).fetchone()
    word = words.strip().strip(".!।").lower()
    word = "yes" if word in YES else "no" if word in NO else word
    return ((row and row[0]) or {}).get(word) if word in ("yes", "no") or word.isdigit() else None


def poll_of(db, phone, name):
    """The options of a poll that was sent to this person from here, or None."""
    row = db.execute("SELECT choices FROM whatsapp_people WHERE phone=%s", (phone,)).fetchone()
    return next((options for key, options in ((row and row[0]) or {}).get("polls", []) if key in name.split("_")), None)


def tapped(db, phone, message):
    return (poll_of(db, phone, message["poll"]) or {}).get(message["option"])


# ------------------------------------------------------------------ words

def now():
    return datetime.now(ZoneInfo("Asia/Kolkata")).replace(tzinfo=None)


def clock(at, lang):
    hour = at.hour % 12 or 12
    if lang == "hi":
        return ("सुबह" if at.hour < 12 else "दोपहर" if at.hour < 16 else "शाम") + f" {hour}:{at:%M}"
    return f"{hour}:{at:%M} {'AM' if at.hour < 12 else 'PM'}"


def hospital_name(lang):
    return os.environ.get("HOSPITAL_NAME_HI" if lang == "hi" else "HOSPITAL_NAME") or "the hospital"


def when(at, lang):
    at = datetime.fromisoformat(at) if isinstance(at, str) else at
    day = f"{DAYS_HI[at.weekday()]} {at.day} {MONTHS_HI[at.month - 1]}" if lang == "hi" else f"{at:%a} {at.day} {at:%b}"
    return day + ", " + clock(at, lang)


def local(visit, key, lang):
    return (lang == "hi" and visit.get(key + "_hi")) or visit.get(key) or ""


def described(visit, lang, full=True):
    t = T[lang]
    who = ", ".join(filter(None, (local(visit, "doctor", lang), local(visit, "department", lang))))
    where = ", ".join(filter(None, (local(visit, "location", lang), visit.get("room") and t["room"].format(room=visit["room"]))))
    lines = [f"📅 *{when(visit['starts'], lang)}*", who and "🩺 " + who, where and "📍 " + where, f"🔖 {t['ref']}: {visit['reference']}"]
    if full and local(visit, "preparation", lang):
        lines.append("\n📝 " + t["prepare"] + local(visit, "preparation", lang))
    return "\n".join(filter(None, lines))


def menu(lang):
    t = T[lang]
    return pick_list(t["menu"], t["choose"], [(key, t[key], None) for key in ("visits", "queue", "earlier", "cancel", "other", "stop")]
                     + [("lang:" + ("en" if lang == "hi" else "hi"), t["other_language"], None)], t["emergency"])


def card(visit, lang, title=""):
    t = T[lang]
    return buttons((title + "\n\n" if title else "") + described(visit, lang), (f"earlier:{visit['id']}", t["b_earlier"]),
                   (f"cancel:{visit['id']}", t["b_cancel"]), ("menu", t["b_menu"]))


def born_on(words):
    """The date of birth in a message, read as on a call (day first), or None."""
    import hospital_desk
    return hospital_desk.date_of_birth(words)


# ------------------------------------------------------------------ the patient's own visits

def upcoming(patient):
    return hospital_link.read(f"/patients/{patient}/appointments", SOURCE)


def change(action, visit, key, **changes):
    """Move or cancel. A lost answer is looked up by its receipt, and the change is never asked for a second time."""
    path, key = f"/appointments/{visit['id']}", "wa-" + hashlib.sha256(key.encode()).hexdigest()[:40]
    try:
        done = hospital_link.send("POST", f"{path}/{action}", key=key, origin=SOURCE, json={"expected_slot": visit["slot_id"], **changes})
    except hospital_link.NotSent:
        raise
    except hospital_link.Unreachable:
        try:
            done = hospital_link.send("GET", f"{path}/receipt/{action}", key=key, origin=SOURCE)
        except (hospital_link.Refused, hospital_link.Disabled) as exc:
            raise hospital_link.Unreachable("No verified change receipt") from exc
    wanted = {"id": visit["id"], "slot_id": changes.get("slot_id", visit["slot_id"]), "status": "cancelled" if action == "cancel" else "booked"}
    if not isinstance(done, dict) or any(done.get(k) != v for k, v in wanted.items()):
        raise hospital_link.Unreachable("Unconfirmed appointment change")
    return done


def earlier_times(db, clinic, starts, skip=()):
    """Free times with the same doctor before this visit, from the working copy; the hospital has the last word."""
    return db.execute("""SELECT s.his_id, s.starts FROM slots s JOIN clinics c ON c.id=s.clinic
        WHERE s.clinic=%s AND c.active AND s.his_status='open' AND s.his_id IS NOT NULL AND s.starts>%s AND s.starts<%s
          AND NOT s.his_id=ANY(%s) AND NOT EXISTS (SELECT 1 FROM bookings b WHERE b.clinic=s.clinic AND b.starts=s.starts AND b.cancelled_at IS NULL)
        ORDER BY s.starts LIMIT %s""", (clinic, now() + day_wait.SOON, starts, list(skip), FEW)).fetchall()


def clinic_of(db, visit):
    row = db.execute("SELECT id FROM clinics WHERE his_doctor=%s", (visit["doctor_id"],)).fetchone()
    return row and row[0]


def told(db, phone, visits, patient=None):
    """What this person now knows about their visits, so that the same thing is not said twice. `patient`: one they were
    written to about without having given the date of birth."""
    seen, marks = Jsonb({str(v["id"]): v["starts"] for v in visits}), Jsonb({f"soon{v['id']}": v["starts"] for v in visits if soon(v)})
    if patient is None:
        patient = db.execute("UPDATE whatsapp_people SET seen=%s, tries=0, told=told||%s WHERE phone=%s RETURNING his_patient",
                             (seen, marks, phone)).fetchone()[0]
    db.execute("UPDATE whatsapp_follows SET seen=%s, tries=0, told=told||%s WHERE phone=%s AND his_patient=%s", (seen, marks, phone, patient))


def soon(visit):
    return now() < datetime.fromisoformat(visit["starts"]) <= now() + REMIND


def lock(db, phone):
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 8130))", (phone,))


def answer(db, phone, asked, words, key):
    """The replies to one message. `asked` is what a pressed button stands for."""
    hindi = bool(re.search(r"[\u0900-\u097f]", words))
    row = db.execute("""INSERT INTO whatsapp_people(phone,language) VALUES (%s,%s) ON CONFLICT (phone) DO UPDATE SET heard_at=now()
        RETURNING his_patient,mrn,language,language_set""", (phone, "hi" if hindi else "en")).fetchone()
    patient, mrn, lang, settled = row
    if hindi and lang != "hi" and not asked and not settled:
        lang = "hi"
        db.execute("UPDATE whatsapp_people SET language='hi' WHERE phone=%s", (phone,))
    t = T[lang]
    if asked == "stop" or words.strip().lower() in STOP:
        db.execute("DELETE FROM whatsapp_people WHERE phone=%s", (phone,))
        db.execute("DELETE FROM whatsapp_follows WHERE phone=%s", (phone,))
        db.execute("INSERT INTO whatsapp_quiet(who) VALUES (%s) ON CONFLICT DO NOTHING", (limits.digest("whatsapp-quiet", phone),))
        return [text(t["stopped"])]
    db.execute("DELETE FROM whatsapp_quiet WHERE who=%s", (limits.digest("whatsapp-quiet", phone),))
    wanted = asked[5:] if (asked or "").startswith("lang:") else LANGUAGES.get(words.strip().strip(".!।").lower())
    if wanted in T:
        return speak(db, phone, wanted, patient)
    if replies := helped(db, phone, asked, words, lang) or checkins.reply(db, phone, asked, words, lang, key):
        return replies
    if asked and asked.startswith("open:"):                 # from a message sent after a call: whose visits, and by whose leave
        asked = "visits" if str(patient) == asked[5:] else "other"
    if asked == "other":
        if patient and waha():                              # their news goes on
            db.execute("""INSERT INTO whatsapp_follows(phone,his_patient,mrn,language,seen,cursor,told)
                SELECT phone,his_patient,mrn,language,seen,cursor,told||'{"hello":"1"}' FROM whatsapp_people WHERE phone=%s
                ON CONFLICT (phone,his_patient) DO UPDATE SET mrn=excluded.mrn, seen=excluded.seen, told=excluded.told""", (phone,))
        db.execute("DELETE FROM whatsapp_watches WHERE phone=%s", (phone,))
        db.execute("UPDATE whatsapp_people SET his_patient=NULL, mrn=NULL, seen=NULL WHERE phone=%s", (phone,))
        patient = None
        words = ""
    if patient and account.number_of(patient) != mrn:       # the record system was set up again
        db.execute("UPDATE whatsapp_people SET his_patient=NULL, mrn=NULL, seen=NULL WHERE phone=%s", (phone,))
        patient = None
    if not patient:
        return meet(db, phone, words if not asked else "", lang)
    visits = upcoming(patient)
    return act(db, phone, asked, visits, lang, key)


def own_words(words):
    """Something a person wrote to us: not a greeting, a date of birth or a number."""
    return bool(words.strip()) and not GREETING.fullmatch(words.strip()) and not re.fullmatch(r"[\d\s./-]+", words)


def helped(db, phone, asked, words, lang):
    """The answer to a message from staff about a call that was cut off (ask_after), or None when this is not one. Words
    typed in the day after it go to the desk as they are. They are read by staff, not by the model."""
    t, (kind, _, rest) = T[lang], (asked or "").partition(":")
    if asked and kind not in HELP:
        return None
    if not asked and not own_words(words):
        return None
    row = db.execute("""SELECT r.id FROM callback_requests r WHERE r.phone=%s AND r.state IN ('queued','assigned','attempted')
        AND (%s::bigint IS NULL OR r.id=%s) AND EXISTS (SELECT 1 FROM callback_events e WHERE e.request_id=r.id
            AND e.action='messaged' AND e.result='sent' AND e.at>now()-interval '1 day'
            AND (%s OR NOT EXISTS (SELECT 1 FROM checkins k WHERE k.phone=%s AND k.asked_at>e.at))) ORDER BY r.id DESC LIMIT 1""",
                     (phone[2:], *[int(rest) if rest.isdigit() else None] * 2, bool(asked), phone)).fetchone()     # words answer the later question
    if not row:
        return [text(t["late"])] if asked else None
    danger = not asked and routing.handoff_reason(words) == "Urgency or distress"
    callbacks.answered(db, row[0], HELP.get(kind, "wrote"), None if asked else redact.redact(words), danger)
    return [text(t["danger" if danger else kind or "wrote"])]


def meet(db, phone, words, lang):
    t = T[lang]
    if not (len(phone) == 12 and phone.startswith("91")):
        return [text(t["foreign"])]
    if not re.search(r"\d", words):
        return [text(t["hello"].format(hospital=hospital_name(lang)))]
    born = born_on(words)
    if not born:
        return [text(t["born"])]
    if not limits.hit(db, limits.digest("whatsapp", phone), 6, 900):
        return [text(t["many"])]
    try:
        found = hospital_link.send("POST", "/patients/identify", origin=SOURCE, json={"phone": phone[2:], "date_of_birth": born.isoformat()})["patients"]
    except hospital_link.Refused as refused:
        return [text(t["many" if refused.error == "locked" else "nobody"])]
    mrn = account.number_of(found[0]["id"]) if len(found) == 1 else None
    if not mrn:
        return [text(t["nobody"])]
    patient, visits = found[0]["id"], upcoming(found[0]["id"])
    db.execute("UPDATE whatsapp_people SET his_patient=%s, mrn=%s, told='{}' WHERE phone=%s", (patient, mrn, phone))
    told(db, phone, visits)
    return [text(t["found"].format(name=found[0]["first_name"]) + "\n\n" + t["always" if waha() else "limit"]), *listed(visits, lang)]


def listed(visits, lang):
    if not visits:
        return [buttons(T[lang]["none"], ("other", T[lang]["other"]), ("menu", T[lang]["b_menu"]))]
    more = len(visits) - SHOWN
    return [card(v, lang) for v in visits[:SHOWN]] + ([text(T[lang]["more"].format(n=more))] if more > 0 else [])


def act(db, phone, asked, visits, lang, key):
    t = T[lang]
    what, _, rest = (asked or "menu").partition(":")
    parts = [int(p) for p in rest.split(":") if p.isdigit()]
    if what == "visits":
        return listed(visits, lang)
    if what == "queue":
        return in_line(db, phone, lang)
    if what == "keep":
        return [text(t["kept"])]
    if what not in ("earlier", "watch", "slot", "move", "cancel", "gone"):
        return [menu(lang)]
    if not parts:                                   # from the menu: which visit?
        if not visits:
            return listed(visits, lang)
        if len(visits) > 1:
            return [pick_list(t["which"], t["choose"], [(f"{what}:{v['id']}", when(v["starts"], lang), local(v, "doctor", lang)) for v in visits])]
        parts = [visits[0]["id"]]
    visit = next((v for v in visits if v["id"] == parts[0]), None)
    # The later buttons carry the time they were shown for: pressed after another change, they do nothing.
    if not visit or visit["status"] != "booked" or what in ("slot", "move", "gone") and visit["slot_id"] != (parts[1:] or [None])[0]:
        return [text(t["gone"]), *listed(visits, lang)]
    doctor, at = local(visit, "doctor", lang), when(visit["starts"], lang)
    if what == "cancel":
        return [buttons(t["sure"].format(visit=described(visit, lang, full=False)), (f"gone:{visit['id']}:{visit['slot_id']}", t["yes"]), ("keep", t["keep"]))]
    if what == "gone":
        try:
            change("cancel", visit, key)
        except hospital_link.Refused:
            return [text(t["gone"]), *listed(upcoming(visit["patient_id"]), lang)]
        db.execute("UPDATE slots SET his_status='open' WHERE his_id=%s", (visit["slot_id"],))
        db.execute("UPDATE bookings SET cancelled_at=now() WHERE his_appointment=%s AND cancelled_at IS NULL", (visit["id"],))
        db.execute("DELETE FROM whatsapp_watches WHERE his_appointment=%s", (visit["id"],))
        day_wait.end_for(db, visit["id"], "cancelled on WhatsApp")
        told(db, phone, [v for v in visits if v["id"] != visit["id"]])
        return [text(t["cancelled"].format(visit=described(visit, lang, full=False)))]
    clinic = clinic_of(db, visit)
    if what == "watch":
        if clinic:
            db.execute("""INSERT INTO whatsapp_watches(his_appointment,phone,clinic,slot,starts,offered) VALUES (%s,%s,%s,%s,%s,%s)
                ON CONFLICT (his_appointment) DO UPDATE SET phone=excluded.phone,clinic=excluded.clinic,slot=excluded.slot,starts=excluded.starts""",
                       (visit["id"], phone, clinic, visit["slot_id"], visit["starts"],
                        [slot for slot, _ in earlier_times(db, clinic, visit["starts"])]))      # those were just shown
        return [text(t["watching"].format(doctor=doctor, now=at)), *([] if waha() else [text(t["limit"])])]
    if what == "earlier":
        times = earlier_times(db, clinic, visit["starts"])
        if not times:
            return [buttons(t["notimes"].format(doctor=doctor, now=at), (f"watch:{visit['id']}", t["b_watch"]), ("keep", t["b_no"]))]
        rows = [(f"slot:{visit['id']}:{visit['slot_id']}:{slot}", when(starts, lang), None) for slot, starts in times]
        return [pick_list(t["times"].format(doctor=doctor, now=at), t["pick"], rows + [(f"watch:{visit['id']}", t["watch"], None)])]
    # slot (asked whether to move) and move (said yes)
    target = db.execute("SELECT clinic, starts FROM slots WHERE his_id=%s", (parts[2] if len(parts) == 3 else None,)).fetchone()
    if not target or target[0] != clinic or not now() < target[1] < datetime.fromisoformat(visit["starts"]):
        return [text(t["taken"].format(now=at))]
    if what == "slot":
        return [buttons(t["swap"].format(doctor=doctor, now=at, new=when(target[1], lang)),
                        (f"move:{visit['id']}:{visit['slot_id']}:{parts[2]}", t["b_move"]), ("keep", t["keep"]))]
    try:
        done = change("reschedule", visit, key, slot_id=parts[2])
    except hospital_link.Refused as refused:
        if refused.error == "slot_taken":
            db.execute("UPDATE slots SET his_status='booked' WHERE his_id=%s", (parts[2],))
            return [text(t["taken"].format(now=at))]
        return [text(t["gone"]), *listed(upcoming(visit["patient_id"]), lang)]
    db.execute("UPDATE slots SET his_status=CASE his_id WHEN %s THEN 'open' ELSE 'booked' END WHERE his_id IN (%s,%s)",
               (visit["slot_id"], visit["slot_id"], parts[2]))
    db.execute("UPDATE bookings SET clinic=%s, starts=%s::timestamp WHERE his_appointment=%s", (clinic, done["starts"], visit["id"]))
    db.execute("DELETE FROM whatsapp_watches WHERE his_appointment=%s", (visit["id"],))
    day_wait.end_for(db, visit["id"], "moved on WhatsApp")
    told(db, phone, [done if v["id"] == visit["id"] else v for v in visits])
    return [text(t["moved"].format(visit=described({**visit, **done}, lang)))]


def in_line(db, phone, lang):
    t = T[lang]
    patient = db.execute("SELECT his_patient FROM whatsapp_people WHERE phone=%s", (phone,)).fetchone()[0]
    today = hospital_link.read(f"/patients/{patient}/queue", SOURCE)
    if not today:
        return [text(t["noqueue"])]
    return [buttons("\n\n".join(placed(p, lang) for p in today), ("queue", t["b_queue"]), ("menu", t["b_menu"]))]


def placed(place, lang):
    t, visit, ahead = T[lang], place["appointment"], place["ahead"]
    doctor = local(visit, "doctor", lang)
    if ahead is None:
        return "🩺 " + t["notin"].format(doctor=doctor, time=clock(datetime.fromisoformat(visit["starts"]), lang))
    room = t["room"].format(room=visit["room"]) if visit.get("room") else t["near"]
    said = "🩺 " + (t["ahead"].format(doctor=doctor, n=ahead) if ahead else t["first"].format(doctor=doctor, room=room))
    return said + ("\n🎟️ " + t["token"].format(token=visit["token"]) if visit.get("token") is not None else "")


# ------------------------------------------------------------------ messages coming in

def take(message):
    """Answer one message. Messages from the same person are answered one after the other."""
    phone, number_of_message = message.get("from"), message.get("id")
    if not (isinstance(phone, str) and re.fullmatch(r"\d{8,15}", phone) and isinstance(number_of_message, str)):
        return
    kind = message.get("type")
    pressed = message.get("interactive") or {}
    reply = pressed.get(pressed.get("type") or "") or {}
    asked = str(reply.get("id") or "")[:80] if kind == "interactive" else None
    words = str((message.get("text") or {}).get("body") or "")[:300] if kind == "text" else ""
    lang = "en"
    try:
        with psycopg.connect() as db:
            lock(db, phone)
            if not db.execute("INSERT INTO whatsapp_inbox(id) VALUES (%s) ON CONFLICT DO NOTHING RETURNING 1",
                              (hashlib.sha256(number_of_message.encode()).hexdigest(),)).fetchone():
                return
            known_as = db.execute("SELECT language FROM whatsapp_people WHERE phone=%s", (phone,)).fetchone()
            if waha():
                asked = tapped(db, phone, message) if kind == "tap" else chosen(db, phone, words)
                if kind == "tap" and not asked:             # another poll of that account's owner, or one from long ago
                    return
                words = "" if asked else words
            lang = known_as[0] if known_as else lang
            if limits.hit(db, limits.digest("whatsapp-any", phone), 40, 600):
                replies = answer(db, phone, asked, words, number_of_message)
                now_as = db.execute("SELECT language FROM whatsapp_people WHERE phone=%s", (phone,)).fetchone()
                replies = numbered(db, phone, replies, now_as[0] if now_as else lang)
            else:
                replies = []
    except (hospital_link.Unreachable, hospital_link.Disabled, hospital_link.Refused):
        replies = [text(T[lang]["down"])]
    except Exception:       # whatever it was, the person hears that nothing can be said for certain, and the log no details
        logging.error("A WhatsApp message could not be answered")
        replies = [text(T[lang]["down"])]
    for one in replies:
        if not send(phone, one):
            break


async def body_of(request):
    body = b""
    async for part in request.stream():
        body += part
        if len(body) > 262144:
            raise HTTPException(413)
    return body


def take_all(body, later, phone_id=None):
    try:
        values = [c["value"] for e in json.loads(body)["entry"] for c in e["changes"] if c.get("field") == "messages"]
        found = [m for v in values if not phone_id or v["metadata"]["phone_number_id"] == phone_id for m in v.get("messages") or []]
    except (ValueError, KeyError, TypeError):
        raise HTTPException(400) from None
    for message in found[:50]:
        later.add_task(take, message)
    return {"ok": True}


def take_waha(event):
    """One message to the linked account. That is somebody's own WhatsApp, so only a person who greeted reception is answered:
    everything else is dropped here, unread by the rest and kept nowhere."""
    said = event.get("payload") or {}
    if event.get("event") in ("poll.vote", "poll.vote.failed"):
        return take_tap(said, event["event"] == "poll.vote.failed")
    words, sent = said.get("body"), said.get("timestamp")
    if (event.get("event") != "message" or said.get("fromMe") is not False or not isinstance(words, str) or not words.strip()
            or not isinstance(sent, (int, float)) or abs(time.time() - sent) > 300):       # not what arrived before linking
        return
    try:
        phone = phone_of(said.get("from"))
        if not phone:
            if GREETING.fullmatch(words.strip()):
                logging.warning("WhatsApp gave no phone number for a sender")
            return
        if not GREETING.fullmatch(words.strip()):
            with psycopg.connect() as db:
                if not db.execute("SELECT 1 FROM whatsapp_people WHERE phone=%s", (phone,)).fetchone():
                    return
    except (httpx.HTTPError, ValueError, AttributeError, psycopg.Error):
        logging.warning("A WhatsApp sender could not be looked up")
        return
    take({"from": phone, "id": str(said.get("id")), "type": "text", "text": {"body": words}})


def take_tap(said, unread):
    """A choice tapped in a poll. Only polls sent from here count (tapped)."""
    vote, poll = said.get("vote") or {}, said.get("poll") or {}
    picked, sent = vote.get("selectedOptions") or [], vote.get("timestamp")
    if vote.get("fromMe") is not False or not isinstance(sent, (int, float)) or not (unread or len(picked) == 1):     # taken back
        return
    if abs(time.time() - (sent / 1000 if sent > 1e11 else sent)) > 300:
        return
    try:
        phone = phone_of(vote.get("from"))
    except (httpx.HTTPError, ValueError, AttributeError):
        phone = None
    if not phone:
        logging.warning("A WhatsApp sender could not be looked up")
        return
    message = {"from": phone, "id": f"tap:{vote.get('id')}:{sent}:{picked}", "type": "tap", "poll": str(poll.get("id") or ""), "option": str((picked or [""])[0])}
    if not unread:
        take(message)
        return
    logging.warning("WhatsApp could not read a tapped choice")
    with psycopg.connect() as db:
        row = db.execute("SELECT language FROM whatsapp_people WHERE phone=%s", (phone,)).fetchone()
        ours = row and poll_of(db, phone, message["poll"]) is not None
    if ours:
        send(phone, text(T[row[0]]["untapped"]))


def mount(app):
    @app.post("/api/whatsapp/waha")
    async def receive_waha(request: Request, later: BackgroundTasks):
        if not waha() or not ready():
            raise HTTPException(404)
        body = await body_of(request)
        if not hmac.compare_digest(request.headers.get("x-webhook-hmac", "").encode(), waha_proof(body).encode()):
            raise HTTPException(401)
        try:
            event = json.loads(body)
        except ValueError:
            raise HTTPException(400) from None
        if isinstance(event, dict):
            later.add_task(take_waha, event)
        return {"ok": True}

    @app.post("/api/whatsapp/sandbox/{secret}")
    async def receive_sandbox(secret: str, request: Request, later: BackgroundTasks):
        if waha() or not sandbox() or not ready() or not hmac.compare_digest(request.url.path.encode(), sandbox_path().encode()):
            raise HTTPException(404)
        return take_all(await body_of(request), later)

    @app.get("/api/whatsapp/webhook")
    def prove(request: Request):
        """Meta asks once, when the address is entered, whether it is really ours."""
        asked = request.query_params
        if (waha() or sandbox() or not ready() or asked.get("hub.mode") != "subscribe"
                or not hmac.compare_digest(asked.get("hub.verify_token", "").encode(), os.environ["WHATSAPP_VERIFY_TOKEN"].encode())):
            raise HTTPException(403)
        return Response(asked.get("hub.challenge", "")[:200], media_type="text/plain")

    @app.post("/api/whatsapp/webhook")
    async def receive(request: Request, later: BackgroundTasks):
        if waha() or sandbox() or not ready():
            raise HTTPException(404)
        body = await body_of(request)
        proof = "sha256=" + hmac.new(os.environ["WHATSAPP_APP_SECRET"].encode(), body, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(request.headers.get("x-hub-signature-256", "").encode(), proof.encode()):
            raise HTTPException(401)
        return take_all(body, later, os.environ["WHATSAPP_PHONE_ID"])


# ------------------------------------------------------------------ messages going out

def differences(seen, visits, at, lang):
    """What to say about visits that were booked, moved or cancelled since this person was last told."""
    t, said = T[lang], []
    for visit in visits:
        before = seen.get(str(visit["id"]))
        if before != visit["starts"]:
            said.append(card(visit, lang, t["changed" if before else "new"]))
    still = {str(v["id"]) for v in visits}
    for key, starts in seen.items():
        # Off the list before its time: cancelled, or simply seen early. Only the hospital can say which.
        if (key not in still and datetime.fromisoformat(starts) > at
                and hospital_link.read(f"/appointments/{key}/status", SOURCE)["appointment"]["status"] == "cancelled"):
            said.append(text(t["over"].format(now=when(starts, lang))))
    return said


def today_news(patient, seen, visits, before, lang):
    """A visit about to start, checking in, and being next. Returns what to say, and marks so that each is said once."""
    t, said, marks = T[lang], [], {}
    for visit in visits:
        if visit["status"] == "booked" and soon(visit) and seen.get(str(visit["id"])) == visit["starts"] != before.get(f"soon{visit['id']}"):
            said.append(card(visit, lang, t["soon"].format(time=clock(datetime.fromisoformat(visit["starts"]), lang))))
    if any(visit["status"] == "arrived" for visit in visits):
        for place in hospital_link.read(f"/patients/{patient}/queue", SOURCE):
            key, ahead = f"line{place['appointment']['id']}", place["ahead"]
            if ahead is None or before.get(key) == "next":
                continue
            marks[key] = "in" if ahead else "next"
            if key not in before or not ahead:
                said.append(buttons(t["turn" if key in before else "checked"].format(place=placed(place, lang)), ("queue", t["b_queue"]), ("menu", t["b_menu"])))
    return said, marks


def confirmed_on(db, call, patient):
    """The number the caller confirmed for this patient, if the hospital has the patient under it, or None."""
    row = db.execute("SELECT phone,last_phone FROM hospital_sessions WHERE call_id=%s", (call,)).fetchone()
    for phone in dict.fromkeys(row or ()):
        if re.fullmatch(r"[6-9]\d{9}", phone or "") and any(
                p["id"] == patient for p in hospital_link.read("/patients/lookup", SOURCE, phone=phone)["patients"]):
            return "91" + phone
    return None


# What a call settled: visits still booked, and a visit moved or cancelled. A caller who may be somebody else gets nothing.
SETTLED = """NOT c.identity_disputed AND (EXISTS (SELECT 1 FROM bookings b WHERE b.call_id=c.id AND b.cancelled_at IS NULL
        AND b.his_appointment IS NOT NULL) OR EXISTS (SELECT 1 FROM hospital_sessions h WHERE h.call_id=c.id AND h.change_ref IS NOT NULL))"""


def after_call():
    """Take one call that has just ended and follow the visits it settled: tell_next then sends the news. True when there was one."""
    if not waha():
        return False
    with psycopg.connect(connect_timeout=3) as db:
        row = db.execute(f"""SELECT c.id FROM calls c
            WHERE c.closed_at>now()-interval '10 minutes' AND {SETTLED}
              AND NOT EXISTS (SELECT 1 FROM whatsapp_calls w WHERE w.call_id=c.id) ORDER BY c.closed_at LIMIT 1""").fetchone()
        if not row:
            return False
        call = row[0]
        settled = {}                                    # patient -> {visit: the time it had before the call, None for a new one}
        for patient, visit in db.execute("""SELECT his_patient,his_appointment FROM bookings
                WHERE call_id=%s AND cancelled_at IS NULL AND his_patient IS NOT NULL AND his_appointment IS NOT NULL""", (call,)).fetchall():
            settled.setdefault(patient, {})[str(visit)] = None
        changed = db.execute("""SELECT h.patient,h.target,s.starts FROM hospital_sessions h LEFT JOIN slots s ON s.his_id=h.original_slot
            WHERE h.call_id=%s AND h.change_ref IS NOT NULL AND h.patient IS NOT NULL AND h.target IS NOT NULL""", (call,)).fetchone()
        if changed:
            patient, visit, before = changed
            before = before.isoformat() if before else hospital_link.read(f"/appointments/{visit}/status", SOURCE)["appointment"]["starts"]
            settled.setdefault(patient, {}).setdefault(str(visit), before)
        for patient, visits in settled.items():
            phone, mrn = confirmed_on(db, call, patient), account.number_of(patient)
            if not phone or not mrn:
                continue
            lock(db, phone)
            if db.execute("""SELECT 1 FROM whatsapp_quiet WHERE who=%s UNION ALL
                    SELECT 1 FROM whatsapp_people WHERE phone=%s AND his_patient=%s UNION ALL
                    SELECT 1 FROM whatsapp_follows WHERE phone=%s AND his_patient=%s AND mrn=%s""",
                          (limits.digest("whatsapp-quiet", phone), phone, patient, phone, patient, mrn)).fetchone():
                continue                                # wants none, or already hears about this patient
            if not (limits.hit(db, limits.digest("whatsapp-call", phone), CALLS_A_DAY, 86400) and limits.hit(db, "whatsapp-calls", FIRSTS_A_DAY, 86400)):
                logging.warning("Too many calls started WhatsApp messages today")
                continue
            # Everything else they have booked is old news.
            seen = {str(v["id"]): v["starts"] for v in upcoming(patient) if str(v["id"]) not in visits}
            seen |= {visit: before for visit, before in visits.items() if before}
            db.execute("""INSERT INTO whatsapp_follows(phone,his_patient,mrn,seen) VALUES (%s,%s,%s,%s)
                ON CONFLICT (phone,his_patient) DO UPDATE SET mrn=excluded.mrn, seen=excluded.seen,
                    told='{}', tries=0, checked_at='-infinity', created_at=now()""", (phone, patient, mrn, Jsonb(seen)))
        db.execute("INSERT INTO whatsapp_calls(call_id) VALUES (%s) ON CONFLICT DO NOTHING", (call,))
    return True


def ask_after(db, request_id):
    """Staff write to a caller whose call was cut off. Returns None when WhatsApp took the message, or why it was not sent."""
    digits, language = db.execute("SELECT phone, language FROM callback_requests WHERE id=%s", (request_id,)).fetchone()
    if not digits:
        return "They left no number"
    phone, lang = "91" + digits, "hi" if language == "hi-IN" else "en"
    if why := unwelcome(db, phone, lang, "whatsapp-check", CHECKS_A_DAY):
        return why + ". Call them"
    known_as, settled = db.execute("SELECT language,language_set FROM whatsapp_people WHERE phone=%s", (phone,)).fetchone()
    lang = known_as if settled else lang            # this one alone starts in the language of the call: it may be urgent
    t = T[lang]
    ask_them = buttons(t["cut"].format(hospital=hospital_name(lang)) + "\n\n" + t["stranger"], *((f"{kind}:{request_id}", t["b_" + kind]) for kind in HELP))
    if not all([send(phone, one) for one in numbered(db, phone, [ask_them], lang, fresh=False)]):
        return "WhatsApp did not take the message. Call them"
    return None


def unwelcome(db, phone, lang, count, a_day):
    """Why this number may not be written to now, or None. When it may, a reply from it is heard from now on."""
    lock(db, phone)
    if db.execute("SELECT 1 FROM whatsapp_quiet WHERE who=%s", (limits.digest("whatsapp-quiet", phone),)).fetchone():
        return "They asked us not to send WhatsApp messages"
    if not waha() and not db.execute(f"SELECT 1 FROM whatsapp_people WHERE phone=%s AND heard_at>now()-{window()}", (phone,)).fetchone():
        return "WhatsApp only lets us write to people who wrote to us today"
    if not limits.hit(db, limits.digest(count, phone), a_day, 86400):
        return "They were already sent several messages today"
    try:
        if waha() and not on_whatsapp(phone):
            return "This number is not on WhatsApp"
    except (httpx.HTTPError, ValueError):
        pass                                                # sending finds out
    db.execute("INSERT INTO whatsapp_people(phone,language) VALUES (%s,%s) ON CONFLICT DO NOTHING", (phone, lang))
    return None


def coming(db, call):
    """For the caller's own page: the last two digits of the number the news of this call is going to, or None."""
    if not waha() or not ready() or not known["number"]:
        return None
    row = db.execute(f"""SELECT h.phone FROM calls c JOIN hospital_sessions h ON h.call_id=c.id
        WHERE c.id=%s AND h.phone ~ '^[6-9][0-9]{{9}}$' AND {SETTLED}""", (call,)).fetchone()
    quiet = row and db.execute("SELECT 1 FROM whatsapp_quiet WHERE who=%s", (limits.digest("whatsapp-quiet", "91" + row[0]),)).fetchone()
    return row[0][-2:] if row and not quiet else None


def on_whatsapp(phone):
    """False only when WhatsApp says there is nobody at this number."""
    answer = ask("GET", "contacts/check-exists", params={"phone": phone, "session": "default"})
    return answer.status_code != 200 or answer.json().get("numberExists") is not False


def outward(news, patient, name, lang, first):
    """The same news for somebody who has not given the date of birth: whose visit it is, and one way in, which asks for it."""
    t, said = T[lang], []
    for one in news:
        body = one["interactive"]["body"]["text"] if one.get("interactive") else one["text"]["body"]
        head, _, rest = body.partition("\n\n")
        said.append(buttons(f"{head}\n\n👤 {t['for'].format(name=name)}\n{rest}", (f"open:{patient}", t["b_open"]), ("stop", t["stop"])))
    return [text(t["called"].format(hospital=hospital_name(lang))), *said, text(t["stranger"])] if first else said


def tell_next():
    """Look at one person whose visits may have changed. True when there was one. Nothing is said while that patient is still
    on a call: what the call settles is told once, when it is over."""
    with psycopg.connect(connect_timeout=3) as db:
        cursor = db.execute("SELECT max(cursor) FROM hospital_link").fetchone()[0]
        row = db.execute(f"""SELECT phone,his_patient,outside FROM (
              SELECT phone,his_patient,checked_at,cursor,seen,false AS outside FROM whatsapp_people
                WHERE his_patient IS NOT NULL AND heard_at>now()-{window()}
              UNION ALL SELECT phone,his_patient,checked_at,cursor,seen,true FROM whatsapp_follows f WHERE %s
                AND NOT EXISTS (SELECT 1 FROM whatsapp_people p WHERE p.phone=f.phone AND p.his_patient=f.his_patient)) w
            WHERE checked_at<now()-interval '15 seconds' AND (cursor IS DISTINCT FROM %s OR checked_at<now()-interval '10 minutes'
              OR checked_at<now()-interval '45 seconds' AND EXISTS (SELECT 1 FROM jsonb_each_text(seen) v WHERE left(v.value,10)=%s))
            AND NOT EXISTS (SELECT 1 FROM calls c WHERE c.closed_at IS NULL AND call_live(c) AND (c.his_patient=w.his_patient
              OR EXISTS (SELECT 1 FROM bookings b WHERE b.call_id=c.id AND b.his_patient=w.his_patient)))
            ORDER BY checked_at LIMIT 1""", (bool(waha()), cursor, now().date().isoformat())).fetchone()      # checking in is not in the change feed
        if not row:
            return False
        phone, patient, outside = row
        lock(db, phone)
        table = "whatsapp_follows" if outside else "whatsapp_people"
        row = db.execute(f"""UPDATE {table} SET checked_at=now() WHERE phone=%s AND his_patient=%s
            RETURNING mrn,seen,tries,told""", (phone, patient)).fetchone()
        if not row:
            return True
        mrn, seen, tries, before = row
        first = outside and "hello" not in before
        try:
            found = hospital_link.read("/patients/names", SOURCE, ids=str(patient))
            if not found or found[0]["mrn"] != mrn:
                return True
            visits = upcoming(patient)
            shown = [{**v, "department": None, "department_hi": None} for v in visits] if outside else visits

            def make(lang):
                today, marks[lang] = today_news(patient, seen or {}, shown, before, lang)
                news = (differences(seen, shown, now(), lang) if seen is not None else []) + today
                return outward(news, patient, found[0]["name"].split(" ")[0], lang, first) if outside and news else news
            marks = {}
            news, marks = make("en"), marks["en"]
        except (hospital_link.Refused, hospital_link.Unreachable, hospital_link.Disabled):
            return True                                 # asked again in a little while
        if outside and news:
            try:
                if first and not on_whatsapp(phone):
                    db.execute("DELETE FROM whatsapp_follows WHERE phone=%s AND his_patient=%s", (phone, patient))
                    return True
            except (httpx.HTTPError, ValueError):
                pass                                    # sending finds out
            marks = {**marks, "hello": "1"}
            db.execute("INSERT INTO whatsapp_people(phone) VALUES (%s) ON CONFLICT DO NOTHING", (phone,))    # so that a reply is heard
        try:
            taken = not news or post(db, phone, make)
        except (hospital_link.Refused, hospital_link.Unreachable, hospital_link.Disabled):
            return True
        if taken and news:
            db.execute("INSERT INTO whatsapp_told(patient) VALUES (%s)", (patient,))     # for the desk's Messages page
        if taken or tries >= 2:
            told(db, phone, visits, patient if outside else None)
            db.execute(f"UPDATE {table} SET cursor=%s, told=told||%s WHERE phone=%s AND his_patient=%s", (cursor, Jsonb(marks), phone, patient))
        else:
            db.execute(f"UPDATE {table} SET tries=tries+1 WHERE phone=%s AND his_patient=%s", (phone, patient))
    return True


def offer_next():
    """Tell the people waiting for an earlier time about one that has opened, longest waiting first."""
    with psycopg.connect(connect_timeout=3) as db:
        db.execute("DELETE FROM whatsapp_watches WHERE starts<%s", (now(),))
        waiting = db.execute(f"""SELECT w.his_appointment,w.phone,w.clinic,w.slot,w.starts,w.offered,p.language,p.his_patient FROM whatsapp_watches w
            JOIN whatsapp_people p USING(phone) WHERE p.heard_at>now()-{window()} AND p.his_patient IS NOT NULL ORDER BY w.created_at""").fetchall()
    said = 0
    for appointment, phone, clinic, slot, starts, offered, lang, patient in waiting:
        with psycopg.connect(connect_timeout=3) as db:
            times = earlier_times(db, clinic, starts, offered)
            if not times:
                continue
            lock(db, phone)
            try:
                visit = next((v for v in upcoming(patient) if v["id"] == appointment), None)
            except hospital_link.Refused:
                visit = None
            if not visit or visit["status"] != "booked" or visit["slot_id"] != slot:
                db.execute("DELETE FROM whatsapp_watches WHERE his_appointment=%s", (appointment,))
                continue
            new, at = times[0]
            t = T[lang]
            offer = buttons(t["opened"].format(doctor=local(visit, "doctor", lang), new=when(at, lang), now=when(starts, lang)),
                            (f"move:{appointment}:{slot}:{new}", t["b_move"]), ("keep", t["keep"]))
            if all([send(phone, one) for one in numbered(db, phone, [offer], lang, fresh=False)]):
                said += 1
            # Counted as offered either way, so that one that WhatsApp will not take is not sent again and again.
            db.execute("UPDATE whatsapp_watches SET offered=offered||%s::bigint WHERE his_appointment=%s", (new, appointment))
    return said


async def worker():
    while True:
        busy = False
        try:
            busy = await asyncio.to_thread(after_call) or await asyncio.to_thread(tell_next) or await asyncio.to_thread(checkins.step) or await asyncio.to_thread(visit_messages.step)
            if not busy:
                await asyncio.to_thread(offer_next)
            leader.passed(worker)
        except (psycopg.Error, hospital_link.Unreachable, hospital_link.Refused, hospital_link.Disabled, ValueError, KeyError, OSError):
            logging.warning("WhatsApp notices unavailable")
        await asyncio.sleep(.2 if busy else 3)


worker.every = 10
