"""One durable Groq envelope per Vocura database. Only coarse operational data.
Reserve worst-case micro-USD even for timeouts. Never implicitly reset on restart.
"""
import asyncio
from dataclasses import dataclass
import math
import os
import uuid

import psycopg


@dataclass(frozen=True)
class Budget:
    limit: int
    charge: int
    attempts: int
    rpm: int
    concurrency: int
    input_rate: int = 0
    output_rate: int = 0
    model_limit: int = 0
    token_cap: int = 0
    per_request: int = 0
    model_id: int = 0

    @classmethod
    def load(cls, config, env=None):
        source = os.environ if env is None else env
        try:
            limit, cost = (int(source.get("VOCURA_GROQ_" + field + "_MICRO_USD", "0"))
                           for field in ("MAX", "RESERVE"))
            # Rates in nano-USD/token. The policy pins one model per shared
            # envelope to prevent two replicas using different rate tables.
            size = {"openai/gpt-oss-20b":20,"openai/gpt-oss-120b":120}[config.model]
            price_in = int(source.get("VOCURA_GROQ_INPUT_NANO_USD", 170 if size == 20 else 330))
            price_out = int(source.get("VOCURA_GROQ_OUTPUT_NANO_USD", 360 if size == 20 else 710))
            requests = int(source.get("VOCURA_GROQ_MODEL_LIMIT",config.requests))
            ceiling = int(source.get("VOCURA_GROQ_TOKEN_CAP",config.requests * (2048+config.tokens)))
            minimum = (2048*price_in + config.tokens*price_out + 999)//1000
            if (0 < minimum <= cost <= limit <= 10**10 and 0 < price_in <= price_out <= 10**6
                    and 0 < requests <= config.requests and 0 < ceiling <= 10**8):
                return cls(limit, cost, config.requests, config.rpm, config.concurrency,
                           price_in, price_out, requests, ceiling, 2048+config.tokens, size)
        except (TypeError, ValueError):
            pass
        return None

    @property
    def policy(self):
        return [self.limit, self.charge, self.attempts, self.rpm, self.concurrency,
                self.input_rate, self.output_rate, self.model_limit, self.token_cap,
                self.per_request, self.model_id]

    def disable(self):
        """Manual, one-way stop. Recovery requires an explicit DBA operation."""
        with psycopg.connect(connect_timeout=2) as db:
            db.execute("SET LOCAL lock_timeout='400ms'")
            db.execute("""INSERT INTO groq_control(singleton,policy,disabled) VALUES(true,%s,true)
                        ON CONFLICT(singleton) DO UPDATE SET disabled=true""",(self.policy,))

    async def reserve(self, model, *, simulated=False):
        if self.model_id and model != f"openai/gpt-oss-{self.model_id}b":
            return None, "policy_mismatch"
        async with await psycopg.AsyncConnection.connect(connect_timeout=2) as db:
            await db.execute("SET LOCAL lock_timeout = '150ms'")
            await db.execute("""INSERT INTO groq_control(singleton, policy) VALUES(true,%s)
                ON CONFLICT DO NOTHING""", (self.policy,))
            policy, disabled = await (await db.execute(
                "SELECT policy,disabled FROM groq_control WHERE singleton FOR UPDATE")).fetchone()
            if disabled:
                return None, "disabled"
            if policy != self.policy:
                return None, "policy_mismatch"
            opened, blocked = await (await db.execute("""SELECT blocked_until IS NOT NULL,
                blocked_until > clock_timestamp() FROM groq_control WHERE singleton""")).fetchone()
            if blocked:
                return None, "breaker"
            n, spent, recent, active = await (await db.execute("""SELECT count(*), coalesce(sum(charge),0),
                count(*) FILTER (WHERE started > statement_timestamp()-interval '1 minute'),
                count(*) FILTER (WHERE finished IS NULL AND expires > statement_timestamp())
                FROM groq_attempts""")).fetchone()
            if n >= self.attempts or spent + self.charge > self.limit or recent >= self.rpm:
                return None, "quota"
            if self.model_limit and n >= self.model_limit:
                return None, "model_quota"
            if self.token_cap and (n+1)*self.per_request > self.token_cap:
                return None, "token_quota"
            if active >= self.concurrency or (opened and active):
                return None, "busy"
            ticket = uuid.uuid4()
            await db.execute("""INSERT INTO groq_attempts(ticket, model, charge, probe, simulated)
                VALUES(%s,%s,%s,%s,%s)""", (ticket, model, self.charge, opened, simulated))
            return ticket, None

    async def finish(self, ticket, result, cooldown=0):
        async with asyncio.timeout(.35), await psycopg.AsyncConnection.connect(connect_timeout=2) as db:
            await db.execute("SET LOCAL lock_timeout = '150ms'")
            await db.execute("SELECT 1 FROM groq_control WHERE singleton FOR UPDATE")
            output = result.completion_tokens
            estimate = None
            if self.input_rate and output is not None and result.tokens is not None:
                estimate = (result.tokens-output)*self.input_rate + output*self.output_rate
            row = await (await db.execute("""UPDATE groq_attempts SET finished=clock_timestamp(),
                duration_ms=round(1000*extract(epoch from clock_timestamp()-started)),
                completion=%s,estimated_nano_usd=%s,
                outcome=%s, tokens=%s WHERE ticket=%s AND finished IS NULL AND expires>clock_timestamp()
                RETURNING probe""", (output, estimate, result.status, result.tokens, ticket))).fetchone()
            if not row:
                return False
            if result.quota_pause:
                # An exhausted header on a valid or rejected response also
                # applies to other API replicas. Preserve longer blocks.
                await db.execute("""UPDATE groq_control SET blocked_until=greatest(blocked_until,
                    clock_timestamp()+make_interval(secs=>%s)) WHERE singleton""",
                    (min(86400,max(1,result.quota_pause)),))
            if result.status in ("answer", "abstain"):
                # An earlier success cannot clear another request's 401 or 429.
                await db.execute("""UPDATE groq_control SET failures=0, blocked_until=NULL
                    WHERE singleton AND (blocked_until IS NULL OR (%s AND blocked_until<=clock_timestamp()))""",
                                 (row[0],))
            elif result.status not in ("cancelled","busy","quota","breaker","obsolete","guard","ineligible","disabled"):
                permanent = result.http in (401,403,404) or (result.http==400 and result.status!="generation_failed")
                seconds = max(1, min(86400, math.ceil(cooldown))) if 0 < cooldown < math.inf else 30
                await db.execute("""UPDATE groq_control SET failures=failures+1,
                    blocked_until=CASE WHEN %s THEN 'infinity'::timestamptz
                        WHEN failures>=2 OR %s OR %s THEN greatest(blocked_until,
                            clock_timestamp()+make_interval(secs=>%s))
                        ELSE blocked_until END WHERE singleton""", (permanent, row[0], result.http==429, seconds))
            return True

    def status(self):
        try:
            with psycopg.connect(connect_timeout=2) as db:
                db.execute("SET LOCAL statement_timeout='300ms'")
                state = db.execute("""SELECT CASE WHEN disabled THEN 'disabled' WHEN policy<>%s::bigint[] THEN 'policy_mismatch'
                    WHEN blocked_until='infinity' THEN 'operator_required'
                    WHEN blocked_until>clock_timestamp() THEN 'open'
                    WHEN blocked_until IS NOT NULL THEN 'half_open' ELSE 'closed' END,
                    CASE WHEN isfinite(blocked_until) AND blocked_until>clock_timestamp()
                         THEN ceil(extract(epoch FROM blocked_until-clock_timestamp()))::int END
                    FROM groq_control WHERE singleton""", (self.policy,)).fetchone()
                totals = db.execute("""SELECT model, count(*), sum(charge), sum(tokens),
                    count(*) FILTER(WHERE finished IS NULL AND expires>clock_timestamp()),
                    count(*) FILTER(WHERE finished IS NULL AND expires<=clock_timestamp())
                    FROM groq_attempts GROUP BY model""").fetchall()
                summary = db.execute("""SELECT count(*) FILTER(WHERE outcome='answer'),
                    count(*) FILTER(WHERE finished IS NOT NULL AND outcome NOT IN ('answer','abstain')),
                    count(*) FILTER(WHERE outcome='timeout'), count(*) FILTER(WHERE outcome='rate_limit'),
                    max(finished) FILTER(WHERE outcome='answer' AND simulated IS FALSE),
                    count(*) FILTER(WHERE simulated IS FALSE),sum(estimated_nano_usd),
                    percentile_disc(ARRAY[0.50,0.95,0.99]) WITHIN GROUP(ORDER BY duration_ms),
                    count(*) FILTER(WHERE outcome='abstain'),count(*) FILTER(WHERE tokens IS NULL),
                    count(*) FILTER(WHERE outcome='truncated'),count(*) FILTER(WHERE outcome='invalid')
                    FROM groq_attempts""").fetchone()
            reserved = sum(row[2] for row in totals)
            return {"breaker":state[0] if state else "unused","cooldown_seconds":state[1] if state else None, "cap_micro_usd":self.limit,
                    "reserved_micro_usd":reserved,"remaining_micro_usd":max(0,self.limit-reserved),
                    "validated":summary[0], "failed":summary[1], "timeouts":summary[2],"rate_limits":summary[3],
                    "last_live_answer":summary[4],"live_reservations":summary[5],
                    "estimated_nano_usd":summary[6],"reservation_ms_p50_p95_p99":summary[7],
                    "abstained":summary[8],"unknown_tokens":summary[9],
                    "truncated":summary[10],"invalid":summary[11],
                    "requests":sum(row[1] for row in totals),"token_cap":self.token_cap,
                    "request_limit":self.model_limit or self.attempts,
                    "usage":[dict(model=m, reservations=n, reserved_micro_usd=c,
                                  known_tokens=t, active=a, expired=e) for m,n,c,t,a,e in totals]}
        except psycopg.Error:
            return {"breaker":"unavailable"}
