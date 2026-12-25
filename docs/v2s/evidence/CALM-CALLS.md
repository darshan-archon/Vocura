# Evidence: false urgent alarms and answers that are not the detail asked for

Date: 2026-12-25. The changes are in shared code, so both engines get them. Legacy stays the default.

## Causes
- **False alarms.** The model screen has one label, "staff", for an emergency and for any question a person should answer. Every "staff" was paged as urgent. Only the word "staff" itself was a rule: "I don't want to talk to staff" was read as a request for staff.
- **The security code question** compared every sentence with the code. "I want to reschedule" used up one of three attempts. A patient number at the birth date question also counted as a miss.
- **"Say yes confirm to book".** A caller who repeated exactly that was screened by the model, not booked, and could be paged as urgent. This was in both engines before.

## Changes
| Caller says | Now |
|---|---|
| "nobody ever helps me", "mujhe samajh nahi aa raha kya karna hai" | Staff, not urgent |
| "what medicines should my mother take" | Staff as a clinical question, not urgent |
| "I don't want to talk to staff, just tell me the visiting hours" | The visiting hours |
| "I want to reschedule" or "I don't know the code" at the code question | Where the code is, up to three times, then staff. No attempt is used |
| Wrong digits at the code question | Still an attempt. The third wrong one goes to staff |
| A code in Devanagari number words | Read as digits |
| "already registered", "patient number ..." at the birth date question | Why the birth date is needed. No miss is counted |
| "yes confirm to book" | Books. No other wording was added |

Only whole known sentences are calmed. One more word leaves the model in charge. If the caller is already waiting for staff, the model screens these sentences as before and can make the request urgent.

## Review
One independent reviewer, three rounds.
1. Three blockers: "yes" to a new question, "is anyone unwell", booked or moved a visit; "no staff, only the manager" lost the request for a person; the code question could repeat for ever.
2. One blocker in the same new question: "theek nahi hai" was taken for "nobody is unwell". The question was removed.
3. One blocker: a waiting caller's sentence skipped the model, so it could not become urgent. Fixed as the reviewer proposed, with a test. **This last fix was not reviewed again.**

A rule that treated a question about a blood sugar of 100 to 300 as not urgent was written and removed: no clinical threshold without a clinician.

## Results on the final code
- API 1,250 of 1,250 at both limits (3 expected failures), voice 333, hospital 39, lab 9. Shadow comparison OK. Images match the source.
- 30 practice conversations, same for both engines: legacy 23, event 25, event with natural replies 26. Unchanged.
- 68 unexpected answers: **legacy 13, event with natural replies 63.** Legacy had 14 before: A-code-01 now fails the check that a question is not repeated in the same words, although its reply is the new explanation.
- Live synthetic calls on legacy, one each: book, hindi, mixed pass. The event engine had no live call, because its promotion is paused.
- The model was slow that day: 58% of it fitted on the graphics card, because desktop programs used the rest.

## Known limits
- Other wordings of the same questions and complaints can still raise a false alarm. The real cause, one label for two things, is still there.
- "ek do teen char paanch chhe" at the code question is not read as a code, and that question can repeat until the code expires. This was so before.
- "I don't want to talk to staff, just tell me who can see me" depends on the model.
