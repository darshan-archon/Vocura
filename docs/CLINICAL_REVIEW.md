# For the clinician who reviews Vocura

Nobody with clinical training has reviewed these rules yet. All of them must be read, and changed where needed, before a
real patient uses Vocura. Each one can be tried by typing on the patient page. The test sentences were all
invented by the makers, and there are few of them: passing them is not evidence of clinical safety.

| # | What Vocura does now | Where | Please decide |
|---|---|---|---|
| 1 | Fixed urgent phrases (chest pain, breathlessness, one-sided numbness, a crooked face, a fall and unable to move, sudden loss of sight, heavy bleeding, wanting to die; English, Hindi, Hinglish) ring every staff desk at once. | `services/api/routing.py`, `safety.py` | Is anything missing, or too wide? |
| 2 | The language model then checks every other sentence for urgency. It is over-cautious: "I cut my finger while cooking" goes to clinical staff, and some garbled sentences about pain are treated as urgent. We left this as it is. | `main.urgent_screen` | Is this the right side to err on? |
| 3 | Everyday complaints (headache, a cold, fever, itching, a sprained ankle) are not sent to staff. Vocura names a department, says it cannot give medical advice, and offers a doctor or a member of staff. | `services/api/department_guide.py`, `hospital_desk.py` | Which of these should always reach a person? What about fever in a baby or in pregnancy? |
| 4 | When the department is not clear, Vocura suggests General Medicine first. | `services/api/orchestrator.py` | Is that right for every hospital? |
| 5 | Questions about medicines, doses, results or "is it serious?" are not answered. They are passed to clinical staff. | `services/api/contextual.py` | Is the wording right, in both languages? |
| 6 | Mild symptoms can be booked without staff if the caller only wants to be seen. | `routing.wants_to_be_seen`, `test_seen.py` | Which symptoms may do this? |
| 7 | Three kinds of short answer skip the model's urgency check (not the fixed phrases): plain agreement, short answers such as "it's for my mother", and a name on its own. `VOCURA_SCREEN_EVERY_ANSWER=1` turns the first two off.  The meaning of a short answer depends on what came before it, so these answers are now also read together with the caller's last lines (row 29). | `services/api/steps.py`, `safety.py` | Is this acceptable? |
| 8 | An urgent caller hears that a staff member has been requested, to stay on the call, and to call 112 if it is an emergency. Vocura never says a person has joined until one has. | `services/api/main.py` | Is the wording right? |
| 9 | Hospital guides (what to bring, fasting, visiting) are invented for the demo. | `services/api/knowledge/` | Replace with approved text. |
| 10 | Some plain sentences about a mild problem ("my lower back has been aching", "दो दिन से कान में दर्द है", "I need to get my eyes seen, who do I meet?") are passed to clinical staff instead of being offered a doctor. Found with 99 new conversations; we did not loosen it ourselves. | `main.urgent_screen` | Which of these may go straight to a booking? |
| 11 | A question that only mentions the emergency department ("what is the difference between OPD and emergency?") is treated as urgent. | `services/api/routing.py` | Keep it this way? |
| 12 | More fixed urgent phrases: something harmful swallowed (bleach, phenyl, Harpic, a button battery, a coin), a whole strip of tablets, an electric shock, signs of a stroke (slurred speech, a crooked face, one side weak or numb), strange breathing. They went to staff before; now they go as urgent. | `MORE_FLAGS` in `services/api/safety.py` | Anything missing, or too much? |
| 13 | When the language model cannot answer, only sentences made wholly of ordinary words ("Where is the pharmacy?") are answered. Everything else goes to a person, with the 112 line. | `orchestrator.every_word_known`, `test_unchecked_speech.py` | Is this the right side to err on? |
| 14 | Every reply that sends a health question to clinical staff now ends "If it is an emergency, call 112." | `department_guide.CLINICAL` | Is the wording right, in both languages? |
| 15 | A caller who asks "Is it booked?" is answered from the booking record without waiting for the model's urgency check. The fixed urgent phrases are still checked first, and only the whole question counts ("did it go through his hand?" does not). | `services/api/booking_check.py`, `test_booking_check.py` | May these questions skip the model's check? |
| 16 | Someone waiting for staff who says something urgent hears "I have told the staff that it is urgent. Please stay on the call. If it is an emergency, call 112." Before, they heard nothing. | `main.while_waiting` | Is the wording right? |
| 17 | An emergency said together with an ordinary question ("he took 20 pills, and is there parking?") used to be filed under the question. Now the part that is not an ordinary question is checked on its own. Measured on sentences written for it: 23 of 40 were treated as urgent before; on two fresh sets afterwards 25 of 30 and 18 of 20, with 1 false alarm in 50 ordinary sentences. | `main.urgent_screen`, `orchestrator.unread_part`, `test_mixed_emergencies.py` | Read the misses below. |
| 18 | More fixed urgent phrases for the same reason: five or more tablets, turning blue, fits, paralysis, bad burns, labour, bleeding in pregnancy, sweating with chest or jaw pain, a tight or heavy chest, a floppy baby, sudden loss of speech or sight, very low sugar, near drowning, snake bite, confused speech. | `UNHEARD` in `services/api/safety.py` | Anything missing, or too much? |
| 19 | If that part is a health worry but not an emergency, it goes to clinical staff, unless every word in it is an everyday one ("my knee is a little stiff"); then a department is offered. | `orchestrator.EVERYDAY_WORRY` | Which words belong on this list? |
| 20 | When a caller sounds faint, Vocura asks "Can you hear me?". A plain answer to the question it had asked before now carries on the call, after every safety check. Unclear words, or worrying ones, still bring staff. A bare "yes" never books anything there. | `steps.answers_us`, `test_spoken_findings.py` | Is this the right side to err on? |
| 21 | Speech that was already there before the caller spoke, and at least 10 dB quieter, is taken as other people in the room and not as the caller fading away. | `services/voice/acoustics.py` | Could this hide a caller whose voice is failing? |
| 22 | The voice service lets through only the voice near the phone. If a faint voice keeps being cut off beside louder ones, the filter now opens for 15 seconds and Vocura asks "Can you hear me?"; no answer brings staff. Measured with mixed recordings: next to a crowd, a caller as loud as the crowd is still not heard at all until this opens. In a quiet room a weak voice passes. | `services/voice/background.py`, off with `VOCURA_NEAREST_VOICE=off` | Is this enough? Someone calling for help from across a room may still not be heard. |
| 23 | After the usual check, the model is asked one more question: does somebody need help now? It can only make a call more urgent. How sure it has to be was chosen on invented sentences. | `services/api/danger.py`, `main.second_look` | Are the marks and the examples right? |
| 24 | That second question is skipped for a sentence made only of "who, which part of the body, which doctor, which day" words. Chest, heart, head, breath and blood are not on the list. | `orchestrator.VISIT_WORDS` | Does any word on the list not belong there? |
| 25 | When the check hears a health matter and part of the sentence is not understood, clinical staff get the call; the ordinary half is not answered on its own. | `orchestrator.leaves_part_out` | Is this the right side to err on? |
| 26 | A sentence of at most ten words that is only about the conversation ("I didn't get that", "can I say it in Hindi?", "one minute, let me ask him") skips the model's urgency check, not the fixed phrases. Before, the model rang staff for some of these. "Don't tell him", "I can't speak" and any word outside the list are still checked. | `orchestrator.TALK_ABOUT`, `test_on_behalf.py` | Could any sentence made only of these words be a call for help? |
| 27 | A short answer made only of words such as "he is my father" or "why do you ask?" skips the second question of row 23. The usual check still reads it. | `orchestrator.SMALL_WORDS` | The same question. |
| 28 | Knowing a patient's number and date of birth, or saying "I'm his son", is no longer permission. The backend decides: a child only by a parent or guardian; an adult by close family or a carer, marked for staff as "Nobody has checked this with the patient"; anybody else only with a code sent to the patient's own phone. Gynaecology, psychiatry and similar departments need that code from family too, and for a child a person decides. **Two limits:** a caller who says they are the patient, or the parent, is believed. | `services/api/permission.py`, checked again in `hospital_link.book` | Hospital policy, not only clinical: should close family need the code too (`VOCURA_FAMILY_BOOKING=code`)? Which departments are sensitive (`VOCURA_SENSITIVE_DEPARTMENTS`)? From what age may a young person book alone? |
| 29 | An emergency told in pieces ("my father took his tablets", then "all twenty of them") is read together with the caller's last three lines from the last four minutes. A plain "yes" to a question of ours about breathing, pain or bleeding rings too. It can only make a call more urgent. | `services/api/pieces.py`, `test_pieces.py`, `tests/safety_sentences/pieces.json` | Are three lines and four minutes enough? |
| 30 | **This one makes a call less loud.** A danger word that is plainly denied ("she is not having chest pain") or plainly months or years old ("a stroke in 2020") no longer rings as an emergency; the model's checks still read it, and if they find nothing the call goes to clinical staff as a question. Self-harm, poison, tablets, "not breathing", and any sentence with but, now, again or still in it keep ringing. | `services/api/not_now.py`, `test_not_now.py` | Read this row first. Should any denied or past event still ring? |
| 31 | "What if he has a stroke?" and questions about the emergency department still ring, on purpose: frightened people ask that way. | `not_now.GUARD` | Keep it this way? |
| 32 | Staff see four levels: possible emergency, needs prompt attention, health question, routine request. The first is decided by the checks above. The rest is one table and only sets the label and the order on the desk. | `services/api/urgency.py` | Which reasons and which signs belong to which level? |
| 33 | Three different mild symptoms in the caller's recent lines move a call up to "needs prompt attention". So does one worrying sign (sudden, severe, getting worse, a baby, pregnancy, a fall). | `urgency.SYMPTOMS`, `urgency.WORRYING` | Is three right? Which combinations are emergencies? |
| 34 | A caller who waits in silence used to hear nothing more. Now, if nobody has joined, an urgent caller is told after 25 quiet seconds and then every 45 that nobody has joined yet, that Vocura cannot send an ambulance, and to call 112. Others hear after 60, then every 90, that staff have not picked up. | `NOBODY_YET` in `services/voice/worker.py` | Are the words and the seconds right? |
| 35 | A reply written by the model is thrown away if it gives advice about medicine, food or waiting, names a condition, says "it's not serious" or "you'll be fine", claims to be a doctor or nurse, or says help is on its way, unless the hospital's own text says it. The approved sentence is used instead. | `voice.UNSAFE`, `test_listening.py` | Is anything missing? |

