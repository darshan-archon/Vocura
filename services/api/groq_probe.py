"""Synthetic-only isolated provider verification. Four attempts maximum.
No caller input arguments and no reading any application settings from disk.
"""
import asyncio
import json
import logging
import os
import sys
import time
from provider_budget import Budget

import restricted_groq as groq


async def run():
    if os.getenv("VOCURA_GROQ_LIVE_TEST") != "1":
        raise SystemExit("Explicit synthetic test opt-in required")
    if sys.argv[1:] == ["--key-stdin"]:
        os.environ["GROQ_API_KEY"] = sys.stdin.readline(514).rstrip("\r\n")
    elif sys.argv[1:]:
        raise SystemExit("Unsupported arguments")
    config = groq.configured(live_test=True)
    if not config:
        raise SystemExit("No valid provider configuration")
    logging.disable(logging.CRITICAL)
    for model in (config.model,):
        cfg = config
        budget = Budget.load(cfg)
        if not budget:
            raise SystemExit("Configure a shared conservative budget first")
        provider = groq.Provider(cfg, budget=budget)
        try:
            for lang in ("en-IN","hi-IN"):
                start = time.monotonic()
                ticket, denied = await budget.reserve(model)
                if denied:
                    raise SystemExit("Shared reservation denied")
                result = await provider.ask("triangle", lang, cfg.seconds, reservation=ticket)
                if not await budget.finish(ticket, result, provider.until-provider.clock()):
                    raise SystemExit("Unsettled reservation")
                print(json.dumps(dict(model=model, language=lang, status=result.status, http=result.http,
                    total_ms=round(1000*(time.monotonic()-start),2),network_ms=result.network_ms,
                    validation_ms=result.validation_ms,tokens=result.tokens,
                    accepted=result.status=="answer")), flush=True)
                if result.status in ("authentication","forbidden","rate_limit","connection"):
                    return
        finally:
            await provider.close()


if __name__ == "__main__":
    asyncio.run(run())
