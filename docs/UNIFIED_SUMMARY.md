# Vocura Unified on one page

| | |
|---|---|
| Branch A | `charan's-branch` at `52a375a` |
| Branch B | `feature/vocura-2.0-plus-s` at `8fecf60` |
| Where the work is | the working folder of `charan's-branch`. HEAD is still `52a375a`. Nothing is committed, pushed or put on the running site. |

## What was built

The conversation, the safety checks and the hospital connection of A now run under the call controller of B. A booking, a move or a cancellation is only written when the caller heard that exact offer to its end and then said yes. Everything about that decision is kept in order and can be replayed.

- **Added:** `services/api/control/`, tests `test_control.py`, `test_control_reducer.py`, `test_control_sequences.py`, `test_holds_up.py`, `voice/test_control_link.py`, and these documents.
- **Changed:** the turn handling and booking code in `services/api`, `schema.sql`, `services/voice/worker.py` and `outcome.py`, `compose.yaml` and `.env.example` (`VOCURA_CONTROL`), and six older tests. The reasons are in the [audit](BRANCH_INTEGRATION_AUDIT.md).
- **Removed:** nothing.
- **Database:** three new tables, a few functions and one new column each in two tables. See [migration](MIGRATION_AND_ROLLBACK.md).
- **Switched off or left out:** B's own conversation engine, memory, model router and speech router.

## Results

1,718 automatic tests pass, after a [second round of fixes](HARDENING_REPORT.md). On 40 unseen conversations it passes 30, exactly as many as before. All dangerous test sentences reach a person. Too many ordinary ones do too. Numbers are in the [test report](TEST_AND_BENCHMARK_REPORT.md).

## Is it ready?

| For | Answer |
|---|---|
| The hackathon demo | Yes, with made-up patients. Rehearse the exact sentences, because some ordinary ones ring as an emergency. |
| More testing with people | Yes |
| A pilot with real patients | **No.** It needs a clinician to review the safety rules, far fewer false alarms, an outside security test, and a longer run under real use. |

## Try it yourself

This updates the site on this computer. Make a backup first, as the [migration page](MIGRATION_AND_ROLLBACK.md) says.

```powershell
docker compose up -d --build api
```

```powershell
docker compose up -d --build voice
```

Then, at http://localhost:5173 with the staff screen open at http://localhost:5173/staff:

1. Start a call and say: "I'd like to see a General Medicine doctor tomorrow."
2. Give a made-up mobile number, name and date of birth.
3. When a time is offered, talk over it with "yes" before it ends. **It must not book.** It reads the time again.
4. Hear it to the end and say "Yes, book it." **It must say it is confirmed**, and the visit must be in the staff book.
5. Ask: "What are the visiting hours?" It must answer and not ask for your number.
6. Say: "Can I talk to a person?" Accept on the staff screen. **Vocura must stop talking.** You should hear each other.
7. Start a new call and say: "My father has fallen down and is not waking up." **The staff screen must ring as urgent.**

To see what the controller recorded:

```powershell
docker compose exec api python -m control.gate
```

`differs` must be empty.

## Needs your decision

- Commit and push to `charan's-branch`.
- Update the running site.
- Find a clinician who can review the safety rules. The false alarms cannot be reduced responsibly without one.
