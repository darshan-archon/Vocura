# M8.1 wiring: a controlled trial of remote recognition

**Status: simulated only and not connected.** No real service was called, no real key was read, nothing was spent. The
fake proves the contract. It says nothing about Sarvam's accuracy, delay, price or receipts.

**Do not apply any snippet below before the owner approves in writing** the service, region, synthetic material, session
permission, key names, both caps, deadline and kill switch (plan, M8.1). None is needed for the local system. Until then the
worker calls `speech_router.Settings.read()` with no registered service, so any remote **`V2S_*`** speech setting stops it from
starting.

**This is not a statement about the whole product.** The older `STT_PROVIDER=sarvam` path in `worker.py` is separate. It is the
default in the main `compose.yaml`, it sends the caller's audio and the replies to Sarvam, and it has none of the checks below:
no approval, consent, stage, cap or kill switch. `hybrid` has only its own seconds limit and privacy check. M8.1 does not change
either. Only the lab (`tests/v2s`) forces `STT_PROVIDER=local` and `V2S_REMOTE_SERVICES=none`.

## What exists
- `engine/speech_router.py`: `Settings` (local unless a service is registered, enabled, chosen and has both caps), `Policy`,
  `Heard`, `Route` (one per call).
- `engine/remote_speech.py`: `read_approval`, `Ledger` (SQLite, shared by worker processes), `Sarvam` (adapter over
  `sarvam_rest.transcribe`), `Trial` (a `Route` in the shape of `LocalRecognizer.cloud`).
- `sarvam_rest.py`: `transcribe` accepts an open connection. Without one it works as before.
- `sarvam_keys.py`: third key name, `configured(env, names)`, and `Key`, which hides itself when printed or formatted.
- No variable pause after the caller stops. The teammate's `pauses.py` needs words before the turn ends, which neither the local
  recognizer nor the one-shot Sarvam transport gives, and the review found wrong waits in it. It was removed. Reconsider it
  only with an approved streaming provider.

## How the route decides
- The adapter connects first. A provider receives the key and the audio only from `release()`, which checks again: feature, approval file, kill switch,
  stage, consent, synthetic material, same policy as when the words were spoken, key name still approved, both caps, deadline.
  The server is asked (`authorize`) before each key. The policy is read once more after the reply, before the words are used.
- Any refusal, timeout or odd reply gives one local pass on the same audio, or `repeat=True` if there is none.
- HTTP 402 moves to the next approved key. Everything else (401, 403, 429, 5xx, timeout, lost internet, bad reply) keeps the
  rest of the call local. There is no retry. A reply without words gets a local pass but does not end the trial.
- One reservation per utterance, made before sending. 401, 402, 403 and 429 cost nothing. An unknown charge, a timeout or a
  crash keeps the full reservation. A charge above its reservation stops all later remote calls until someone looks.
- If a cost cannot be recorded, that call stops sending at once and its answer is not used. The row stays open, and after 60 s
  an open row stops every call. A worker that crashed while sending has the same effect. To resume, compare with the provider's
  receipt, then set `amount` and `settled = 1` on that row (or `overrun = 0` after a charge above its reservation).
- A missing spend file is an error, never a fresh start. The day changes at midnight UTC, which is 05:30 in India.
- The same utterance is never sent twice, even after a cancelled attempt or a worker restart.

## Approval file (read before every send)
`touch <file>.stop` beside it is the kill switch. **Mount the whole directory read-only, not the file alone.** With only the file
mounted, the `.stop` file never reaches the container and the switch does nothing. Before a trial, test it from the host: create
the `.stop` file, then check with `docker exec` that the voice container sees it and that the next utterance stays local. If the
switch cannot be read, it counts as on. Values here are examples, not a price list.
```json
{"service": "sarvam", "region": "...", "reference": "who approved it, and where that is written",
 "fixtures": ["set-a"], "credentials": ["SARVAM_API_KEY"], "currency": "INR", "rate_card_date": "2026-12-23",
 "price_micro_per_second": 0, "per_call_micro": 0, "per_day_micro": 0, "seconds": 3, "expires": "2026-12-31T18:00:00+05:30"}
```
The zeros refuse. `seconds` is limited to 4. The lower of these caps and `V2S_MAX_REMOTE_COST_PER_CALL/DAY` applies.

## Snippets, not applied and not run
Applied and tested already: `sarvam_rest.py` and the adapter (they connect before `release()`). For the rest, only `Trial`
inside the real `LocalRecognizer` is tested (`test_engine_remote_speech.Recognizer`).

