"""Run only inside the disposable V4 Compose project, using synthetic WebSockets."""
import asyncio
import os
import aiohttp
from livekit import api
import psycopg


async def check():
    assert os.environ["LIVEKIT_API_KEY"]=="recovery" and os.environ["PGHOST"]=="db"
    token=os.environ["SERVICE_TOKEN"]
    async with asyncio.timeout(40), aiohttp.ClientSession() as client, api.LiveKitAPI(
            "http://livekit:7880","recovery",token) as lk:
        with psycopg.connect(autocommit=True) as db:
            def calls():
                return db.execute("SELECT id::text,closed_at IS NOT NULL FROM calls WHERE channel='phone'").fetchall()
            assert not calls()
            sockets=[]
            for i in range(2):
                ws=await client.ws_connect("ws://exotel:8090/phone/media",auth=aiohttp.BasicAuth("vocura",token))
                sockets.append(ws)
                await ws.send_json(dict(event="connected"))
                await ws.send_json(dict(event="start",stream_sid=str(i),start=dict(stream_sid=str(i),
                    call_sid="synthetic-"+str(i),account_sid="synthetic",
                    media_format=dict(encoding="base64",sample_rate="8000"))))
            for _ in range(60):
                opened=calls()
                if any(closed for _,closed in opened):
                    raise AssertionError("Premature end before room publication")
                if len(opened)==2:
                    tracks=0
                    for call,_ in opened:
                        try:
                            members=(await lk.room.list_participants(api.ListParticipantsRequest(room=call))).participants
                        except api.TwirpError as exc:
                            if exc.code=="not_found":
                                continue
                            raise
                        if members:
                            assert [m.identity for m in members]==["demo-"+call]
                            tracks+=bool(members[0].tracks)
                    if tracks==2:
                        break
                await asyncio.sleep(.25)
            else:
                raise AssertionError("Two published phone rooms expected")
            await sockets[0].send_json(dict(event="stop",stream_sid="0"))
            await sockets[1].close()
            for _ in range(40):
                if len(calls())==2 and all(closed for _,closed in calls()):
                    break
                await asyncio.sleep(.25)
            else:
                raise AssertionError("Unreleased phone admissions")
            await sockets[0].close()
            print("Two carrier simulations, unique room publications, normal and abrupt release verified")


asyncio.run(check())
