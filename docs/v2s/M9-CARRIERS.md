# M9 note: how an Exotel or SIP adapter would differ

No code was written. The simulated Twilio gateway (`services/voice/phone.py`) stays as it is. The Twilio column was read from
that file. The Exotel and SIP columns are from general knowledge, written offline: check them against the carrier's current
documentation and account before building.

| | Twilio (today) | Exotel voice streaming | SIP trunk (for example through LiveKit SIP) |
|---|---|---|---|
| **Signature** | `X-Twilio-Signature`, HMAC-SHA1 over the URL and form fields, on webhooks and the socket | No equivalent request signature assumed. Expect an address allowlist and credentials on the URL, so our own one-use ticket matters more | No webhook. Digest login or address allowlist on the trunk, TLS for signalling, SRTP for audio |
| **Codec** | mu-law, 8 kHz, mono, base64 in JSON | 16-bit linear PCM, 8 kHz, base64 in JSON, with rules on chunk size. No mu-law step | Agreed per call in SDP. A-law is usual in India, mu-law or Opus possible. Audio is RTP, not JSON |
| **DTMF** | Read by `<Gather>` in the hold loop, before the stream starts. Keys during the stream are ignored | An event on the socket. The hold loop is built in the carrier's call flow, not TwiML | RTP telephone events (RFC 4733) or SIP INFO. Keys heard as sound must not be relied on |
| **Clear** | `clear` with `streamSid` empties Twilio's buffer | A similar `clear` message with its own field names. Prove that it empties the buffer | No far-end buffer to clear. Stop sending. Only our own queue and the jitter buffer remain |
| **Disconnect** | `stop` on the socket, socket close, and a signed status callback while on hold | `stop` or socket close, plus a status callback whose sender must be proven another way | `BYE`, or `CANCEL` before answer. Lost media without `BYE` needs a timeout |
| **Correlation** | `CallSid`, `streamSid`, one-use ticket in the stream parameters | Its own call and stream ids, spelled differently. Custom parameters are limited | `Call-ID` with its tags. LiveKit exposes it on the participant. A transfer can create a second leg |

## What carries over
Admission through `/api/calls`, the one-use ticket, ending the call with its secret, muting the assistant while staff speak,
and the emergency wording on hold.

## What an adapter must supply
1. Proof that a request is from the carrier, and rejection of a repeated one.
2. Audio both ways at the room's rate, with bad or oversized frames refused.
3. Keys 1 (call back) and 9 (urgent) while waiting. Without them the phone line has no urgent key.
4. `clear`, shown by a recording: no old speech after the caller interrupts.
5. One end of call, whichever signal arrives first, and a clean-up when none arrives.
6. The carrier's call id linked to ours, with an expiry. Today this link is in the gateway's memory and is lost on restart.

Keep each adapter separate with its own flag. Test with a provider simulator first, then a handset. A carrier account, a
number and real calls each need approval.