## Five areas to go through with a clinician

| Area | What happens now | What is not covered |
|---|---|---|
| Denial and history | Rows 30 and 31 | Long or unusual sentences. They ring, which is the safer mistake |
| Callers who need more care: a child, an older person, someone confused or barely able to speak | Unclear speech twice, or no answer to "Can you hear me?", brings staff. A child is never booked alone if the record says they are under 18 | Vocura does not judge age or confusion from a voice. A child calling for a parent is treated like anybody else |
| Several mild symptoms together | Row 33, and row 29 across turns | Which combinations matter. The list was not written by a clinician |
| What an emergency caller hears | Told to call 112 at once, then row 34 while they wait. Staff phones ring after a minute if `PAGER_URL` is set | **Vocura does not call 112 or an ambulance.** Nothing can make a person answer |
| Weak voice, speech or hearing difficulty | Row 22. The answers are also written on the caller's screen, and typing works for the whole call | Speech that the speech company cannot recognise. Not tried with real people. On a telephone there is no screen |

## The emergency wording, both languages

Please read each pair together: they must say the same thing, and be as easy to follow in both.

| When | English | Hindi |
|---|---|---|
| Something urgent was said | I hear that you need urgent help. I have requested a staff member. Please stay on the call. If it is an emergency, call 112. | मैं समझ रही हूँ कि आपको तुरंत मदद चाहिए। मैंने स्टाफ के कर्मचारी को इस कॉल पर जुड़ने के लिए बुलाया है। कृपया कॉल पर बने रहें। आपात स्थिति हो तो 112 पर कॉल करें। |
| Something urgent while already waiting | I have told the staff that it is urgent. Please stay on the call. If it is an emergency, call 112. | मैंने स्टाफ को बता दिया है कि यह ज़रूरी है। कृपया कॉल पर बने रहें। आपात स्थिति हो तो 112 पर कॉल करें। |
| Urgent, and nobody has joined | Nobody has joined the call yet. I am still alerting our staff, but I cannot send an ambulance. If it is an emergency, please call 112 now. | अभी तक कोई कॉल पर नहीं आया है। मैं स्टाफ को लगातार बुला रही हूँ, पर मैं एम्बुलेंस नहीं भेज सकती। इमरजेंसी हो तो कृपया अभी 112 पर कॉल करें। |
| Not urgent, and nobody has joined | I'm still here. Our staff have not picked up yet, but they can see your request. | मैं अभी भी यहाँ हूँ। स्टाफ ने अभी कॉल नहीं उठाया है, पर उन्हें आपका अनुरोध दिख रहा है। |
| A medical question | I can't give medical advice over the phone, but I've asked our clinical staff to help you. If it is an emergency, call 112. | मैं फ़ोन पर चिकित्सा सलाह नहीं दे सकती, लेकिन मैंने हमारे क्लिनिकल स्टाफ से आपकी मदद करने को कहा है। आपात स्थिति हो तो 112 पर कॉल करें। |
| Could not be understood | I could not hear clearly. I have requested urgent staff help. Please stay on the call. If it is an emergency, call 112. | मुझे साफ़ सुनाई नहीं दिया। मैंने स्टाफ को तुरंत मदद के लिए बुलाया है। कृपया कॉल पर बने रहें। आपात स्थिति हो तो 112 पर कॉल करें। |
| The voice sounds faint or stops | Can you hear me? Please respond. If I don't hear back, I'll ask staff to help. | क्या आप मुझे सुन पा रहे हैं? कृपया जवाब दें। जवाब नहीं मिला तो मैं स्टाफ को बुलाऊँगी। |

