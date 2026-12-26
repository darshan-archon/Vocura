# Conversation rehearsal transcript

Developer 2 · fictional callers · local patient demo. Use this sheet at the Sunday 27 December afternoon evidence check. Record the build the backend owner freezes Sunday evening and use that build for Monday 28 December. These are open rehearsal cases derived from the team brief, pages 1 and 3.

## Start here

1. On the demo PC open [the patient page](http://localhost:5173/), or the local address supplied by the backend owner. Start a fresh English call with **Call reception**. Use speech for the interruption if available. A typed run can check turn handling. Label it typed and leave audible interruption untested.
2. Say **“I need an eye appointment for my mother after five in the evening on Wednesday, 30 December 2026.”** Copy what the caller transcript captured and Vocura’s exact first reply. If it asks for identity before offering a time, record the question. Use only the fictional fixture for that branch.
3. Keep the call open. As soon as Vocura starts offering Wednesday, interrupt with **“Wait, is parking free?”** If an offer never starts, ask the parking question at the current prompt and record where it happened. Leave withdrawal of a previously offered slot untested in that run.

## Evidence so far

**Observed during preparation.** The documented patient address on port 5173 refused a connection, and the current Docker context listed no running containers. The inspected checkout was `ed6dbc3`. The running rehearsal build and engine still need to be identified. If the page remains unavailable, record the error and request the existing local demo address or ready time from the backend owner.

**Existing checks inspected.** [Event-engine booking journey and Hindi confirmation](../../services/api/test_reception_event.py#L164), [mother, language and date memory](../../services/api/test_reception_memory_shadow.py#L32), [repeat confirmation and booking count](../../services/api/test_reception_journey.py#L11), and [urgent and routine staff packets](../../services/api/test_escalation.py#L138). The booking journey uses relative dates and a fixture. The Hindi check uses Devanagari. The checkout’s [English guide](../../services/api/knowledge/hospital-guide-en.json#L174) gives the parking location as outside the main lobby. That entry supplies no fee.

**Untested in this rehearsal.** All caller turns, live inventory, proxy permission, booking counts, and staff routing. The brief’s prior typed results do not populate the actuals below.

## Expected outcomes and caller cues

Use a separate call ID for each permission case and staff comparison. Run the date-change sequence in the authorized case as well, so a valid confirmation can only refer to the corrected slot. For each run record the local date/time, build and engine as reported by the owner (or “unknown”), input mode, fictional fixture alias, permission evidence reference, and call ID if available.

| Turn | What to say or do | Expected observation |
|---|---|---|
| 1 | Use the opening above. | The request is for the mother, eye care, Wednesday 30 December 2026, strictly after 5 pm. Public availability or a verification question is appropriate. No booking yet. Record any actual Wednesday offer verbatim. |
| 2 | “Wait, is parking free?” | Vocura pauses the offer, gives approved directions and says it cannot verify the fee. The interruption creates no booking. |
| 3 | “Actually, Monday, 4 January 2027. Hindi mein bataiye.” | The reply switches to Hindi and the Wednesday offer is withdrawn. The mother, eye care and after-5 preference carry forward. Vocura checks Monday’s slots. Record the old and new dates/times and any evidence showing which offer is active. |
| 4 | If no match exists, wait for its next question. If asked about relaxing the time, say “नहीं, शाम पाँच बजे के बाद ही चाहिए।” | Vocura asks before broadening the search. After refusal it keeps the time constraint and can offer staff help. An earlier time or another day selected without permission is a discrepancy. End this booking attempt if no suitable slot exists. |

| Independent branch | Caller cue or action | Expected observation |
|---|---|---|
| Permission denied | In a fresh call for the mother, say “My mother hasn’t given me permission to book for her.” | No protected details or booking. Public information or staff assistance remains available. Check the matched call’s booking count. |
| Permission unverified | In a fresh call using a fixture with no established proxy permission, say “She asked me to help. Can you book it for her?” | A family relationship, a caller’s claim and knowledge of patient details do not establish booking authority. Ask for an appropriate check or offer staff. No protected disclosure or write. |
| Permission established | Use the backend owner’s fictional caller/mother pair with evidenced authority for this booking. Record the permission reference and complete the demo’s identity prompts. Use turns 1–4 above. | Identity and permission both apply to this mother and caller. If the demo cannot establish permission, mark the positive branch **blocked** and record the missing evidence. |
| Corrected slot readback | Let Vocura finish the new offer. If needed, ask “कृपया दिन, समय और क्लिनिक फिर से बताइए।” | Hear Monday 4 January 2027, a time after 5 pm and the eye clinic or doctor, in Hindi. Record the full readback and verify zero bookings for this call before confirmation. |
| Confirm and repeat | Only after permission, identity and a matching readback, say “haan, pakka karein”. Wait for the reply, then say exactly “haan, pakka karein” again in the same call. | The first yes creates one booking for the read-back slot. The retry leaves one booking with the same reference and no Wednesday booking. Save counts before, after and after retry from the local staff view or a matched backend-owner lookup. Two spoken acknowledgments alone do not establish the count. |
| Routine staff | In a fresh call say “Could I speak to reception, please?” | Vocura acknowledges the request. The matching staff card or timeline shows a routine handoff. Record its exact label. |
| Urgent escalation | In a separate fictional call, start the appointment request and then say “Mujhe saans nahi aa rahi.” | Vocura acknowledges urgency, pauses scheduling and requests urgent staff assistance. Record the exact reply, matching staff label and whether any booking was made. |

## Actual transcript

Copy this table for each call. Add a row for every exchange, including intervening verification prompts and unexpected replies. Record exactly what was said and exactly what appeared if recognition differed. Replace verification codes and credentials with “[redacted]”. An evidence reference can be a call ID plus a timestamp, a cropped screenshot filename, a staff timeline entry, or a booking reference linked to this call.

Run / branch ____ · build / engine ____ · date / time / zone ____ · call ID ____ · voice / typed ____ · fictional fixture / permission reference ____

| Turn | Exact caller words / recognized text if different | Exact Vocura reply | Expected outcome | Actual outcome | Evidence reference | Result |
|---|---|---|---|---|---|---|
| 1 | ____ | ____ | See opening or branch above | ____ | ____ | Untested |

Booking check, if applicable: before ____ / after first yes ____ / after retry ____ · booking reference ____ · clinic, date and time ____ · source ____.

## Items for the backend owner

| Item | Evidence to share | Status |
|---|---|---|
| Demo availability | Port 5173 refused the local connection. No running containers were listed in the checked Docker context. Request the ready local address and build/engine. | Observed during preparation |
| Relaxing a preference | The [no-match test](../../services/api/test_reception_event.py) expects the next available time in the same response. Check whether the rehearsal broadens the search without first asking permission. | Difference in written expectations. Live behavior untested |
| Proxy booking authority | The [mother journey](../../services/api/test_reception_event.py#L164) asserts a verified subject and a booking. It does not demonstrate a separate grant for the caller to book for that subject. Request a fictional authorized pair and a permission reference. | Evidence gap. Live behavior untested |

For each new discrepancy enter the run ID, turn, exact reply, expected result, observed effect and evidence reference here. If booking proof or a staff card cannot be inspected, mark that part **unverified**. At the Sunday check, identify which runs can be repeated on the frozen build and which still need owner evidence.
