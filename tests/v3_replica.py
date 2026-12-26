"""Only mounted in v3_cluster. Synthetic clinic. No additional routes."""
import asyncio
import os
import sys
import uuid

import httpx
import uvicorn

assert os.getenv("PGHOST")=="db" and os.environ["PGDATABASE"].startswith("synthetic_v3_")
assert os.environ["HOSPITAL_API_URL"]=="http://synthetic-hospital:8001"
mode = os.environ["V3_MODE"]
if mode == "live":
    os.environ["GROQ_API_KEY"] = sys.stdin.readline().strip()
else:
    assert "GROQ_API_KEY" not in os.environ

import main
import restricted_groq as groq
import hospital_link

if mode != "live":
    from test_restricted_groq import fixture
    from general_answers import CONCEPTS
    # Simulate a fresh local intent response. Real public_route guards, budget and validation.
    main.booking_intent = lambda text: "other" if any(text.strip(" ?।").lower()==q.strip(" ?।").lower()
                                        for q,_ in CONCEPTS.values()) else "book"
    config = groq.Config(str(uuid.uuid4()),concurrency=1,rpm=4,requests=4)
    if mode == "public-media":
        from test_model_router import fixture
        from dataclasses import replace
        main.booking_intent = lambda text: "other"
        config = replace(config, policy="selective")
    factory = groq.Provider
    async def respond(request):
        if mode == "distributed":
            await asyncio.sleep(.3)
            if b"eclipse" in request.content:
                return httpx.Response(429,headers={"Retry-After":"4"})
        return fixture(request)
    groq.configured = lambda: config
    groq.Provider = lambda cfg, budget: factory(cfg,budget=budget,transport=httpx.MockTransport(respond))
    if mode=="distributed" and os.getenv("V3_TEST_BREAKER")=="1" and os.environ["REPLICA"]=="api-b":
        # Reproduce a breaker that remains open on B after HIS is back.
        # Use its real allow() path for both receipt reads AND repeat writes.
        import psycopg
        ask = hospital_link.ask
        def impaired(client, method, path, **kwargs):
            if path=="/appointments":
                with psycopg.connect() as db:
                    if db.execute("SELECT to_regclass('lab_barrier')").fetchone()[0] and db.execute(
                            "SELECT 1 FROM lab_barrier WHERE phase='restarted'").fetchone():
                        for _ in range(3):
                            hospital_link.BREAKER.failed()
            return ask(client,method,path,**kwargs)
        hospital_link.ask = impaired
    if mode=="distributed" and os.environ["REPLICA"]=="api":
        send = hospital_link.send
        def crash_once(method,path,*args,**kwargs):
            value = send(method,path,*args,**kwargs)
            if method=="POST" and path=="/appointments":
                os._exit(73)  # disposable A only, after the hospital commits
            return value
        hospital_link.send = crash_once

uvicorn.run(main.app,host="0.0.0.0",port=8000,access_log=False,log_level="warning")
