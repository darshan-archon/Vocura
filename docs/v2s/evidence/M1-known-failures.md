# M1 evidence: the six known failures, measured on the legacy engine

Date: 2026-12-22. Base `c4446dd`. No application code was changed. Real `qwen3.5:4b` was used only for the misheard words. The rest uses the hospital stand-in and mocked browser routes.

| Failure | What happens today | Status |
|---|---|---|
| Interruption during an offer | "Yes" over an offer books nothing and a fresh "yes" books once. After "um", "hmm", "wait", "sorry" or "hello", a "yes" books only if the time was read again. LiveKit 1.9.1 interrupts the playing reply before our code sees the words (read in its source). | Protected in the API. No live audio run |
| Lost reply | Retrying the turn, or looking up its outcome, returns the same booking. If the hospital books and its answer is lost, the lookup finds that one booking. | Protected |
| Welcome while queued | A returning caller is welcomed back after waiting, and keeps a dropped request after giving up in the queue. | **2 gaps**, below |
| Stale desk status | A refused connection shows the offline warning after 1.8 s. A server that accepts and never answers takes 8.0 s. The desk recovers and shows no false connection. "Accept and talk" stays clickable on old data. | **Slow warning** |
| Model timeout | With the timeout cut to 0.5 s, the turn ends inside its limit, nothing is booked, and urgent words skip the model. | **1 gap**, below |
| Short "paying" | Correct text is answered. Whisper's mistakes are not, see below. | **2 gaps**, below |

## Open gaps

1. A caller who finished a booking, called again and gave up in the queue loses the "check before repeating a request" warning on the next call. This could lead to a repeated request. `resume.latest` sees only the newest call.
2. A new caller who never got a line is treated as a returning caller, so the first-call hint is skipped.
3. One slow model answer sends a routine question ("Do you have a play area for small children?") to staff, with no second try. This is the current safe default.
4. "What about peeing?" (heard for "paying") raised an **urgent** staff request in 2 runs. In a first run the safety check failed and it went to staff as non-urgent.
5. "What about peen?" (heard for "pain") did **not** reach staff in 3 of 3 runs. The caller got "Would you like to continue, ask a question or pause here?" This is a possible missed symptom.

Gaps 1 to 3 are `expectedFailure` tests. When one is fixed, the suite fails until its marker is removed. Gap 5 prints `OPEN GAP` in the replay.

## Where the checks are

- `services/api/test_known_failures.py`: 11 tests, 3 expected failures.
- `tests/replay_misheard.py`: run with `v2s.sh replay replay_misheard.py`.
- `tests/browser/stale-desk.mjs`: run with Node after a web build.

## Suggested owners

Gaps 4 and 5 belong to M5 (speech) and M6 (asking the caller to repeat an unclear word). Never fix them by rewriting possible symptom words into billing words. Gap 3 belongs to M4 and M6. Gaps 1 and 2 belong to M3. The slow desk warning belongs to M7.
