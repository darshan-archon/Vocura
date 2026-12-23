# For the clinician who reviews Vocura

Nobody with clinical training has reviewed these rules yet. All of them must be read, and changed where needed, before a
real patient uses Vocura. Each one can be tried by typing on the patient page.

| # | What Vocura does now | Where | Please decide |
|---|---|---|---|
| 1 | Fixed urgent phrases (chest pain, breathlessness, one-sided numbness, a crooked face, a fall and unable to move, sudden loss of sight, heavy bleeding, wanting to die; English, Hindi, Hinglish) ring every staff desk at once. | `services/api/routing.py`, `safety.py` | Is anything missing, or too wide? |
| 2 | The language model then checks every other sentence for urgency. It is over-cautious: "I cut my finger while cooking" goes to clinical staff, and some garbled sentences about pain are treated as urgent. We left this as it is. | `main.urgent_screen` | Is this the right side to err on? |
| 3 | Everyday complaints (headache, a cold, fever, itching, a sprained ankle) are not sent to staff. Vocura names a department, says it cannot give medical advice, and offers a doctor or a member of staff. | `services/api/department_guide.py`, `hospital_desk.py` | Which of these should always reach a person? What about fever in a baby or in pregnancy? |
| 4 | When the department is not clear, Vocura suggests General Medicine first. | `services/api/orchestrator.py` | Is that right for every hospital? |
| 5 | Questions about medicines, doses, results or "is it serious?" are not answered. They are passed to clinical staff. | `services/api/contextual.py` | Is the wording right, in both languages? |
| 6 | Mild symptoms can be booked without staff if the caller only wants to be seen. | `routing.wants_to_be_seen`, `test_seen.py` | Which symptoms may do this? |
| 7 | Three kinds of short answer skip the model's urgency check (not the fixed phrases): plain agreement, short answers such as "it's for my mother", and a name on its own. `VOCURA_SCREEN_EVERY_ANSWER=1` turns the first two off. | `services/api/steps.py`, `safety.py` | Is this acceptable? |
| 8 | An urgent caller hears that a staff member has been requested, to stay on the call, and to call 112 if it is an emergency. Vocura never says a person has joined until one has. | `services/api/main.py` | Is the wording right? |
| 9 | Hospital guides (what to bring, fasting, visiting) are invented for the demo. | `services/api/knowledge/` | Replace with approved text. |
| 10 | Some plain sentences about a mild problem ("my lower back has been aching", "दो दिन से कान में दर्द है", "I need to get my eyes seen, who do I meet?") are passed to clinical staff instead of being offered a doctor. Found with 99 new conversations; we did not loosen it ourselves. | `main.urgent_screen` | Which of these may go straight to a booking? |
| 11 | A question that only mentions the emergency department ("what is the difference between OPD and emergency?") is treated as urgent. | `services/api/routing.py` | Keep it this way? |