## Signs that ring only together (new, 25 December 2026)

These work without the model (`red_flags.py`). Each needs all of its signs, in English, Hindi or Hindi in Latin letters. A denied sign does not count, nor does something from years ago or a question about the hospital's services.

| Rings when somebody says | Please check |
|---|---|
| Chest pain, burning or pressure **and** sweating, jaw, left arm or breathlessness | Are other signs missing? |
| Black or bloody stool **and** giddy, weak, pale or fainting | Black stool alone does not ring |
| Vomiting **and** blood | |
| After a birth, bleeding **and** a lot of it or a pad soaked within the hour | Which amount |
| Pregnant **and** the baby has stopped moving | From which week |
| Coughing **and** blood, or pink froth | |
| Snake or scorpion **and** a bite or sting | Dogs are not included |
| Pesticide, rat poison or fertiliser **and** swallowed | Household cleaners are left to the model |
| Knife, bullet or rod **and** the trunk or neck; or "stabbed" | |

"No sweating and no jaw pain" rings by an older rule although it is a denial. It was left as it is, because making a rule quieter needs this review.

## Known gaps

Sentences the model still called a health question rather than an emergency (they reach clinical staff and hear the 112
line, but do not ring as urgent): a two month old with a fever of 104 who won't feed; eight months pregnant with a
terrible headache and seeing spots; a rash that does not fade in a very drowsy child.
