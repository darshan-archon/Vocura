"""Delivery for registry verification using the local demo mailbox or a configured SMTP relay."""
import asyncio
import logging
import os
import smtplib
import ssl
from email.message import EmailMessage

import psycopg

import leader


def channel():
    return "email" if os.getenv("REGISTRY_SMTP_HOST") else "demo"


class NotSubmitted(OSError):
    """The message was never submitted to the relay."""


def send_message(message,address):
    host=os.environ["REGISTRY_SMTP_HOST"]
    submitted = False
    try:
        with smtplib.SMTP(host,int(os.getenv("REGISTRY_SMTP_PORT","587")),timeout=5) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            if os.getenv("REGISTRY_SMTP_USER"):
                smtp.login(os.environ["REGISTRY_SMTP_USER"],os.environ["REGISTRY_SMTP_PASSWORD"])
            submitted = True
            smtp.send_message(message,to_addrs=[address])
    except (OSError, smtplib.SMTPException) as exc:
        if not submitted:
            raise NotSubmitted("SMTP setup failed") from exc
        raise


def dispatch():
    with psycopg.connect() as db:
        db.execute("""DELETE FROM registry_demo_mail m USING registry_requests r
            WHERE r.id=m.request_id AND (r.code_until<=now() OR r.state<>'code')""")
        if channel()!="email":
            return False
        row=db.execute("""SELECT m.request_id,m.recipient,m.code FROM registry_demo_mail m
            JOIN registry_requests r ON r.id=m.request_id
            WHERE m.channel='email' AND m.retry_after<=now() AND r.code_until>now()
            AND r.state='code' ORDER BY m.retry_after LIMIT 1 FOR UPDATE OF m SKIP LOCKED""").fetchone()
        if not row:
            return False
        ref,address,code=row
        message=EmailMessage()
        message["From"]=os.environ["REGISTRY_MAIL_FROM"]
        message["To"]=address
        message["Subject"]="Your Vocura verification code"
        message.set_content(f"Your one-time verification code is {code}. It expires in ten minutes.\n")
        try:
            send_message(message,address)
        except (OSError,smtplib.SMTPException):
            db.execute("UPDATE registry_demo_mail SET retry_after=now()+interval '30 seconds' WHERE request_id=%s",(ref,))
            logging.warning("Registry verification email delayed; delivery will retry")
            return False
        db.execute("DELETE FROM registry_demo_mail WHERE request_id=%s",(ref,))
        return True


async def delivery_worker():
    while True:
        try:
            more=await asyncio.to_thread(dispatch)
        except (psycopg.Error,ValueError,KeyError):
            logging.error("Registry mail delivery configuration or database unavailable")
            more=False
        else:
            leader.passed(delivery_worker)
        await asyncio.sleep(0 if more else 5)


delivery_worker.every = 5
