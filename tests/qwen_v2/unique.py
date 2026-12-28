"""Unshared prompts issued at a barrier. Endpoints and safety unchanged."""
from run import cf, run, threading
texts=[
 "I'm trying to plan a trip for my uncle and I'm stuck",
 "My grandmother is visiting from far away and I don't know how to begin",
 "Could someone walk me through preparing for my sister's first visit?",
 "I am trying to arrange transport for my mother, where do I even begin?",
 "My brother has never been here and wants me to figure it all out",
 "I'm planning my father's first visit and need a little guidance",
 "I've never done this before, what am I supposed to arrange?",
 "My parents are coming from out of town and I'm doing the planning",
 "Could you help me organise the paperwork for my aunt?",
 "I need a little help planning the day for my daughter",
 "I'm not sure what the first step is with my wife's visit"]
for n in (1,2,3,5):
    gate=threading.Barrier(n)
    with cf.ThreadPoolExecutor(n) as pool:
        futures=[pool.submit(run,f"unique-{n}-{i}",[texts.pop(0)],gate) for i in range(n)]
        for future in futures:future.result()
run("lost_again",["I am new to this and completely lost"])
run("lost_context",["Book an appointment","I am new to this and completely lost"])