**1. `worker.py`, `Receptionist`.** Audio waits in a queue while an earlier part is decoded, so the policy at decoding time
may not be the one it was spoken under. The safe rule: once a call has left the public stage, its trial is over.
`Route` compares only the policy it is given, so this rule is what catches public, private, public again.
```python
# __init__
self.trial_over = False
self.trial = {}                       # {"consent": true, "fixture": "set-a"} from the API

# apply_privacy, after `digits = ...`
self.trial = data.get("remoteTrial") or {}
if self.private or digits:
    self.trial_over = True

# listen_for, first line
self.trial_over = self.trial_over or digits

# monitor_transfer, in `except (httpx.HTTPError, ValueError):`, before `self.transfer_known = False`
self.trial_over = self.trial_over or self.transfer_known

def remote_policy(self):              # also read from the sending thread: no awaits, no changes
    if self.trial_over or not self.cloud_allowed():
        return speech_router.Policy("identity")
    return speech_router.Policy("public", self.trial.get("consent") is True, self.trial.get("fixture"))
```
If the control link (M7) sets `transfer_known = False` anywhere else, it needs the same line.

**2. `worker.py`, `speech_providers`:** add a parameter `cloud=None`, and replace `cloud = None` with nothing.

**3. `worker.py`, `entry`,** before `speech_providers(...)`; pass `cloud=cloud` to it:
```python
settings, cloud = speech_router.Settings.read(registered=("sarvam",)), None
if settings.stt != "local":
    route = speech_router.Route(
        ctx.room.name, settings, None, remote_speech.Sarvam(os.environ["V2S_STT_REGION"]),
        approval=lambda: remote_speech.read_approval(os.environ["V2S_STT_APPROVAL"]),
        ledger=remote_speech.Ledger(os.environ["V2S_SPEND_DB"]),
        policy=lambda: receptionist.remote_policy(), authorize=lambda: receptionist.authorize_audio())
    cloud = remote_speech.Trial(route, lambda: (receptionist.utterance, receptionist.remote_policy()))
```
After `receptionist.recognizer, receptionist.speaker = ...`: `if cloud: recognizer.set_language(language)`, or a Hindi call
starts with the English hint. The existing `recognizer.cloud.allowed = ...` lines stay.

**4. `worker.py`, startup:** `settings = speech_router.Settings.read(registered=("sarvam",))`, and refuse if
`settings.stt != "local"` and `check_startup() != "local"`. The older `hybrid` and `sarvam` paths have none of these checks.

**5. Setup, once:** `python -c "from engine.remote_speech import Ledger; Ledger('/speech-budget/remote.sqlite3').create()"` in the
voice container. It refuses if the file exists. Never run it at startup, or a deleted file would reset the caps.

**6. API:** the state behind `/internal/calls/{id}/transfer` (and `FACTS` in `reception/control_stream.py`) needs `remoteTrial`,
written only by a lab or staff action for a synthetic session, never by the caller's page. Missing means no.

**7. Compose and lab guard:** a separate approved override would set `V2S_STT_REGION`, `V2S_STT_APPROVAL`,
`V2S_SPEND_DB=/speech-budget/remote.sqlite3`, `STT_PROVIDER=local` and the `V2S_*` values. `V2S_STT_APPROVAL` is a file inside
the mounted directory. `tests/v2s/guard.py` refuses all of that today, which is right.

## Known limits
- The checks run after the connection is open and before the first byte. Bytes already sent cannot be recalled, and an upload that
  began before the deadline is not cut off by it. A withdrawal during a slow reply discards the answer, but only when the reply or the
  deadline arrives (at most 4 s).
- A synthetic label cannot detect a surprise identifier in the audio. That is why only approved synthetic material may be used.
- In an outage every new call waits for one deadline before it goes local. There is no pause shared between calls.
- `sarvam_rest` reports neither usage nor the language heard, so cost is the estimate (whole seconds, rounded up) and the
  language is the one selected for the call. Compare the ledger with the provider's receipt by hand.
- API and voice keep separate spend records. The daily cap applies to recognition only.

## Only an approved trial can show
Word errors on names, digits and mixed Hindi against the local recognizer on the same audio; real delay and how often the
deadline is missed; the real price, rounding and receipt; whether 402 really is free; the region that serves the request; and
a return to local after a real outage.
