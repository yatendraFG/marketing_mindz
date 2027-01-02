"""Sends emails with Brevo (free plan), by a plain web call.

Mail servers cannot be reached from Render's free plan, but web addresses can.
Without BREVO_API_KEY and MAIL_FROM nothing is sent, and the page says what to do.
"""

import logging

import httpx

from app.config import settings

URL = "https://api.brevo.com/v3/smtp/email"
SENDER_NAME = "MarketMind"

logger = logging.getLogger(__name__)


def is_connected() -> bool:
    return bool(settings.brevo_api_key.get_secret_value() and settings.mail_from)


def send(to: str, subject: str, text: str) -> bool:
    """Says whether Brevo took the email. The log never has the address or the text."""
    try:
        response = httpx.post(
            URL,
            headers={"api-key": settings.brevo_api_key.get_secret_value()},
            json={
                "sender": {"email": settings.mail_from, "name": SENDER_NAME},
                "to": [{"email": to}],
                "subject": subject,
                "textContent": text,
            },
            timeout=20,
        )
    except httpx.HTTPError as error:
        logger.warning("An email was not sent: %s", type(error).__name__)
        return False
    if response.is_success:
        return True
    logger.warning("An email was not sent: Brevo answered %s", response.status_code)
    return False
