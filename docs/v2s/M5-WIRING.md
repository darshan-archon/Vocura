# M5 wiring: engine/session.py in the worker

Wired in `services/voice/worker.py`. The LiveKit behaviour it relies on was checked in the 1.9.1 source.

## How it works
- `Receptionist.v2` (`engine.session.Session`) is the only way to speak. Only `play` calls LiveKit's `session.say`.
- `synthesize(phrase)` collects the frames of `session.tts.synthesize(phrase)` and times it (`tts_ms`).
- `play` makes one LiveKit speech per phrase and waits for it. The first one carries the text of the whole reply, so the
  browser gets one caption segment with everything in it, booking reference included. Later phrases carry no text.
  The caption can therefore run ahead of the voice: a script must wait for silence, not for the caption.
- LiveKit still decides when 0.32 s of speech cuts playback. `play` sees `handle.interrupted` and calls
  `playback.stop(cut=True)`, which ends the response even if it is urgent.
- `flush` calls `session.interrupt(force=True)`, and on phone calls also tells the bridge to clear Twilio's buffer.
- `send` only logs the receipt. There is no receipt endpoint yet.
- Only the welcome is uninterruptible, as before. Known limit: LiveKit skips the turn hook while it plays, so a turn
  finished during the welcome is lost.
- `V2S_PLAYBACK=phrases` (default) or `whole`: the whole reply as one phrase, through the same code. In `whole` the first
  sound waits until the entire reply is synthesised.

## Who heard what
- Each utterance has its own id. A new one starts after every turn. It is marked interrupted if the latest reply had not
  finished when the speech began or when its words arrive, or if a different reply was played in between.
- An utterance that produced no turn is dropped only when new speech starts more than 8 s after it (`FORGET_SPEECH`), not
  2 s and not on a blank decode. A slow decode, or a cough after a short "yes", would otherwise lose the mark. The cost is
  that a short noise near the end of an offer can make the desk ask once more.
- `unheard_question` stays for a resumed call (`reviewFirst`), a refused reply, and a late receipt that would hide a missed offer.
- A question is withheld if the caller made any sound after it was asked for (`speech_epoch`, `generation`). Urgent
  replies and receipts are not. A queued receipt survives the caller cutting off something else (`lasting`).

## Say it again
`owed` lists what the caller may not have heard, sorted by kind. A repeat is the whole text under a new id, at most twice.
| Kind | What it is | When the caller's words cut it off (`say_first`) |
| --- | --- | --- |
| `URGENT` | triage, or the urgent opening | said again unless all of it was heard ("call 112" comes last) |
| `RECEIPT` | the answer to an offer, unless it is a question; the "could not confirm" fallback | said again unless its first sentence was heard |
| `OTHER` | everything else, the greeting included | only a statement that began over their words. A question never, and after "stop" it stays stopped |
- `URGENT` and `RECEIPT` stay listed through newer turns and late arrival until heard or out of repeats. If refused or lost
  with the connection, they are said again whatever had been heard. Only the newest `OTHER` is kept, for one turn.
- `say_first` runs when the words become a turn, before the API is asked, so the new answer waits behind it.
- `say_again` runs after every poll (2 s) if nothing is playing and it has been quiet for 4 s, so that it never starts over
  words still being decoded. It repeats what was refused, lost, or cut off by a noise.
- An offer or a digit prompt is never replayed, also when it was withheld because of a noise. The caller is asked to
  repeat, once, unless a blank decode already asked.
- A repeat that is heard must not hide an offer that was not: `unheard_question` marks the next turn.
- A greeting that the caller or a noise cut off is over. A takeover empties the list.
- The API does not mark receipts, so the worker infers them: the previous reply had `pending_offer`, this one has not.
- A greeting refused because the caller was not connected is tried again at the next poll.
- Urgent replies and the "could not confirm" fallback need the connection but not a successful poll (`unconfirmed`).

## Notices
Staff-line and observer announcements are `notice=True`. They wait their turn when the caller speaks, and are the only
speech allowed while reception is muted (the caller must still hear that the staff line dropped). A staff microphone
stops them. An observer who joins before the first poll is announced after it, if still in the room. A staff-line
announcement that was lost is said again, at most twice, if that is still the state. Urgent speech goes ahead of them all.

## Media
`reconnecting` and the caller leaving call `media_lost`: playback stops, and nothing is said until the connection is back
and the next poll has confirmed the call. A reply that arrives in between counts as not heard, and is said later as above.

The browser client leaves and rejoins at once when its media link fails, so the session is started with
`close_on_disconnect=False` (`room_options`). LiveKit then links the same identity again and reopens its audio, and the audio
monitor attaches to the new track. The server closes the room 20 s after the last person has left. While the caller is away
LiveKit may still report "away" and "listening", but `can_listen` is false, prompts are refused without being used up, and
an audio check that was running ends without a report (`drops`). Repeats wait for 4 s of quiet counted from the return.

## Timing
`SpokenReply` gives `engine/tracing.py` one report per reply: first phrase's start to the last phrase's end. An unknown
playout is reported as neither spoken nor interrupted.

## Risks
- With `resume_false_interruption` off, a cough that cuts a reply stops it. It is said again from the start 4 to 6 s later.
- A receipt whose first sentence was heard is not repeated if the caller then talks over the reference.
- A phrase not synthesised within 10 s (`SYNTHESIS_LIMIT`) is given up and counts as lost.
- The line "I'm back with you" and observer notices are not said again if the connection drops while they play.
- Piper runs in a thread: cancelling discards the result, but the CPU work for that phrase still finishes.
- Twilio may still hold audio that LiveKit counts as played, and a frame in flight can arrive after `clear`.
- `agent_state` returns to listening between phrases. `playback.busy` keeps prompts and audio checks out of the gaps.

## Browser check
`tests/browser/voice-local.mjs` measures the received audio and waits for 1.5 s of silence, so no playback signal or
Patient.tsx change is needed. `node voice-local.mjs early` says yes during the offer: the readback must stop, the offer
must repeat, no stopped speech may come back, nothing may be booked, and a second yes must book exactly once.
