"""From services/api with the test environment loaded. Uses a disposable schema and browser profile."""
import asyncio
import json
import os
import shutil
import socket
import subprocess
import tempfile
from pathlib import Path
from uuid import uuid4

import aiohttp
import httpx
import psycopg
import uvicorn
from fastapi.staticfiles import StaticFiles

from main import app


async def run(profile):
    app.mount("/", StaticFiles(directory="../../apps/web/dist", html=True))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            while not server.started:
                if task.done():
                    await task
                    raise RuntimeError("API startup failed")
                await asyncio.sleep(.1)
            url = f"http://127.0.0.1:{port}"
            auth = (os.environ["SUPERVISOR_LOGIN"], os.environ["SUPERVISOR_PASSWORD"])
            async with httpx.AsyncClient(base_url=url) as client:
                ref = str(uuid4())
                headers = {"X-Registry-Token": uuid4().hex + uuid4().hex}
                start = await client.post(f"/api/registry/requests/{ref}/start", headers=headers, json={
                    "mode":"register","full_name":"Sample Browser","birth_date":"1995-06-17","email":"browser@example.test"})
                start.raise_for_status()
                async def code(ref):
                    mail = await client.get("/api/staff/registry/demo-mail/"+ref, auth=auth)
                    mail.raise_for_status()
                    assert mail.json()["recipient"] == "browser@example.test"
                    return mail.json()["code"]
                reg = await client.post(f"/api/registry/requests/{ref}/verify",headers=headers,json={"code":await code(ref)})
                assert reg.json()["state"] == "verified"
                executable = (os.getenv("CHROME_BIN") or shutil.which("google-chrome") or shutil.which("chromium")
                              or shutil.which("chrome") or r"C:\Program Files\Google\Chrome\Application\chrome.exe")
                chrome = subprocess.Popen([executable,
                    "--headless","--disable-gpu","--disable-background-networking","--no-first-run",
                    "--remote-debugging-port=0",f"--user-data-dir={profile}",url],
                    stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                try:
                    active = Path(profile)/"DevToolsActivePort"
                    for _ in range(100):
                        if active.is_file(): break
                        await asyncio.sleep(.1)
                    port = active.read_text().splitlines()[0]
                    async with aiohttp.ClientSession() as session:
                        async with session.get(f"http://127.0.0.1:{port}/json/list") as resp:
                            pages = await resp.json()
                        page = next(p for p in pages if p["url"].startswith(url))
                        async with session.ws_connect(page["webSocketDebuggerUrl"]) as ws:
                            async def js(expr):
                                await ws.send_json({"id":1,"method":"Runtime.evaluate","params":{"expression":expr,"returnByValue":True}})
                                while True:
                                    reply = await ws.receive_json(timeout=6)
                                    if reply.get("id")==1: break
                                if "exceptionDetails" in reply["result"]: raise RuntimeError("Browser form operation failed")
                                return reply["result"]["result"].get("value")
                            async def wait(expr):
                                for _ in range(80):
                                    if value := await js(expr): return value
                                    await asyncio.sleep(.1)
                                raise RuntimeError("Browser state timed out")
                            await wait("!!document.querySelector('#patient-identity input[name=patient_number]')")
                            await js("""(()=>{const f=document.querySelector('#patient-identity form');
                              f.elements.full_name.value='Sample Browser'; f.elements.birth_date.value='1995-06-17';
                              if(f.elements.patient_number.value) throw Error(); f.requestSubmit()})()""")
                            await wait("!!document.querySelector('#patient-identity input[name=code]')")
                            lookup = await js("document.querySelector('#patient-identity code').textContent")
                            proof = await code(lookup)
                            await js("(()=>{const c=document.querySelector('input[name=code]'); c.value="+json.dumps(proof)+";c.form.requestSubmit()})()")
                            await wait("document.querySelector('#patient-identity [role=status]')?.textContent.includes('Identity verified')")
                            print("PASS Chrome lookup with patient number blank, code to registered contact, verified status displayed")
                finally:
                    chrome.terminate()
                    chrome.wait(timeout=10)
        finally:
            server.should_exit = True
            await task


if __name__ == "__main__":
    schema="browser_"+uuid4().hex
    with psycopg.connect(autocommit=True) as db:
        db.execute("CREATE SCHEMA "+schema)
        try:
            os.environ.update(PGOPTIONS="-c search_path="+schema,REGISTRY_SMTP_HOST="")
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
                asyncio.run(run(profile))
        finally:
            db.execute("DROP SCHEMA "+schema+" CASCADE")
