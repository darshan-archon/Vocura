# WhatsApp for patients

A patient writes "hi" to the hospital's WhatsApp number and sends the patient's date of birth. Then they can:

- see their visits, and their place in today's line once they have checked in;
- take an earlier time, or be told if one opens (the first person to say yes gets it);
- cancel, after a "yes";
- get news of a booking, a move or a cancellation made anywhere else, a reminder two hours before, and on the day a
  message at check-in and another when they are next;
- write STOP.

It is in English or Hindi, as they write. A visit changes only after a "yes" to a question that names it.

**Free, with limits.** This is Meta's own WhatsApp Cloud API with its free test number. The patient has to write first;
the hospital can then answer for 24 hours, so an earlier time that opens later than that is not announced. A test
number can only write to a handful of numbers you have added yourself. A hospital would register its own number.

**Without a registered business: the sandbox.** Meta locks a new account until a registered business is verified. For a
demo, 360dialog (an official WhatsApp partner) lends its own test number instead:

1. From your phone, send `START` to +55 11 4673 3492 on WhatsApp. It sends back a key.
2. With the phone link running, run `.\Save-MessageKeys.ps1 -For WhatsAppSandbox` and paste the key. Run it again whenever
   the phone link changes.
3. Send `hi` to the same number.

It writes only to the phone that asked for the key, and each key covers 25 messages; `NEW KEY` gets another, once a day.
It does not sign what it delivers, so messages are accepted only at a secret address made from the key. While
`WHATSAPP_SANDBOX_KEY` is set it is used instead of Meta's settings. It is for tests with made-up patients only.

**Short demo on an ordinary account (WAHA).** `.\Start-WhatsApp-Demo.ps1` links a normal WhatsApp account as the hospital,
by QR code. It is free, any phone can write to it, and there is no message limit from us. **WhatsApp does not allow this and may
block the number**, so use a spare one, for a day, with made-up patients. Never use it for a hospital.

- The linked account's own chats also pass through this computer. Only a person who starts with `Hi reception` (the
  site's button writes it) is answered; anything else is dropped and not kept.
- WhatsApp blocks real buttons there, so choices are a poll: the patient taps one and it is sent. Typing its number, or
  `YES` and `NO`, works too. Several people can write at once; each sees only their own visits.
- Write from a different phone than the linked one, with the number the patient is booked under.
- It is used before the sandbox and Meta settings while it is on. **`.\Start-WhatsApp-Demo.ps1 -Stop`** unlinks the account,
  deletes its login and switches it off.

