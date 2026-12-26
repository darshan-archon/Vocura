# Plan: a more natural and intelligent conversation

Draft of 2026-12-25 for the owner's approval. **Nothing here is built.** If the owner's architecture document says otherwise, that document wins.

## Goal
A caller can speak as to a person: several wishes in one sentence, corrections, unexpected questions, English, Hindi or both. Facts, identity, consent and bookings stay with the backend. Warning checks still run first.

## Where it is built
On the event engine, switched off for callers. Legacy stays the default and gets safety and correctness fixes only. Reason: on 68 unexpected answers legacy passes 13 and the event engine 63 (it was tuned on them). On unseen conversations they are equal, 30 and 29 of 40, so it is not ready.

## What holds it back today

| Finding | Where | Effect |
|---|---|---|
| The model gets the open question, the caller's words, the goal and the relation. The rest of the memory is prepared but not passed on | `planner.message`, `context_builder.build` | It cannot use "after five", "the same doctor" or what was already explained |
| Without a question in the turn, the model may name one meaning only. With a question, up to three subjects | `planner.schema` | "Move it to Friday, and is parking free?" is read only in part |
| The model writes no words. Replies come from prepared lines | `planner.LINES` | Correct, but stiff and repetitive |
| The safety screen has one label for an emergency and for any question for staff | `main.INTENT_PROMPT` | False urgent alarms |
| `qwen3.5:4b` reads about 100 tokens a second here and 58% of it fits on the graphics card. A plan may take 4.5 s, so its prompt is about 225 tokens | `evidence/M6.md` | More memory in the prompt makes it late. 9 of 14 plans were right |
| Of 12 replies the model wrote in Hindi, the checks refused 5 and several others were wrong. Median 8.4 s | `evidence/M6.md` | It cannot write Hindi replies for callers |

**The model and the machine are the main limit.** Steps 1 to 4 help with any model. Step 5 depends on step 2.

## Steps
Each step: tests first, both engines on the same scenarios, independent review, report. A step that does not improve its measure is not kept.

1. **Measure real failures.** Write about 40 practice conversations of the kinds in this plan (not from any locked set) and score both engines. Report understanding, repeated questions, wrong facts, false and missed alarms, and time.
   *Done when* both engines have a baseline on the same set.
2. **Choose the model from evidence.** Compare candidates on the same prompts: plan accuracy, written English and Hindi, safety screen, time. Start with the installed model, with and without the whole graphics card. Others need the owner's approval first (decision A).
   *Done when* there is a table and a recommendation.
3. **Separate "urgent" from "needs a person".** Give the screen two labels, and treat doubt as urgent. It runs in shadow first: callers still get today's behaviour while both answers are compared. Rules for clear warnings stay as they are.
   *Done when* false alarms fall, no warning in our sets is missed, and a clinician has agreed to the categories.
4. **Understand more in one turn.**
   - Up to three wishes or questions per turn, handled in order. At most one of them may change a booking, and it still needs its own yes.
   - Pass on the parts of the memory that matter for the turn: wishes so far, the doctor refused, what was already asked and explained, whether the last reply was heard. Values only: no names, numbers, birth dates, codes or earlier sentences.
   - Corrections replace the old value and end the old offer. If it is unclear, ask one short question.
   *Done when* the multi-wish, correction and memory conversations improve, and none of the 30 and 68 gets worse.
5. **More natural replies.** First, better use of prepared lines: acknowledge what was said, do not repeat, join two answers in one reply. Then let the model write the words around facts, with placeholders that the backend fills. A check refuses invented facts, medical advice, promises and the wrong language, and a prepared line is used instead. Offers, identity, consent, booking results and urgent messages keep fixed wording. English first, Hindi only if step 2 finds a model that can.
   *Done when* two bilingual people prefer the new replies in a blind comparison and no wrong fact was spoken.
6. **Interruptions and voice.** Continue sensibly after being cut off, and shorten the wait. Synthetic calls on both engines, then live calls by people.
7. **Decide on promotion.** A new unseen set by an independent author and live voice tests, both engines on the same scenarios.

Steps 1 and 3 do not wait for a model decision. Step 4 can start with the installed model, but prompt length limits it.

## Decisions for the owner

| | Question | Recommendation |
|---|---|---|
| A | Which models may be compared? The choices are the installed model only, downloading other local models, a machine with a larger graphics card, or a hosted model (paid, outside service, invented data only) | Allow one or two local downloads of similar size, and test a larger card if one is available. A hosted trial needs its own approval and a cost limit |
| B | Who is the clinician for step 3? | Name one before its labels reach callers. Shadow work can start without |
| C | Who writes the new unseen conversations? | Somebody who has not worked on either engine. Start now, because step 7 waits for it |
| D | Which two bilingual people score the replies in step 5? | Name them during step 4 |

## Not part of this plan
Changing the default engine, real patient data, remembering callers between calls, medical advice, looser consent, live hosting.
