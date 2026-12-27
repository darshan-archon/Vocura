"""Provider-independent, bounded admission/queue calls and idempotent release."""
import asyncio
import logging
import os

from aiohttp import ClientError, ClientSession, ClientTimeout


def lifecycle():
    timeout=ClientTimeout(total=10)
    api_url=os.getenv("PHONE_API_URL","http://api:8000")

    async def api(path,body):
        async with ClientSession(base_url=api_url,timeout=timeout) as client:
            headers = {"X-Service-Token": os.environ["SERVICE_TOKEN"]} if path == "/api/calls" else {}
            async with client.post(path,json=body,headers=headers,allow_redirects=False) as res:
                data = await res.json() if res.content_type=="application/json" else {}
                if not isinstance(data, dict):
                    raise ValueError("Invalid phone API response")
                return res.status, data

    async def end(admission):
        for delay in (0, .3, 1):
            if delay:
                await asyncio.sleep(delay)
            try:
                status, _ = await api("/api/calls/"+admission["call"]+"/end",{"secret":admission["close_secret"]})
                if status < 500:
                    return
            except (ClientError,OSError,TimeoutError,ValueError):
                continue

        logging.warning("Phone release unconfirmed after retries")

    return api,end
