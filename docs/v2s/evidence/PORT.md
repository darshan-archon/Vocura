# Evidence: urgent phrases, Hindi lines and taking back a staff request

Date: 2026-12-24. Base `57d3823`. Ideas from Charan's branch, rewritten here. No branch was merged. Wiring notes: `docs/v2s/PORT-WIRING.md`.

## What changed for a caller

- More ways of describing an emergency reach staff at once, in English, Hindi and Hinglish.
- "Chest pain, not at all" counts as a denial only when nothing but a booking request follows. "Papa doesn't have the pain, I do" is urgent.
- "Cancel the staff request" or "back to reception" works while nobody has accepted it, but only for a plain request for a person. Anything clinical, urgent or unclear stays open, and staff see a note.
- A request for a person mixed with other words goes through the safety screen first, and then to staff.
- 95 more Hindi replies, and stricter removal of private details from logs.

`hindi_voice.py` (more natural spoken Hindi) is included but nothing calls it yet.

## Independent review

Two passes. The only sentences less urgent than before are complete denials of chest pain. The second pass found one gap, a bare "hai" after a denial. It was fixed, and five phrases were added as tests.

## Tests

This run also covers the live link fixes in `M7.md`.

| Suite | Result |
|---|---|
| Lab / voice / hospital | 9, 331 and 39 passed |
| API, default and raised limits | 1,079 ran in each, all OK (3 are expected failures) |
| API, `V2S_ENGINE=shadow` (extra run) | 1,079 ran, all OK (3 are expected failures) |
| 30 development conversations, replayed | No conversation got worse |
| `release` | Images match the source |
| Live calls `book`, `early`, `hindi`, `mixed`, `drop` | Passed. Silence after an interruption took 645 ms (target 250 ms, see M5) |
| Live call `back` | Passed. The caller asked for staff, took it back by voice, then booked on the same call |

Speech recognition took 9.6 s in the `mixed` call, against 2.1 to 2.7 s in an English one. Hindi turns are slow in general; see M8.2.

## Limits

- "I'm shaking, I need an operator" goes to staff without being marked urgent, as before.
- **A clinician must check** the warning lists, the "long ago" and history rules, and the denial rule (`PORT-WIRING.md`, section 3).
- **A Hindi reader must check** the 95 new lines.