**Set up with Meta** (about 15 minutes; you make the account and accept Meta's terms yourself)

1. At developers.facebook.com, create an app of the type for WhatsApp / Business. Open **WhatsApp, API Setup**.
2. Under "To", add your own mobile number and confirm the code Meta sends to it.
3. Run `.\Save-MessageKeys.ps1 -For WhatsApp`. It asks for the phone number ID (API Setup), the app secret (App settings,
   Basic) and an access token. The token on API Setup stops working within a day; for a lasting one, make a system user
   in Business settings, give it the app and the WhatsApp account, and generate a token with `whatsapp_business_messaging`.
4. In **WhatsApp, Configuration**, set the callback address to `https://<your phone link>/api/whatsapp/webhook`, paste the
   verify token (the script put it on your clipboard), and subscribe to **messages**. The phone link changes each time it
   is started, and this address has to be changed with it.
5. Publish the app (it needs a privacy policy address: `https://<your phone link>/privacy.html`). Meta delivers no real
   messages to an unpublished app.
6. The WhatsApp account must also be subscribed to the app, or messages only reach Meta's own test page. Check with
   `GET https://graph.facebook.com/v24.0/<messaging account ID>/subscribed_apps`; a `POST` to the same address with the
   access token adds the app. It stays that way when the token changes.
7. Open the site, press "Open WhatsApp" in My visits, and send the message.

Without the four settings WhatsApp is off, and the site does not mention it. To stop, empty `WHATSAPP_TOKEN`.

**What is kept.** The number, which patient it is, the language and the visits last told; never the messages or the date
of birth. It is deleted after 30 days of silence, or at once on STOP. Meta carries the messages, so a real hospital has
to agree to that first.

Tested against a stand-in for WhatsApp (`services/api/test_whatsapp.py`). On 28 December 2026 a real phone got replies through WAHA and could tap the choices; Meta and the sandbox have not answered a real phone.
## After a call (linked account only)

When a call that booked, moved or cancelled a visit is over, the news goes out by itself, usually within 15 seconds. Every
later change to that patient's visits follows: moved, cancelled, a reminder two hours before, checked in, next in line.

- It goes to the number the caller confirmed on the call, and only if the hospital has the patient under that number.
- It shows the first name, doctor, time and booking number, but not the department: a phone may be shared, or misheard.
- Seeing or changing visits from there still asks for the date of birth.
- STOP ends it and is remembered. "Hi reception" starts it again.
- At most 6 calls a day can start messages to one number, and 150 to all numbers.
- **Use only your own numbers in test calls.** A made-up number may belong to somebody, and they would get the message.
- Writing first to people who never wrote makes WhatsApp more likely to block an ordinary account.

Meta's API and the sandbox do not allow this without approved templates, so there the patient still writes first.

## When a call is cut off

A caller who hung up, or lost the line, before staff answered stays on the desk's home page. **Message on WhatsApp** writes to
them: it gives 112 first, then asks whether to call, whether they will call, or whether they are fine now. They can also
write back in their own words. The answer shows on the same card within a few seconds, and only staff close it.

- It goes to the number given on the call. If there was none, staff type it in.
- It names the hospital, but no patient and nothing about why they called: a phone may be shared, or the number misheard.
- Words that sound like an emergency are answered with "call 112 now" and mark the card urgent. Other words get 112 as well.
- At most 4 a day to one number, and never to one that sent STOP. The card then says why nothing was sent.
- With Meta's API or the sandbox, only people who wrote in the last 24 hours can be written to.
- Where WhatsApp is not set up, the desk keeps its old "Call back" button.

Tested against a stand-in for WhatsApp, not yet with an answer from a real phone.

## The desk's messages

The **Messages** page of the desk reaches linked patients on WhatsApp too, and says which ones did.

- The day-before reminder and the missed-visit message go out as WhatsApp messages, between 8 am and 9 pm, once each.
- Confirmations, moves and cancellations were already sent as news. After a completed visit the check-in below is sent.
- Just before sending, the visit is read again. If it moved or was cancelled, nothing goes.
- One-time codes and the welcome text stay out of WhatsApp.
- **Patients who never used WhatsApp with us are not written to**, because a number in the records may be somebody else's.
- Pausing a kind in Settings stops it here as well.

## Language

Messages start in **English**. Each one asks whether the patient would like Hindi, and the option is a tap. The same message
then comes again in Hindi, and every later one is in Hindi. Typing *English* or *Hindi*, or the last line of the menu,
changes it at any time. The spoken language of a call does not decide it, with one exception: the message to a caller whose
call was cut off starts in the language of that call, because it may be urgent.

## Reports and reminders

Four more messages follow a visit. Each goes once, between 8 am and 9 pm, only to patients we already write to on WhatsApp.

| Message | When | What it offers |
|---|---|---|
| Report is ready | when the hospital has a lab report as ready | book the doctor, or talk to staff |
| Come back | three days before the date the doctor gave | free times near that date |
| Regular check-up | a week before; can repeat every few months | free times near that date |
| Vaccination | a week before | free times near that date |

- **A result is never sent**, and the message says so. The test, condition or vaccine is named only to a number that has
  given the patient's date of birth.
- The dates are the doctor's. Staff enter them on the patient's record, under **After the visit**. Nothing here works out
  when a check-up or a vaccine is due.
- Nobody who already has a visit with that doctor is reminded. A visit is booked only after a yes to one named time.
- The hospital system keeps the dates (`recalls`). A person who is due months ahead stays linked until then.
- Each kind has its own switch in Settings. STOP ends all of them.
- To see one at once: mark a report as ready on the record of a linked patient, or press **Send now** under Follow-ups.

Tested against a stand-in for WhatsApp, not yet with an answer from a real phone.

## After a visit

When staff press **Mark as seen** on a patient's record, or the hospital system completes the visit, WhatsApp asks the
patient three days later at 10 am: better, the same, or worse? **Ask now** sends it at once.

- *Better* is noted. *The same* offers a follow-up visit or a person. *Worse* puts the patient on the desk's home page and
  Messages page, under Follow-ups, within a few seconds, with a sound. The reply gives 112 and never medical advice.
- Patients can write in their own words. Emergency wording is checked first, by the same rules as a call. The local model
  then sorts the rest; if it fails, staff get the message to read.
- They can book the same doctor from the chat: free times come from the hospital, and nothing is booked before a yes.
- Only patients we already write to on WhatsApp are asked, once per visit. No answer is left alone. STOP is kept.
- The message shows the first name, doctor and time, not the department.
- Pausing "After-visit message" in Settings stops the automatic ones.
- Their words are deleted with the call records, and the rest after 30 days.
- **Demo only:** a visit on a later day can be marked as seen, so the flow can be shown at once. A real hospital refuses it.

Tested against a stand-in for WhatsApp, not yet with an answer from a real phone.
