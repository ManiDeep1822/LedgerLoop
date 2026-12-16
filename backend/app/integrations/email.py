from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime

import httpx
from sqlmodel import Session

from app.core.config import Settings
from app.models.entities import EmailDelivery

logger = logging.getLogger("ledgerloop.email")


def send_transactional_email(
    session: Session,
    *,
    settings: Settings,
    org_id: str,
    recipient_email: str,
    template: str,
    subject: str,
    html_body: str,
    text_body: str,
) -> EmailDelivery:
    """Record and send a transactional email via Resend; fails closed if unconfigured."""
    now = datetime.now(UTC)
    delivery = EmailDelivery(
        id=f"EML-{uuid.uuid4().hex[:10].upper()}",
        org_id=org_id,
        recipient_email=recipient_email.strip().lower(),
        template=template,
        subject=subject,
        status="queued",
        attempts=0,
        created_at=now,
    )

    sender = (settings.email_from or "").strip()
    api_key = (settings.resend_api_key or "").strip()
    if not api_key or not sender or sender.endswith(".local"):
        delivery.status = "blocked_unconfigured"
        delivery.last_error = (
            "RESEND_API_KEY or verified EMAIL_FROM domain is not configured; live delivery blocked."
        )
        session.add(delivery)
        session.flush()
        return delivery

    delivery.attempts += 1
    try:
        resp = httpx.post(
            "https://api.resend.com/emails",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "from": sender,
                "to": [delivery.recipient_email],
                "subject": subject,
                "html": html_body,
                "text": text_body,
            },
            timeout=10.0,
        )
        if 200 <= resp.status_code < 300:
            data = resp.json()
            delivery.status = "sent"
            delivery.provider_message_id = data.get("id")
            delivery.sent_at = datetime.now(UTC)
        else:
            delivery.status = "failed"
            delivery.last_error = f"Resend HTTP {resp.status_code}"
    except Exception as exc:
        logger.warning("Resend email delivery failed (%s): %s", template, type(exc).__name__)
        delivery.status = "failed"
        delivery.last_error = str(exc)[:300]

    session.add(delivery)
    session.flush()
    return delivery
