"""Sends the sign-in PIN by email.

In production this uses SMTP. Brevo's free SMTP relay works: smtp-relay.brevo.com, port 587, STARTTLS.
In development, with SMTP_HOST empty, the PIN is written to the log instead of emailed.
"""

import logging
import smtplib
from email.message import EmailMessage

from app.config import get_settings

log = logging.getLogger("natyasutra.mailer")

# Lets tests read the sent PIN without a mail server.
_outbox: list[tuple[str, str]] = []


def send_pin(to_address: str, pin: str) -> None:
    settings = get_settings()
    minutes = settings.pin_ttl_minutes
    body = (
        f"Your NatyaSutra sign-in code is {pin}.\n\n"
        f"It expires in {minutes} minutes. Enter it on the sign-in page.\n\n"
        "If you did not ask for this code, you can ignore this email. "
        "Nobody can sign in without it."
    )
    if not settings.smtp_host:
        if settings.app_env == "production":
            raise RuntimeError("SMTP is not configured")
        _outbox.append((to_address, pin))
        log.warning("DEV ONLY: sign-in PIN for %s is %s", to_address, pin)
        return

    message = EmailMessage()
    message["Subject"] = "Your NatyaSutra sign-in code"
    message["From"] = settings.smtp_from
    message["To"] = to_address
    message.set_content(body)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
        smtp.starttls()
        if settings.smtp_user:
            smtp.login(settings.smtp_user, settings.smtp_password)
        smtp.send_message(message)


def send_text(to_address: str, subject: str, body: str) -> None:
    """A plain-text email from the admin, for example a reply to feedback."""
    settings = get_settings()
    if not settings.smtp_host:
        if settings.app_env == "production":
            raise RuntimeError("SMTP is not configured")
        _sent.append((to_address, subject, body))
        log.warning("DEV ONLY: email to %s: %s", to_address, subject)
        return
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = settings.smtp_from
    message["To"] = to_address
    message.set_content(body)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
        smtp.starttls()
        if settings.smtp_user:
            smtp.login(settings.smtp_user, settings.smtp_password)
        smtp.send_message(message)


# Lets tests read other emails without a mail server.
_sent: list[tuple[str, str, str]] = []
