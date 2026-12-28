"""Run inside the temporary hospital API with the paired model selected."""
from run import run, record, psycopg, cf, threading
import os

assert __debug__ and os.environ.get("VOCURA_CONVERSATION_ENGINE") in {"contextual", "legacy"}
book = "I want to book an appointment."
cases=[["I'm having a skin allergy. Which department should I visit?"],[book,"Actually, what documents should I bring for my first visit?"],["I need help with my mother's health."],["I need a dermatologist, and also want to know the consultation fees."],["I'm new to this hospital. I'm not really sure where to start."],[book,"Before that, can you tell me whether dermatology is available?"],["Do you guys have a skin specialist? I've been having rashes for a few days."],[book,"Actually, never mind. I just want to know where the hospital is."]]
for i, conversation in enumerate(cases, 1):
    run("audit-"+str(i), conversation)

import sys
if sys.argv[1:] == ["audit"]:
    sys.exit(0)

journeys = {
 "english": [book, "Why do you need my number?", "Before that, can you tell me whether dermatology is available?",
             "What do I need to bring?", "I'd rather not give that out.", "Where can I park?", "Thanks"],
 "hindi": ["हिंदी में बात करें", "मुझे डॉक्टर से मिलना है", "आपको मेरा नंबर क्यों चाहिए",
           "पहली बार आ रही हूँ, क्या मुझे किसी को साथ लाना होगा?", "क्या लाना है", "फीस कितनी है", "धन्यवाद"],
 "hinglish": ["Mujhe doctor se milna hai", "Aapko mera number kyu chahiye",
              "Mummy ka first visit hai, kaunse documents leke aana padega?",
              "fees aur parking batao", "English please", "Where is the pharmacy?", "Thank you"],
 "held": [book, "98765", "Can we put that on hold?", "Where can I park?", "Resume booking", "Yes", "43210"],
 "planning": ["I just moved here and have no idea how to plan my visit.",
              "My aunt is coming a long way and she's worried about being alone.", "the first one", "Thanks"],
 "family": ["My father wants an afternoon appointment but my mother prefers mornings.",
            "Let's talk about my mother first.", "Can I come along with her?"],
 "follow": ["Do you have a skin specialist?", "Yes please", "What should I bring?"],
 "withdraw": [book, "98765", "Never mind, where is the hospital?", "Where can I park?"],
 "pricing": ["How much does parking cost?", "I have a question about paying", "I can't breathe"],
 "mixed_warning": ["Mujhe fees batao, papa ko saans nahi aa rahi hai"],
 "staff": ["I'm new to this hospital", "Can I speak to a real person please?"],
 "unexpected": ["Can I bring my support dog to the waiting room?"],
 "interrupt": [book, "Before that, when is the pharmacy open?", "I'd prefer not to share my number."],
 "open": ["I'm trying to figure out the logistics for my mother",
          "We are both struggling to figure it out", "Could we bring a companion?"],
}
for case, turns in journeys.items():
    run(case, turns)
with psycopg.connect(dbname="hospital",autocommit=True) as db:
    def booked():
        return db.execute("""SELECT count(*) FROM appointments a JOIN patients p ON p.id=a.patient_id
             WHERE phone='9876543211' AND source='voice reception' AND status='booked'""").fetchone()[0]
    assert booked()==0
    run("new",["Please book a general medicine appointment.", "Tomorrow morning please.",
            "9876543211","Yes, that's correct.","My name is David Martin.","Yes, that's correct.",
            "April fourteen nineteen eighty five.","Doctor Anil Rao.","Yes, confirm.","Thank you."])
    record(case="hospital",confirmed=booked())
prompts = [
    "Can someone help me plan my first trip to the hospital?",
    "I'm coming from out of town for the first time and I am lost about the process",
    "My parents are travelling from afar and I'm making the arrangements",
    "I need a little guidance preparing for my aunt's visit",
    "I'm new here and do not know how to plan everything",
    "Could you walk me through getting ready for a first visit?",
    "My grandmother is visiting from far away and I don't know how to begin",
    "I'm trying to make a plan for my daughter and I am stuck",
    "My brother has never been here and wants me to figure it all out",
    "I have no idea how to organise my visit",
    "This is my first visit and I'm a little confused about where to begin"]
for n in [1,2,3,5]:
    gate=threading.Barrier(n)
    with cf.ThreadPoolExecutor(n) as pool:
        jobs=[pool.submit(run,f"burst-{n}-{i}",[prompts.pop(0)],gate) for i in range(n)]
        for job in jobs:
            job.result()
